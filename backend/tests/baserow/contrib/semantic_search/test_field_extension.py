from django.urls import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.semantic_search.handler import SemanticSearchHandler
from baserow.contrib.semantic_search.models import (
    SemanticSearchField,
    SemanticSearchPendingUpdate,
)
from baserow.contrib.semantic_search.registries import (
    semantic_search_field_type_registry,
)
from baserow.core.registries import ImportExportConfig

Status = SemanticSearchField.Status


def get_setting(field):
    return SemanticSearchField.objects.filter(field_id=field.id).first()


def full_updates(field):
    return SemanticSearchPendingUpdate.objects.filter(field_id=field.id, row_id=None)


@pytest.fixture
def setup(data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    return user, token, table


@pytest.mark.django_db
def test_registry_lists_the_supported_types():
    assert {t.type for t in semantic_search_field_type_registry.get_all()} == {
        "text",
        "long_text",
        "url",
        "email",
        "phone_number",
        "formula",
        "lookup",
        "rollup",
        "ai",
    }


@pytest.mark.django_db
def test_registry_get_for_field_checks_the_value_type(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="Text")
    number = data_fixture.create_number_field(table=table, name="Number")
    text_formula = FieldHandler().create_field(
        user, table, "formula", name="Joined", formula="field('Text')"
    )
    number_formula = FieldHandler().create_field(
        user, table, "formula", name="Sum", formula="field('Number') + 1"
    )
    broken = data_fixture.create_formula_field(
        table=table, name="Broken", formula="1", formula_type="invalid"
    )

    registry = semantic_search_field_type_registry
    assert registry.get_for_field(text).type == "text"
    assert registry.get_for_field(number) is None
    assert registry.get_for_field(text_formula).type == "formula"
    assert registry.get_for_field(number_formula) is None
    assert registry.is_supported_type(number_formula)
    assert not registry.is_supported_type(number)
    assert registry.get_for_field(broken) is None


@pytest.mark.django_db
def test_text_like_types_return_the_text_of_their_rows(data_fixture, settings):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_long_text_field(table=table, name="Notes")
    model = table.get_model()
    row_a = model.objects.create(**{field.db_column: "Hello world"})
    model.objects.create(**{field.db_column: None})

    semantic_type = semantic_search_field_type_registry.get_for_field(field)
    values = dict(semantic_type.get_values(field, model.objects.all()))
    assert values[row_a.id] == "Hello world"
    assert semantic_type.get_texts(field, "Hello world") == ["Hello world"]
    assert semantic_type.get_texts(field, None) == []
    assert semantic_type.get_texts(field, "   ") == []

    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE = 10
    settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL = 2
    # Only the first 20 characters can be searched.
    assert semantic_type.get_texts(field, "x" * 100) == ["x" * 20]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "type_name,kwargs",
    [
        ("text", {}),
        ("long_text", {}),
        ("url", {}),
        ("email", {}),
        ("phone_number", {}),
    ],
)
def test_enable_and_disable_on_every_text_type(
    setup, api_client, semantic_search_available, type_name, kwargs
):
    user, token, table = setup
    headers = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    response = api_client.post(
        reverse("api:database:fields:list", kwargs={"table_id": table.id}),
        {"name": "Field", "type": type_name, "semantic_search_enabled": True},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["semantic_search_enabled"] is True
    assert response.json()["semantic_search_status"] == "indexing"
    field_id = response.json()["id"]
    assert SemanticSearchField.objects.filter(field_id=field_id).exists()
    assert full_updates_for_id(field_id).exists()

    response = api_client.patch(
        reverse("api:database:fields:item", kwargs={"field_id": field_id}),
        {"semantic_search_enabled": False},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["semantic_search_enabled"] is False
    assert response.json()["semantic_search_status"] is None
    assert not SemanticSearchField.objects.filter(field_id=field_id).exists()


def full_updates_for_id(field_id):
    return SemanticSearchPendingUpdate.objects.filter(field_id=field_id, row_id=None)


@pytest.mark.django_db
def test_response_of_a_field_without_the_setting(setup, api_client, data_fixture):
    user, token, table = setup
    field = data_fixture.create_text_field(table=table)
    response = api_client.get(
        reverse("api:database:fields:list", kwargs={"table_id": table.id}),
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()[0]["id"] == field.id
    assert response.json()[0]["semantic_search_enabled"] is False
    assert response.json()[0]["semantic_search_status"] is None


@pytest.mark.django_db
def test_enable_for_unsupported_type_is_a_400(
    setup, api_client, semantic_search_available
):
    user, token, table = setup
    response = api_client.post(
        reverse("api:database:fields:list", kwargs={"table_id": table.id}),
        {"name": "Number", "type": "number", "semantic_search_enabled": True},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED"
    assert "number" in response.json()["detail"]


@pytest.mark.django_db
def test_enable_when_unavailable_is_a_400(
    setup, api_client, semantic_search_unavailable
):
    user, token, table = setup
    response = api_client.post(
        reverse("api:database:fields:list", kwargs={"table_id": table.id}),
        {"name": "Text", "type": "text", "semantic_search_enabled": True},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE"


@pytest.mark.django_db
def test_status_is_unavailable_when_the_instance_cannot_index(
    setup, data_fixture, api_client, semantic_search_unavailable
):
    user, token, table = setup
    field = data_fixture.create_text_field(table=table)
    SemanticSearchField.objects.create(field=field, status=Status.READY)
    response = api_client.get(
        reverse("api:database:fields:item", kwargs={"field_id": field.id}),
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.json()["semantic_search_enabled"] is True
    assert response.json()["semantic_search_status"] == "unavailable"


@pytest.mark.django_db
def test_statuses_are_returned_as_stored(
    setup, data_fixture, api_client, semantic_search_available
):
    user, token, table = setup
    field = data_fixture.create_text_field(table=table)
    setting = SemanticSearchField.objects.create(field=field)
    for status in [Status.INDEXING, Status.READY, Status.ERROR, Status.INCOMPATIBLE]:
        setting.status = status
        setting.save()
        response = api_client.get(
            reverse("api:database:fields:item", kwargs={"field_id": field.id}),
            HTTP_AUTHORIZATION=f"JWT {token}",
        )
        assert response.json()["semantic_search_status"] == status


@pytest.mark.django_db
def test_type_conversion_to_number_disables(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    assert get_setting(field) is not None

    FieldHandler().update_field(user, field, new_type_name="number")
    assert get_setting(field) is None


@pytest.mark.django_db
def test_update_without_the_value_keeps_the_setting(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    FieldHandler().update_field(user, field, name="Renamed")
    assert get_setting(field) is not None


@pytest.mark.django_db
def test_converting_to_another_text_type_keeps_the_setting(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    field = FieldHandler().update_field(user, field, new_type_name="long_text")
    assert get_setting(field) is not None


@pytest.mark.django_db
def test_formula_changed_to_non_text_drops_the_setting_and_back_is_not_automatic(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    data_fixture.create_text_field(table=table, name="Text")
    formula = FieldHandler().create_field(
        user,
        table,
        "formula",
        name="Formula",
        formula="field('Text')",
        semantic_search_enabled=True,
    )
    assert get_setting(formula) is not None
    formula = FieldHandler().update_field(user, formula, formula="1 + 1")
    assert get_setting(formula) is None


@pytest.mark.django_db
def test_dependency_becoming_non_text_marks_incompatible_and_back_reindexes(
    setup, data_fixture, semantic_search_available, django_capture_on_commit_callbacks
):
    user, token, table = setup
    source = FieldHandler().create_field(user, table, "text", name="Source")
    formula = FieldHandler().create_field(
        user,
        table,
        "formula",
        name="Formula",
        formula="field('Source')",
        semantic_search_enabled=True,
    )
    SemanticSearchHandler.set_status(formula, Status.READY)
    SemanticSearchPendingUpdate.objects.all().delete()

    with django_capture_on_commit_callbacks(execute=True):
        FieldHandler().update_field(user, source, new_type_name="number")
    assert get_setting(formula).status == Status.INCOMPATIBLE
    # The vectors are marked for deletion, and nothing is queued for the field.
    assert SemanticSearchPendingUpdate.objects_and_trash.filter(
        field_id=formula.id, deletion_workspace_id__isnull=False
    ).exists()

    FieldHandler().update_field(user, source, new_type_name="text")
    assert get_setting(formula).status == Status.INDEXING
    assert full_updates(formula).exists()
    # The mark for deletion is replaced by the update.
    assert not SemanticSearchPendingUpdate.objects_and_trash.filter(
        field_id=formula.id, deletion_workspace_id__isnull=False
    ).exists()


@pytest.mark.django_db
def test_incompatible_formula_converted_to_text_field_reindexes(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    source = FieldHandler().create_field(user, table, "text", name="Source")
    formula = FieldHandler().create_field(
        user,
        table,
        "formula",
        name="Formula",
        formula="field('Source')",
        semantic_search_enabled=True,
    )
    FieldHandler().update_field(user, source, new_type_name="number")
    assert get_setting(formula).status == Status.INCOMPATIBLE

    FieldHandler().update_field(user, formula, new_type_name="text")
    assert get_setting(formula).status == Status.INDEXING
    assert full_updates(formula).exists()


@pytest.mark.django_db
def test_duplicate_copies_the_setting_and_the_vectors_of_data(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    SemanticSearchPendingUpdate.objects.all().delete()

    copy, _ = FieldHandler().duplicate_field(user, field, duplicate_data=True)
    assert get_setting(copy) is not None
    assert full_updates(copy).get().copy_vectors_from_field_id == field.id

    copy_without_data, _ = FieldHandler().duplicate_field(
        user, field, duplicate_data=False
    )
    assert get_setting(copy_without_data) is not None
    assert full_updates(copy_without_data).get().copy_vectors_from_field_id is None


@pytest.mark.django_db
def test_duplicate_of_a_disabled_field_has_no_setting(
    setup, data_fixture, semantic_search_available
):
    user, token, table = setup
    field = data_fixture.create_text_field(table=table)
    copy, _ = FieldHandler().duplicate_field(user, field)
    assert get_setting(copy) is None


@pytest.mark.django_db
def test_export_and_import_round_trip(setup, data_fixture, semantic_search_available):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    plain = data_fixture.create_text_field(table=table, name="Plain")

    field_type = field_type_registry.get("text")
    exported = field_type.export_serialized(field)
    assert exported["extensions"] == {"semantic_search": {"enabled": True}}
    assert "extensions" not in field_type.export_serialized(plain)

    config = ImportExportConfig(include_permission_data=False)
    other_table = data_fixture.create_database_table(user=user)
    imported = field_type.import_serialized(
        other_table, {**exported, "name": "Imported"}, config, {}, None
    )
    assert get_setting(imported) is not None
    # The rows aren't imported yet, so nothing was started, but it's queued.
    assert full_updates(imported).exists()


@pytest.mark.django_db
def test_import_with_reduced_disk_space_does_not_queue(
    setup, semantic_search_available
):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    field_type = field_type_registry.get("text")
    exported = field_type.export_serialized(field)

    config = ImportExportConfig(
        include_permission_data=False, reduce_disk_space_usage=True
    )
    imported = field_type.import_serialized(
        table, {**exported, "name": "Imported"}, config, {}, None
    )
    assert get_setting(imported) is not None
    assert not full_updates(imported).exists()


@pytest.mark.django_db
def test_import_reuses_vectors_for_a_duplicate_only(setup, semantic_search_available):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    field_type = field_type_registry.get("text")
    exported = field_type.export_serialized(field)

    duplicate = ImportExportConfig(include_permission_data=False, is_duplicate=True)
    imported = field_type.import_serialized(
        table, {**exported, "name": "Copy"}, duplicate, {}, None
    )
    assert full_updates(imported).get().copy_vectors_from_field_id == field.id

    template = ImportExportConfig(
        include_permission_data=False, is_duplicate=True, is_template=True
    )
    imported = field_type.import_serialized(
        table, {**exported, "name": "Template"}, template, {}, None
    )
    assert full_updates(imported).get().copy_vectors_from_field_id is None

    structure = ImportExportConfig(
        include_permission_data=False, is_duplicate=True, only_structure=True
    )
    imported = field_type.import_serialized(
        table, {**exported, "name": "Structure"}, structure, {}, None
    )
    assert full_updates(imported).get().copy_vectors_from_field_id is None


@pytest.mark.django_db
def test_export_of_an_unsaved_field_is_empty(data_fixture):
    from baserow.contrib.database.fields.models import TextField

    extension = field_extension()
    assert extension.export_serialized(TextField(name="Unsaved"), None) == {}


def field_extension():
    from baserow.contrib.database.fields.registries import field_extension_registry

    return field_extension_registry.get("semantic_search")


@pytest.mark.django_db
def test_export_prepared_values_for_undo(setup, semantic_search_available):
    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    assert field_extension().export_prepared_values(field) == {
        "semantic_search_enabled": True
    }
    SemanticSearchHandler.disable(field)
    assert field_extension().export_prepared_values(field) == {
        "semantic_search_enabled": False
    }


@pytest.mark.django_db
def test_trashed_field_is_not_queued_and_restore_reindexes(
    setup, semantic_search_available
):
    from baserow.contrib.database.fields.handler import FieldHandler
    from baserow.core.trash.handler import TrashHandler

    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    SemanticSearchPendingUpdate.objects.all().delete()

    FieldHandler().delete_field(user, field)
    from baserow.contrib.database.search.registries import search_data_updater_registry

    updater = search_data_updater_registry.get("semantic_search")
    # Trashed fields are skipped.
    assert updater.queue(table, [field.id], None) is False
    assert get_setting(field) is not None

    TrashHandler.restore_item(user, "field", field.id)
    assert full_updates(field).exists()
    assert get_setting(field).status == Status.INDEXING


@pytest.mark.django_db(transaction=True)
def test_permanently_deleted_field_marks_its_vectors_on_commit(setup, fake_vectors):
    from baserow.core.trash.handler import TrashHandler

    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    workspace_id = table.database.workspace_id
    FieldHandler().delete_field(user, field)
    TrashHandler.empty(user, workspace_id, table.database.id)
    TrashHandler.permanently_delete_marked_trash()

    assert SemanticSearchPendingUpdate.objects_and_trash.filter(
        field_id=field.id, row_id=None, deletion_workspace_id=workspace_id
    ).exists()
    assert not SemanticSearchField.objects.filter(field_id=field.id).exists()


@pytest.mark.django_db
def test_row_changes_are_queued_per_row(setup, data_fixture, semantic_search_available):
    from baserow.contrib.database.search.registries import search_data_updater_registry

    user, token, table = setup
    field = FieldHandler().create_field(
        user, table, "text", name="Text", semantic_search_enabled=True
    )
    other = data_fixture.create_text_field(table=table, name="Other")
    SemanticSearchPendingUpdate.objects.all().delete()

    updater = search_data_updater_registry.get("semantic_search")
    assert updater.queue(table, [other.id], [1]) is False
    assert updater.queue(table, None, [1, 2, 2]) is True
    assert sorted(
        SemanticSearchPendingUpdate.objects.filter(field_id=field.id).values_list(
            "row_id", flat=True
        )
    ) == [1, 2]


@pytest.mark.django_db
def test_field_models_with_their_own_getattr_have_no_setting(setup, data_fixture):
    # The AI field replaces the error of a missing reverse relation with its own.
    data_fixture.register_fake_generate_ai_type()
    user, _, table = setup
    field = FieldHandler().create_field(
        user,
        table,
        "ai",
        name="AI",
        ai_generative_ai_type="test_generative_ai",
        ai_generative_ai_model="test_1",
        ai_output_type="text",
        ai_prompt="'x'",
    )

    assert SemanticSearchHandler.get_setting(field) is None
    assert SemanticSearchHandler.is_enabled(field) is False
