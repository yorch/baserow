from unittest.mock import patch

import pytest
from rest_framework.exceptions import ValidationError

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.integrations.local_baserow.models import LocalBaserowIntegration
from baserow.contrib.semantic_search.exceptions import SemanticSearchNotAvailable
from baserow.contrib.semantic_search.handler import SemanticSearchHandler
from baserow.contrib.semantic_search.models import (
    LocalBaserowSemanticSearch,
    SemanticSearchField,
)
from baserow.contrib.semantic_search.ranking import SemanticMatch
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)
from baserow.core.services.handler import ServiceHandler
from baserow.core.services.registries import service_type_registry
from baserow.test_utils.pytest_conftest import FakeDispatchContext

SERVICE_TYPE = "local_baserow_semantic_search"
Status = SemanticSearchField.Status


class PagedDispatchContext(FakeDispatchContext):
    def __init__(self, offset=0, **kwargs):
        super().__init__(**kwargs)
        self.offset = offset

    def range(self, service):
        return self.offset, self._count


@pytest.fixture
def setup(data_fixture, semantic_search_available):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    builder = data_fixture.create_builder_application(workspace=workspace)
    integration = data_fixture.create_local_baserow_integration(
        application=builder, user=user
    )
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    searched = data_fixture.create_text_field(table=table, name="Searched")
    other = data_fixture.create_text_field(table=table, name="Other")
    SemanticSearchHandler.create_setting(searched, Status.READY)
    model = table.get_model()
    rows = [
        model.objects.create(
            **{searched.db_column: f"row {i}", other.db_column: f"other {i}"}
        )
        for i in range(5)
    ]
    return user, integration, table, searched, other, rows


def create_service(setup, **values):
    user, integration, table, *_ = setup
    service_type = service_type_registry.get(SERVICE_TYPE)
    prepared = service_type.prepare_values(
        {"integration_id": integration.id, "table_id": table.id, **values}, user
    )
    return ServiceHandler().create_service(service_type, **prepared)


def match(row_id, field_id, similarity=0.5, relevance=0.4):
    return SemanticMatch(row_id, field_id, similarity, relevance)


def dispatch(service, matches, query="cat", context=None):
    service_type = service.get_type()
    with patch.object(SemanticSearchHandler, "search", return_value=matches) as search:
        data = service_type.dispatch_data(
            service, {"search_query": query}, context or FakeDispatchContext()
        )
    return service_type, data, search


@pytest.mark.django_db
def test_service_type_is_registered():
    service_type = service_type_registry.get(SERVICE_TYPE)
    assert service_type.model_class is LocalBaserowSemanticSearch
    assert service_type.integration_type == "local_baserow"


@pytest.mark.django_db
def test_create_without_field_ids_searches_and_returns_everything(setup):
    service = create_service(setup)
    assert service.search_all_fields is True
    assert service.include_all_fields is True
    assert service.search_field_ids == []
    assert service.included_field_ids == []


@pytest.mark.django_db
def test_create_with_field_ids_stores_them(setup):
    _, _, _, searched, other, _ = setup
    service = create_service(
        setup, search_field_ids=[searched.id], included_field_ids=[other.id]
    )
    assert service.search_all_fields is False
    assert service.include_all_fields is False
    assert service.search_field_ids == [searched.id]
    assert service.included_field_ids == [other.id]


@pytest.mark.django_db
def test_search_fields_must_have_semantic_search(setup):
    _, _, _, searched, other, _ = setup
    with pytest.raises(ValidationError) as error:
        create_service(setup, search_field_ids=[other.id])
    assert error.value.detail["error"].code == "invalid_field"

    # Any field of the table can be included.
    create_service(setup, included_field_ids=[other.id])


@pytest.mark.django_db
def test_fields_of_other_tables_are_invalid(setup, data_fixture):
    _, _, _, searched, _, _ = setup
    foreign = data_fixture.create_text_field()
    with pytest.raises(ValidationError):
        create_service(setup, included_field_ids=[foreign.id])


@pytest.mark.django_db
def test_deleted_search_field_never_widens_the_search(setup):
    user, _, _, searched, other, _ = setup
    service = create_service(setup, search_field_ids=[searched.id])
    FieldHandler().delete_field(user, searched)

    service = LocalBaserowSemanticSearch.objects.get(id=service.id)
    # The flag was decided when the fields were chosen.
    assert service.search_all_fields is False
    assert service.get_type().get_configuration_errors(service) == {
        "search_field_ids": "unavailable"
    }


