from unittest.mock import patch

import pytest

from baserow.contrib.semantic_search import search as search_module
from baserow.contrib.semantic_search.vector_table import (
    copy_vectors,
    create_vector_table_if_not_exists,
    delete_chunks,
    drop_vector_table_if_exists,
    get_stored_hashes,
    replace_chunks,
    vector_table_exists,
)

DIMENSIONS = 768


def hash_of(label):
    """A content hash as `compute_content_hash` builds them: exactly 32 characters, the
    width of the content_hash column, which pads anything shorter with spaces."""
    return label.ljust(32, "-")


def vec(*head):
    return [*head] + [0.0] * (DIMENSIONS - len(head))


@pytest.fixture
def vector_workspace(pgvector_database, data_fixture):
    workspace = data_fixture.create_workspace()
    create_vector_table_if_not_exists(workspace.id)
    yield workspace
    drop_vector_table_if_exists(workspace.id)


@pytest.mark.django_db(transaction=True)
def test_vector_table_lifecycle(pgvector_database, data_fixture):
    workspace = data_fixture.create_workspace()
    assert not vector_table_exists(workspace.id)
    create_vector_table_if_not_exists(workspace.id)
    create_vector_table_if_not_exists(workspace.id)
    assert vector_table_exists(workspace.id)
    drop_vector_table_if_exists(workspace.id)
    assert not vector_table_exists(workspace.id)


@pytest.mark.django_db(transaction=True)
def test_chunks_are_replaced_copied_and_deleted(vector_workspace):
    workspace_id = vector_workspace.id
    replace_chunks(
        workspace_id,
        1,
        [10, 11],
        [
            (10, 0, hash_of("hash-a"), vec(1.0)),
            (11, 0, hash_of("hash-b"), vec(0.0, 1.0)),
        ],
    )
    assert get_stored_hashes(workspace_id, 1, [10, 11, 12]) == {
        10: hash_of("hash-a"),
        11: hash_of("hash-b"),
    }

    replace_chunks(workspace_id, 1, [10], [(10, 0, hash_of("hash-c"), vec(1.0))])
    assert get_stored_hashes(workspace_id, 1, [10])[10] == hash_of("hash-c")

    copy_vectors(workspace_id, 1, 2)
    assert get_stored_hashes(workspace_id, 2, [10, 11]) == {
        10: hash_of("hash-c"),
        11: hash_of("hash-b"),
    }

    delete_chunks(workspace_id, [1], [10])
    assert get_stored_hashes(workspace_id, 1, [10, 11]) == {11: hash_of("hash-b")}
    delete_chunks(workspace_id, [1, 2])
    assert get_stored_hashes(workspace_id, 2, [10, 11]) == {}


@pytest.mark.django_db(transaction=True)
def test_exact_similarities_pick_the_best_chunk(vector_workspace):
    workspace_id = vector_workspace.id
    replace_chunks(
        workspace_id,
        1,
        [10],
        [(10, 0, "h", vec(0.0, 1.0)), (10, 1, "h", vec(1.0))],
    )
    replace_chunks(workspace_id, 2, [10], [(10, 0, "h", vec(0.5, 0.5))])

    result = search_module.get_exact_similarities(
        workspace_id, [1, 2], [10, 99], vec(1.0)
    )

    assert set(result) == {10}
    field_id, similarity = result[10]
    assert field_id == 1
    assert similarity == pytest.approx(1.0)


@pytest.mark.django_db(transaction=True)
def test_nearest_similarities_use_the_index(vector_workspace, data_fixture):
    workspace_id = vector_workspace.id
    table = data_fixture.create_database_table(
        database=data_fixture.create_database_application(workspace=vector_workspace)
    )
    field = data_fixture.create_text_field(table=table)
    model = table.get_model()
    rows = [model.objects.create(**{field.db_column: str(i)}) for i in range(3)]
    replace_chunks(
        workspace_id,
        field.id,
        [row.id for row in rows],
        [
            (rows[0].id, 0, "h", vec(1.0)),
            (rows[1].id, 0, "h", vec(0.9, 0.1)),
            (rows[2].id, 0, "h", vec(0.0, 1.0)),
        ],
    )

    result = search_module.get_nearest_similarities(
        workspace_id, [field.id], model.objects.all(), vec(1.0), limit=2
    )

    assert rows[0].id in result
    assert result[rows[0].id][1] == pytest.approx(1.0)
    assert len(result) <= 3


@pytest.mark.django_db(transaction=True)
def test_search_rows_ranks_by_meaning_and_applies_the_threshold(
    vector_workspace, data_fixture
):
    workspace_id = vector_workspace.id
    table = data_fixture.create_database_table(
        database=data_fixture.create_database_application(workspace=vector_workspace)
    )
    field = data_fixture.create_text_field(table=table)
    model = table.get_model()
    rows = [model.objects.create(**{field.db_column: str(i)}) for i in range(3)]
    replace_chunks(
        workspace_id,
        field.id,
        [row.id for row in rows],
        [
            (rows[0].id, 0, "h", vec(0.0, 1.0)),
            (rows[1].id, 0, "h", vec(1.0)),
            (rows[2].id, 0, "h", vec(0.6, 0.8)),
        ],
    )

    with patch.object(search_module, "embed_query", return_value=vec(1.0)):
        matches = search_module.search_rows(
            [field], "anything", model.objects.all(), limit=10
        )
        assert [m.row_id for m in matches][:2] == [rows[1].id, rows[2].id]
        assert matches[0].similarity == pytest.approx(1.0)
        assert all(m.field_id == field.id for m in matches)

        filtered = search_module.search_rows(
            [field], "anything", model.objects.all(), limit=10, min_similarity=0.5
        )
        assert [m.row_id for m in filtered] == [rows[1].id, rows[2].id]

        # Rows outside of the queryset are never returned.
        restricted = search_module.search_rows(
            [field], "anything", model.objects.filter(id=rows[2].id), limit=10
        )
        assert [m.row_id for m in restricted] == [rows[2].id]


@pytest.mark.django_db(transaction=True)
def test_search_without_a_vector_table_finds_nothing(pgvector_database, data_fixture):
    table = data_fixture.create_database_table()
    field = data_fixture.create_text_field(table=table)
    model = table.get_model()
    model.objects.create(**{field.db_column: "x"})

    with patch.object(search_module, "embed_query", return_value=vec(1.0)):
        matches = search_module.search_rows(
            [field], "unmatched query", model.objects.all(), limit=10
        )

    assert matches == []
