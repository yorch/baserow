from unittest.mock import patch

from django.core.cache import cache

import pytest

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.search.registries import search_data_updater_registry
from baserow.contrib.semantic_search import updater as updater_module
from baserow.contrib.semantic_search.handler import SemanticSearchHandler
from baserow.contrib.semantic_search.models import (
    SemanticSearchField,
    SemanticSearchPendingUpdate,
)
from baserow.contrib.semantic_search.tasks import update_semantic_search_data
from baserow.contrib.semantic_search.updater import get_retry_cache_key

Status = SemanticSearchField.Status


@pytest.fixture
def updater():
    return search_data_updater_registry.get("semantic_search")


@pytest.fixture
def indexed_table(data_fixture, fake_vectors):
    """A table with an enabled text field and three rows."""

    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    model = table.get_model()
    rows = [
        model.objects.create(**{field.db_column: text})
        for text in ["first row", "second row", None]
    ]
    cache.delete(get_retry_cache_key(table.id))
    return user, table, field, rows, fake_vectors


def pending(field):
    return SemanticSearchPendingUpdate.objects.filter(field_id=field.id)


@pytest.mark.django_db
def test_full_update_indexes_all_rows_and_marks_the_field_ready(indexed_table, updater):
    user, table, field, rows, store = indexed_table

    updater.update(table.id)

    chunks = store.chunks_of(field.id)
    assert set(chunks) == {(rows[0].id, 0), (rows[1].id, 0)}
    assert store.table_created
    assert not pending(field).exists()
    assert SemanticSearchField.objects.get(field_id=field.id).status == Status.READY