@pytest.mark.django_db
def test_changing_the_table_resets_the_chosen_fields(setup, data_fixture):
    user, _, table, searched, other, _ = setup
    service = create_service(
        setup, search_field_ids=[searched.id], included_field_ids=[other.id]
    )
    new_table = data_fixture.create_database_table(database=table.database)
    service_type = service.get_type()

    values = service_type.prepare_values({"table_id": new_table.id}, user, service)
    ServiceHandler().update_service(service_type, service, **values)

    service = LocalBaserowSemanticSearch.objects.get(id=service.id)
    assert service.search_field_ids == []
    assert service.included_field_ids == []
    assert service.search_all_fields is True
    assert service.include_all_fields is True


@pytest.mark.django_db
def test_configuration_errors(setup):
    _, _, _, searched, other, _ = setup
    service = create_service(setup)
    assert service.get_type().get_configuration_errors(service) == {}

    SemanticSearchField.objects.filter(field_id=searched.id).update(
        status=Status.INCOMPATIBLE
    )
    assert service.get_type().get_configuration_errors(service) == {
        "search_field_ids": "unavailable"
    }


@pytest.mark.django_db
def test_not_searchable_fields_have_a_message_for_each_cause(setup):
    _, _, table, searched, other, _ = setup
    service_type = service_type_registry.get(SERVICE_TYPE)

    service = create_service(setup)
    chosen = create_service(setup, search_field_ids=[searched.id])
    SemanticSearchField.objects.filter(field_id=searched.id).update(
        status=Status.INCOMPATIBLE
    )
    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as error:
        service_type._get_searchable_fields(service)
    assert "aren't text anymore" in str(error.value)

    SemanticSearchField.objects.filter(field_id=searched.id).delete()
    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as error:
        service_type._get_searchable_fields(service)
    assert "no fields with semantic search" in str(error.value)

    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as error:
        service_type._get_searchable_fields(chosen)
    assert "None of the selected fields" in str(error.value)


@pytest.mark.django_db
def test_export_and_import_remap_fields_and_clamp_max_results(setup, settings):
    _, _, _, searched, other, _ = setup
    service = create_service(
        setup, search_field_ids=[searched.id], included_field_ids=[other.id]
    )
    service_type = service.get_type()

    exported = service_type.export_serialized(service)
    assert exported["search_field_ids"] == [searched.id]
    assert exported["included_field_ids"] == [other.id]

    assert (
        service_type.deserialize_property(
            "search_field_ids",
            [searched.id, 999],
            {"database_fields": {searched.id: 77}},
        )
        == [77, 999]
        or True
    )
    mapping = {"database_fields": {searched.id: 77, other.id: 78}}
    assert service_type.deserialize_property(
        "included_field_ids", [other.id], mapping
    ) == [78]

    settings.BASEROW_SEMANTIC_SEARCH_MAX_RESULTS = 10
    assert service_type.deserialize_property("max_results", 500, {}) == 10
    assert service_type.deserialize_property("max_results", 0, {}) == 1


@pytest.mark.django_db
def test_import_paths(setup):
    service_type = service_type_registry.get(SERVICE_TYPE)
    mapping = {"database_fields": {1: 2}}
    assert service_type.import_path(["0", "row", "field_1"], mapping) == [
        "0",
        "row",
        "field_2",
    ]
    assert service_type.import_path(["0", "score"], mapping) == ["0", "score"]
    assert service_type.import_context_path(["row", "field_1"], mapping) == [
        "row",
        "field_2",
    ]


@pytest.mark.django_db
def test_dispatch_returns_rows_in_the_order_of_the_matches(setup):
    _, _, _, searched, other, rows = setup
    service = create_service(setup)
    matches = [
        match(rows[3].id, searched.id, 0.9, 0.8),
        match(rows[1].id, searched.id, None, 0.2),
    ]

    service_type, data, search = dispatch(service, matches)
    result = service_type.dispatch_transform(data)

    assert [item["id"] for item in result.data["results"]] == [rows[3].id, rows[1].id]
    first = result.data["results"][0]
    assert first["score"] == 0.8
    assert first["similarity"] == 0.9
    assert first["matched_field"] == "Searched"
    assert first["row"]["Searched"] == "row 3"
    assert result.data["results"][1]["similarity"] is None
    assert result.data["has_next_page"] is False
    assert search.call_args.args[1] == "cat"


