from django.shortcuts import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import ViewDecoration
from baserow.contrib.database.views.registries import (
    decorator_type_registry,
    decorator_value_provider_type_registry,
    view_filter_type_registry,
)


def _conditional_conf(field_id, **overrides):
    color = {
        "id": "color-1",
        "color": "red",
        "operator": "AND",
        "filters": [
            {
                "id": "filter-1",
                "field": field_id,
                "type": "equal",
                "value": "a",
                "group": None,
            }
        ],
        "filter_groups": [],
    }
    color.update(overrides)
    return {"colors": [color]}


def _create_decoration(api_client, token, view, **body):
    return api_client.post(
        reverse("api:database:views:list_decorations", kwargs={"view_id": view.id}),
        body,
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )


def test_types_are_registered():
    assert set(decorator_type_registry.get_types()) >= {
        "left_border_color",
        "background_color",
    }
    for provider_type in ["single_select_color", "conditional_color"]:
        provider = decorator_value_provider_type_registry.get(provider_type)
        for decorator_type in ["left_border_color", "background_color"]:
            assert provider.decorator_is_compatible(
                decorator_type_registry.get(decorator_type)
            )


@pytest.mark.django_db
@pytest.mark.parametrize("decorator_type", ["left_border_color", "background_color"])
def test_create_single_select_decoration(api_client, data_fixture, decorator_type):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_single_select_field(table=table)
    view = data_fixture.create_grid_view(table=table)

    response = _create_decoration(
        api_client,
        token,
        view,
        type=decorator_type,
        value_provider_type="single_select_color",
        value_provider_conf={"field_id": field.id},
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["value_provider_conf"] == {"field_id": field.id}
    assert response.json()["type"] == decorator_type

    decoration = ViewDecoration.objects.get(id=response.json()["id"])
    response = api_client.patch(
        reverse(
            "api:database:views:decoration_item",
            kwargs={"view_decoration_id": decoration.id},
        ),
        {"value_provider_conf": {"field_id": None}},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["value_provider_conf"] == {"field_id": None}

    response = api_client.delete(
        reverse(
            "api:database:views:decoration_item",
            kwargs={"view_decoration_id": decoration.id},
        ),
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == 204


@pytest.mark.django_db
@pytest.mark.parametrize("decorator_type", ["left_border_color", "background_color"])
def test_create_conditional_decoration(api_client, data_fixture, decorator_type):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table)
    view = data_fixture.create_grid_view(table=table)
    conf = _conditional_conf(field.id)

    response = _create_decoration(
        api_client,
        token,
        view,
        type=decorator_type,
        value_provider_type="conditional_color",
        value_provider_conf=conf,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    returned = response.json()["value_provider_conf"]["colors"][0]
    assert returned["id"] == "color-1"
    assert returned["operator"] == "AND"
    assert returned["filters"][0]["field"] == field.id
    assert returned["filters"][0]["value"] == "a"


@pytest.mark.django_db
def test_conditional_decoration_defaults_and_empty_filters(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    view = data_fixture.create_grid_view(table=table)

    response = _create_decoration(
        api_client,
        token,
        view,
        type="background_color",
        value_provider_type="conditional_color",
        value_provider_conf={"colors": [{"id": "a", "color": "blue", "filters": []}]},
    )
    assert response.status_code == HTTP_200_OK, response.json()
    color = response.json()["value_provider_conf"]["colors"][0]
    assert color["operator"] == "AND"
    assert color["filters"] == []


@pytest.mark.django_db
def test_conditional_decoration_validation(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table)
    view = data_fixture.create_grid_view(table=table)

    def create(conf):
        return _create_decoration(
            api_client,
            token,
            view,
            type="background_color",
            value_provider_type="conditional_color",
            value_provider_conf=conf,
        )

    # A group can only be nested in an earlier group.
    conf = _conditional_conf(
        field.id,
        filter_groups=[
            {"id": "g1", "filter_type": "AND", "parent_group": "g2"},
            {"id": "g2", "filter_type": "OR", "parent_group": None},
        ],
    )
    response = create(conf)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "Filter group references a non-existent parent group." in str(
        response.json()
    )

    conf = _conditional_conf(field.id)
    conf["colors"][0]["filters"][0]["group"] = "missing"
    response = create(conf)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "Filter references a non-existent group." in str(response.json())

    conf = _conditional_conf(field.id)
    conf["colors"][0]["filters"][0]["type"] = "not_a_filter"
    assert create(conf).status_code == HTTP_400_BAD_REQUEST

    # Groups that are defined in order are accepted, and a null value becomes "".
    conf = _conditional_conf(
        field.id,
        filter_groups=[
            {"id": "g1", "parent_group": None},
            {"id": "g2", "filter_type": "OR", "parent_group": "g1"},
        ],
    )
    conf["colors"][0]["filters"][0]["group"] = "g2"
    conf["colors"][0]["filters"][0]["value"] = None
    response = create(conf)
    assert response.status_code == HTTP_200_OK, response.json()
    color = response.json()["value_provider_conf"]["colors"][0]
    assert color["filters"][0]["value"] == ""
    assert color["filter_groups"][0]["filter_type"] == "AND"


@pytest.mark.django_db
def test_decoration_with_incompatible_provider_or_view_type(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    form = data_fixture.create_form_view(table=table)
    grid = data_fixture.create_grid_view(table=table)
    data_fixture.register_temp_decorators_and_value_providers()

    response = _create_decoration(
        api_client,
        token,
        grid,
        type="tmp_decorator_type_3",
        value_provider_type="single_select_color",
        value_provider_conf={"field_id": None},
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert (
        response.json()["error"]
        == "ERROR_VIEW_DECORATION_VALUE_PROVIDER_NOT_COMPATIBLE"
    )

    response = _create_decoration(
        api_client,
        token,
        form,
        type="left_border_color",
        value_provider_type="single_select_color",
        value_provider_conf={"field_id": None},
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_VIEW_DECORATION_NOT_SUPPORTED"


@pytest.mark.django_db
def test_single_select_import_maps_field_ids(data_fixture):
    provider = decorator_value_provider_type_registry.get("single_select_color")
    value = {
        "type": "left_border_color",
        "value_provider_conf": {"field_id": 10},
    }
    result = provider.set_import_serialized_value(
        value, {"database_fields": {10: 99}}, {}
    )
    assert result["value_provider_conf"] == {"field_id": 99}
    # The original isn't modified and unknown fields become null.
    assert value["value_provider_conf"] == {"field_id": 10}
    assert provider.set_import_serialized_value(value, {"database_fields": {}}, {})[
        "value_provider_conf"
    ] == {"field_id": None}
    assert provider.set_import_serialized_value(
        {"value_provider_conf": {"field_id": None}}, {}, {}
    )["value_provider_conf"] == {"field_id": None}


@pytest.mark.django_db
def test_conditional_color_import(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_single_select_field(table=table)
    option = data_fixture.create_select_option(field=field, value="A")
    provider = decorator_value_provider_type_registry.get("conditional_color")

    filters = [
        {"id": "f1", "field": 5, "type": "single_select_equal", "value": "7"},
        {"id": "f2", "field": 6, "type": "equal", "value": "x"},
        {"id": "f3", "field": None, "type": None, "value": ""},
        {"id": "f4", "field": 5, "type": "not_a_filter_type", "value": "1"},
    ]
    value = {
        "value_provider_conf": {
            "colors": [
                # Templates don't have a color id.
                {"color": "red", "operator": "OR", "filters": filters},
                {"id": "keep", "color": "blue", "filters": []},
            ]
        }
    }
    id_mapping = {
        "database_fields": {5: field.id},
        "database_field_select_options": {7: option.id},
    }
    result = provider.set_import_serialized_value(
        value, id_mapping, {field.id: field.specific}
    )

    colors = result["value_provider_conf"]["colors"]
    assert colors[0]["id"]
    assert colors[1]["id"] == "keep"
    imported_filters = {f["id"]: f for f in colors[0]["filters"]}
    # Field 6 isn't part of the import and the unknown filter type can't be converted.
    assert set(imported_filters) == {"f1", "f3"}
    assert imported_filters["f1"]["field"] == field.id
    assert imported_filters["f1"]["value"] == str(option.id)
    assert imported_filters["f3"]["field"] is None


@pytest.mark.django_db
def test_import_export_view_with_decorations_remaps_fields(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_single_select_field(table=table)
    view = data_fixture.create_grid_view(table=table)
    ViewHandler().create_decoration(
        view,
        "background_color",
        "single_select_color",
        {"field_id": field.id},
        user=user,
    )
    duplicated = ViewHandler().duplicate_view(user, view)
    decoration = ViewDecoration.objects.get(view=duplicated)
    assert decoration.value_provider_conf == {"field_id": field.id}


@pytest.mark.django_db
def test_single_select_provider_unsets_field_on_delete_and_type_change(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field_1 = data_fixture.create_single_select_field(table=table)
    field_2 = data_fixture.create_single_select_field(table=table)
    field_3 = data_fixture.create_single_select_field(table=table)
    view = data_fixture.create_grid_view(table=table)
    decorations = [
        ViewHandler().create_decoration(
            view,
            "left_border_color",
            "single_select_color",
            {"field_id": field.id},
            user=user,
        )
        for field in (field_1, field_2, field_3)
    ]

    FieldHandler().delete_field(user, field_1)
    FieldHandler().update_field(user, field_2, new_type_name="text")
    # Changing to another single select doesn't impact the decoration.
    FieldHandler().update_field(user, field_3, name="Renamed")

    for decoration in decorations:
        decoration.refresh_from_db()
    assert decorations[0].value_provider_conf == {"field_id": None}
    assert decorations[1].value_provider_conf == {"field_id": None}
    assert decorations[2].value_provider_conf == {"field_id": field_3.id}


@pytest.mark.django_db
def test_conditional_provider_cleans_filters_on_delete_and_type_change(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text_field = data_fixture.create_text_field(table=table)
    number_field = data_fixture.create_number_field(table=table)
    other_field = data_fixture.create_text_field(table=table)
    view = data_fixture.create_grid_view(table=table)

    def f(filter_id, field, type_="equal", group=None):
        return {
            "id": filter_id,
            "field": field.id,
            "type": type_,
            "value": "1",
            "group": group,
        }

    conf = {
        "colors": [
            {
                "id": "c1",
                "color": "red",
                "operator": "AND",
                "filters": [
                    f("text", text_field),
                    f("number", number_field, "higher_than", group="child"),
                    f("other", other_field, group="parent"),
                ],
                "filter_groups": [
                    {"id": "parent", "filter_type": "AND", "parent_group": None},
                    {"id": "child", "filter_type": "OR", "parent_group": "parent"},
                    {"id": "empty", "filter_type": "OR", "parent_group": None},
                ],
            },
            {"id": "c2", "color": "blue", "filters": [], "filter_groups": []},
        ]
    }
    decoration = ViewHandler().create_decoration(
        view, "background_color", "conditional_color", conf, user=user
    )

    # Deleting a field removes its filters but not the groups that remain used.
    FieldHandler().delete_field(user, text_field)
    decoration.refresh_from_db()
    color = decoration.value_provider_conf["colors"][0]
    assert [x["id"] for x in color["filters"]] == ["number", "other"]
    # The `empty` group has no filter anymore, `parent` is kept as ancestor.
    assert [g["id"] for g in color["filter_groups"]] == ["parent", "child"]

    # The `higher_than` filter doesn't support text fields.
    assert not view_filter_type_registry.get("higher_than").field_is_compatible(
        data_fixture.create_text_field(table=table)
    )
    FieldHandler().update_field(user, number_field, new_type_name="text")
    decoration.refresh_from_db()
    color = decoration.value_provider_conf["colors"][0]
    assert [x["id"] for x in color["filters"]] == ["other"]
    assert [g["id"] for g in color["filter_groups"]] == ["parent"]

    # Nothing is saved when nothing changes.
    updated_on = decoration.value_provider_conf
    FieldHandler().update_field(user, other_field, name="New name")
    decoration.refresh_from_db()
    assert decoration.value_provider_conf == updated_on
    assert decoration.value_provider_conf["colors"][1]["filters"] == []