@pytest.mark.django_db
def test_unchanged_cells_are_not_embedded_again(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    embedded = list(store.embedded)

    updater.queue(table, [field.id], None)
    updater.update(table.id)

    assert store.embedded == embedded

    # A changed hash setting indexes everything again.
    with patch.object(
        updater_module.settings, "BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE", 999
    ):
        updater.queue(table, [field.id], None)
        updater.update(table.id)
    assert len(store.embedded) == len(embedded) * 2


@pytest.mark.django_db
def test_row_updates_only_embed_the_changed_rows(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    store.embedded.clear()

    model = table.get_model()
    model.objects.filter(id=rows[0].id).update(**{field.db_column: "changed"})
    model.objects.filter(id=rows[1].id).delete()
    updater.queue(table, [field.id], [rows[0].id, rows[1].id])
    updater.update(table.id)

    assert store.embedded == ["changed"]
    assert set(store.chunks_of(field.id)) == {(rows[0].id, 0)}
    assert not pending(field).exists()


@pytest.mark.django_db
def test_a_cell_that_becomes_empty_loses_its_chunks(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)

    table.get_model().objects.filter(id=rows[0].id).update(**{field.db_column: ""})
    updater.queue(table, [field.id], [rows[0].id])
    updater.update(table.id)

    assert (rows[0].id, 0) not in store.chunks_of(field.id)


@pytest.mark.django_db
def test_long_values_are_split_in_limited_chunks(indexed_table, updater, settings):
    user, table, field, rows, store = indexed_table
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE = 20
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP = 5
    settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL = 3
    table.get_model().objects.filter(id=rows[0].id).update(
        **{field.db_column: "word " * 200}
    )

    updater.update(table.id)

    row_chunks = [key for key in store.chunks_of(field.id) if key[0] == rows[0].id]
    assert sorted(index for _, index in row_chunks) == [0, 1, 2]


@pytest.mark.django_db
def test_chunks_of_rows_that_no_longer_exist_are_removed_by_a_full_update(
    indexed_table, updater
):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    # Deleted without the trash, so no row update was queued.
    table.get_model().objects_and_trash.filter(id=rows[1].id).delete()

    updater.queue(table, [field.id], None)
    updater.update(table.id)

    assert set(store.chunks_of(field.id)) == {(rows[0].id, 0)}


@pytest.mark.django_db
def test_trashed_rows_stay_indexed(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    model = table.get_model()
    model.objects.filter(id=rows[0].id).update(trashed=True)

    updater.update(table.id)

    assert (rows[0].id, 0) in store.chunks_of(field.id)


@pytest.mark.django_db
def test_full_update_dedupes_and_resets_the_progress(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    SemanticSearchPendingUpdate.objects.all().delete()

    updater.queue(table, [field.id], None)
    update = pending(field).get()
    SemanticSearchPendingUpdate.objects.filter(id=update.id).update(
        processed_until_row_id=5, copy_vectors_from_field_id=3
    )
    updater.queue(table, [field.id], None)

    again = pending(field).get()
    assert again.id == update.id
    assert again.processed_until_row_id is None
    # The copy of vectors of a duplicate stays.
    assert again.copy_vectors_from_field_id == 3
    assert again.updated_on > update.updated_on


@pytest.mark.django_db
def test_full_update_continues_after_the_deadline(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    expired = {"value": False}
    original_embed = store.embed

    def embed(texts):
        expired["value"] = True
        return original_embed(texts)

    store.embed = embed

    with (
        patch.object(updater_module, "ROW_BATCH_SIZE", 1),
        patch.object(
            updater_module.time,
            "monotonic",
            lambda: 10**9 if expired["value"] else 0,
        ),
    ):
        completed = updater.process_pending_updates(table, deadline=1)

    assert completed is False
    update = pending(field).get()
    assert update.processed_until_row_id == rows[0].id
    assert set(store.chunks_of(field.id)) == {(rows[0].id, 0)}

    # The next run continues after the row that was processed.
    store.embed = original_embed
    store.embedded.clear()
    with patch.object(updater_module, "ROW_BATCH_SIZE", 1):
        assert updater.process_pending_updates(table, deadline=None) is True
    assert store.embedded == ["second row"]
    assert not pending(field).exists()


@pytest.mark.django_db
def test_queueing_again_during_a_pass_is_processed_by_the_same_run(
    indexed_table, updater
):
    user, table, field, rows, store = indexed_table
    updater.queue(table, [field.id], None)
    original_embed = store.embed
    queued = []

    def embed(texts):
        # A change of the field while the pass runs.
        if not queued:
            queued.append(updater.queue(table, [field.id], None))
        return original_embed(texts)

    store.embed = embed
    assert updater.process_pending_updates(table, deadline=None) is True

    # The update wasn't deleted by the first pass because it is newer, so it was
    # processed again, which embedded nothing because the hashes are equal.
    assert queued == [True]
    assert store.embedded == ["first row", "second row"]
    assert not pending(field).exists()


@pytest.mark.django_db
def test_disabled_during_indexing_wins(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    semantic_type = updater_module.semantic_search_field_type_registry.get_for_field(
        field
    )
    SemanticSearchField.objects.filter(field_id=field.id).delete()

    updater._index_rows(
        table.database.workspace_id, field, semantic_type, {rows[0].id: "first row"}
    )

    assert store.chunks == {}


@pytest.mark.django_db
def test_update_of_a_disabled_or_trashed_field_is_dropped(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    FieldHandler().delete_field(user, field)
    updater.update(table.id)
    assert store.chunks == {}

    other = FieldHandler().create_field(
        user, table, "text", name="Other", semantic_search_enabled=True
    )
    SemanticSearchField.objects.filter(field_id=other.id).update(
        status=Status.INCOMPATIBLE
    )
    updater.update(table.id)
    assert not any(key[0] == other.id for key in store.chunks)


@pytest.mark.django_db
def test_vectors_of_a_duplicated_field_are_copied_first(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    store.embedded.clear()

    copy, _ = FieldHandler().duplicate_field(user, field, duplicate_data=True)
    updater.update(table.id)

    # The values are equal, so the copied vectors were kept.
    assert store.embedded == []
    assert set(store.chunks_of(copy.id)) == set(store.chunks_of(field.id))
    assert not pending(copy).exists()


@pytest.mark.django_db
def test_embeddings_failures_back_off_and_end_in_error(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    store.fail = True
    delays = []

    with patch.object(
        updater, "_reschedule", lambda table_id, countdown=0: delays.append(countdown)
    ):
        for _ in range(3):
            # A postponed table is skipped until its retry time passed.
            cache.set(
                get_retry_cache_key(table.id),
                {
                    **(cache.get(get_retry_cache_key(table.id)) or {"failures": 0}),
                    "retry_after": 0,
                },
            )
            updater.update(table.id)

    assert delays == [60, 120, 240]
    assert SemanticSearchField.objects.get(field_id=field.id).status == Status.ERROR
    assert pending(field).exists()

    # The next run is postponed.
    cache.set(
        get_retry_cache_key(table.id),
        {"failures": 3, "retry_after": 10**12},
    )
    with patch.object(updater, "_reschedule") as reschedule:
        updater.update(table.id)
    reschedule.assert_not_called()

    # A success clears the failures and the field is ready again.
    store.fail = False
    cache.delete(get_retry_cache_key(table.id))
    updater.update(table.id)
    assert cache.get(get_retry_cache_key(table.id)) is None
    assert SemanticSearchField.objects.get(field_id=field.id).status == Status.READY


@pytest.mark.django_db
def test_other_errors_are_not_retried(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    assert updater.get_retry_countdown(table, ValueError("nope")) is None


@pytest.mark.django_db
def test_status_changes_are_broadcast(
    indexed_table, updater, django_capture_on_commit_callbacks
):
    user, table, field, rows, store = indexed_table

    with patch("baserow.contrib.semantic_search.handler.page_registry") as registry:
        with django_capture_on_commit_callbacks(execute=True):
            updater.update(table.id)

    registry.get.assert_called_with("table")
    registry.get.return_value.broadcast.assert_called_with(
        {
            "type": "semantic_search_field_status_updated",
            "field_id": field.id,
            "semantic_search_status": "ready",
        },
        table_id=table.id,
    )


@pytest.mark.django_db
def test_marked_vectors_are_deleted_by_the_periodic_check(
    indexed_table, updater, django_capture_on_commit_callbacks
):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    workspace_id = table.database.workspace_id
    store.table_created = True

    with django_capture_on_commit_callbacks(execute=True):
        updater.mark_for_deletion(workspace_id, [field.id], [rows[0].id])
    assert SemanticSearchPendingUpdate.objects_and_trash.filter(
        deletion_workspace_id=workspace_id
    ).exists()
    # The marks aren't updates.
    assert not pending(field).filter(row_id=rows[0].id).exists()

    updater.delete_data_marked_for_deletion()
    assert set(store.chunks_of(field.id)) == {(rows[1].id, 0)}

    with django_capture_on_commit_callbacks(execute=True):
        updater.mark_for_deletion(workspace_id, [field.id])
    updater.delete_data_marked_for_deletion()
    assert store.chunks_of(field.id) == {}
    assert not SemanticSearchPendingUpdate.objects_and_trash.exists()


@pytest.mark.django_db
def test_field_mark_replaces_row_marks_and_updates(
    indexed_table, updater, django_capture_on_commit_callbacks
):
    user, table, field, rows, store = indexed_table
    workspace_id = table.database.workspace_id
    SemanticSearchPendingUpdate.objects.all().delete()
    updater.queue(table, [field.id], [rows[0].id])

    with django_capture_on_commit_callbacks(execute=True):
        updater.mark_for_deletion(workspace_id, [field.id], [rows[1].id])
        updater.mark_for_deletion(workspace_id, [field.id])

    marks = SemanticSearchPendingUpdate.objects_and_trash.filter(field_id=field.id)
    assert [(m.row_id, m.deletion_workspace_id) for m in marks] == [
        (None, workspace_id)
    ]


@pytest.mark.django_db
def test_enabling_again_clears_the_marks(
    indexed_table, updater, django_capture_on_commit_callbacks
):
    user, table, field, rows, store = indexed_table
    updater.update(table.id)
    with django_capture_on_commit_callbacks(execute=True):
        SemanticSearchHandler.disable(field)
    assert SemanticSearchPendingUpdate.objects_and_trash.filter(
        field_id=field.id, deletion_workspace_id__isnull=False
    ).exists()

    SemanticSearchHandler.enable(field)

    assert not SemanticSearchPendingUpdate.objects_and_trash.filter(
        field_id=field.id, deletion_workspace_id__isnull=False
    ).exists()
    assert pending(field).filter(row_id=None).exists()
    # The vectors weren't deleted, so they're reused by their hash.
    store.embedded.clear()
    updater.update(table.id)
    assert store.embedded == []


@pytest.mark.django_db
def test_nothing_is_queued_when_unavailable(
    data_fixture, semantic_search_unavailable, updater
):
    assert updater.should_queue() is False


@pytest.mark.django_db
def test_prepare_skips_a_table_without_workspace_or_when_postponed(
    indexed_table, updater
):
    user, table, field, rows, store = indexed_table
    assert updater.prepare(table) is True
    cache.set(get_retry_cache_key(table.id), {"failures": 1, "retry_after": 10**12})
    assert updater.prepare(table) is False


@pytest.mark.django_db
def test_catch_up_after_the_instance_was_unavailable(indexed_table, updater):
    user, table, field, rows, store = indexed_table
    SemanticSearchPendingUpdate.objects.all().delete()
    cache.delete(updater_module.UNAVAILABLE_FLAG_KEY)

    with patch.object(updater_module, "vector_search_available", return_value=False):
        assert updater.get_table_ids_with_pending_updates() == []
    assert cache.get(updater_module.UNAVAILABLE_FLAG_KEY)

    assert updater.get_table_ids_with_pending_updates() == [table.id]
    assert pending(field).filter(row_id=None).exists()
    assert not cache.get(updater_module.UNAVAILABLE_FLAG_KEY)


def test_task_is_a_singleton_per_table():
    assert update_semantic_search_data.unique_on == "table_id"
    assert update_semantic_search_data.queue == "export"
    assert update_semantic_search_data.raise_on_duplicate is True
    assert update_semantic_search_data.lock_expiry >= 3600
    assert update_semantic_search_data.time_limit == (
        update_semantic_search_data.soft_time_limit + 30
    )