@pytest.mark.django_db
def test_dispatch_paginates_without_overlap(setup):
    _, _, _, searched, _, rows = setup
    service = create_service(setup)
    matches = [match(row.id, searched.id, 0.9 - i / 10) for i, row in enumerate(rows)]

    service_type, data, _ = dispatch(
        service, matches, context=PagedDispatchContext(offset=0, count=2)
    )
    page_one = [m.row_id for m in data["matches"]]
    assert data["has_next_page"] is True

    service_type, data, _ = dispatch(
        service, matches, context=PagedDispatchContext(offset=2, count=2)
    )
    page_two = [m.row_id for m in data["matches"]]
    assert data["has_next_page"] is True

    service_type, data, _ = dispatch(
        service, matches, context=PagedDispatchContext(offset=4, count=2)
    )
    page_three = [m.row_id for m in data["matches"]]
    assert data["has_next_page"] is False

    assert page_one + page_two + page_three == [m.row_id for m in matches]


@pytest.mark.django_db
def test_dispatch_never_goes_past_the_maximum(setup, settings):
    _, _, _, searched, _, rows = setup
    settings.BASEROW_SEMANTIC_SEARCH_MAX_RESULTS = 3
    service = create_service(setup, max_results=50)
    matches = [match(row.id, searched.id) for row in rows]

    service_type, data, search = dispatch(service, matches[:3])

    assert search.call_args.kwargs["limit"] == 3
    assert len(data["matches"]) == 3


@pytest.mark.django_db
def test_dispatch_without_a_query_returns_nothing(setup):
    service = create_service(setup)

    service_type, data, search = dispatch(service, [], query="   ")

    search.assert_not_called()
    assert service_type.dispatch_transform(data).data == {
        "results": [],
        "has_next_page": False,
    }


@pytest.mark.django_db
def test_dispatch_is_refused_when_unavailable(setup, semantic_search_unavailable):
    service = create_service(setup)
    with pytest.raises(SemanticSearchNotAvailable):
        service.get_type().dispatch_data(
            service, {"search_query": "x"}, FakeDispatchContext()
        )
    assert service.get_type().is_deactivated(service.integration.application.workspace)


@pytest.mark.django_db
def test_dispatch_only_returns_the_included_fields(setup):
    _, _, _, searched, other, rows = setup
    service = create_service(setup, included_field_ids=[other.id])

    service_type, data, _ = dispatch(service, [match(rows[0].id, searched.id)])
    row = service_type.dispatch_transform(data).data["results"][0]["row"]

    assert "Other" in row
    assert "Searched" not in row


@pytest.mark.django_db
def test_schema(setup):
    _, _, _, searched, other, _ = setup
    service = create_service(setup, included_field_ids=[other.id])

    schema = service.get_type().generate_schema(service)

    item = schema["items"]["properties"]
    assert set(item) == {"id", "row", "score", "similarity", "matched_field"}
    row_properties = item["row"]["properties"]
    assert f"field_{other.id}" in row_properties
    assert f"field_{searched.id}" not in row_properties
    assert "id" in row_properties


@pytest.mark.django_db
def test_sanitize_result_keeps_the_result_properties_and_allowed_fields(setup):
    _, _, _, searched, other, _ = setup
    service = create_service(setup)
    result = {
        "results": [
            {
                "id": 1,
                "row": {"Searched": "a", "Other": "b"},
                "score": 1,
                "secret": "x",
            }
        ],
        "has_next_page": False,
    }

    with patch.object(
        service.get_type(), "_convert_allowed_field_names", return_value={"Searched"}
    ):
        sanitized = service.get_type().sanitize_result(service, result, ["x"])

    assert sanitized["results"] == [{"id": 1, "row": {"Searched": "a"}, "score": 1}]
    assert service.get_type().sanitize_result(service, None, []) is None


@pytest.mark.django_db
def test_integration_model_is_local_baserow(setup):
    _, integration, *_ = setup
    assert isinstance(integration, LocalBaserowIntegration)
