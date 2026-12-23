from django.urls import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_401_UNAUTHORIZED

from baserow.contrib.database.api.views.serializers import ViewSerializer
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import (
    GridViewFieldOptions,
    ViewDecoration,
    ViewFilter,
    ViewSort,
)
from baserow.contrib.database.views.registries import (
    view_ownership_type_registry,
    view_type_registry,
)
from baserow.contrib.rbac.permission_manager import RolePermissionManagerType
from baserow.contrib.rbac.ws.pages import RestrictedViewPageType
from baserow.contrib.rbac.ws.realtime_rows import RestrictedViewRealtimeRowsType
from baserow.core.exceptions import PermissionDenied

from .helpers import assign, auth, set_workspace_role, setup


def _create_restricted_grid(data_fixture, admin, table):
    text = data_fixture.create_text_field(table=table, name="Name", primary=True)
    status = data_fixture.create_single_select_field(table=table, name="Status")
    region = data_fixture.create_text_field(table=table, name="Region")
    done = data_fixture.create_select_option(field=status, value="Done")
    todo = data_fixture.create_select_option(field=status, value="Todo")
    view = ViewHandler().create_view(
        admin, table, "grid", name="Restricted", ownership_type="restricted"
    )
    grid_view = view.specific
    GridViewFieldOptions.objects.create(
        grid_view=grid_view, field=text, hidden=False, order=0
    )
    GridViewFieldOptions.objects.create(
        grid_view=grid_view, field=status, hidden=False, order=1
    )
    GridViewFieldOptions.objects.create(
        grid_view=grid_view, field=region, hidden=True, order=2
    )
    ViewFilter.objects.create(
        view=view,
        field=status,
        type="single_select_not_equal",
        value=str(done.id),
    )
    ViewSort.objects.create(view=view, field=region, order=0, type="ASC")
    ViewDecoration.objects.create(
        view=view,
        type="background_color",
        value_provider_type="single_select_color",
        value_provider_conf={"field_id": status.id},
        order=0,
    )
    model = table.get_model()
    visible_row = model.objects.create(
        **{
            f"field_{text.id}": "Visible",
            f"field_{status.id}_id": todo.id,
            f"field_{region.id}": "North",
        }
    )
    hidden_row = model.objects.create(
        **{
            f"field_{text.id}": "Hidden",
            f"field_{status.id}_id": done.id,
            f"field_{region.id}": "North",
        }
    )
    return {
        "view": view,
        "grid_view": grid_view,
        "text": text,
        "status": status,
        "region": region,
        "visible_row": visible_row,
        "hidden_row": hidden_row,
    }


@pytest.mark.django_db
def test_restricted_view_ownership_type_is_registered(data_fixture):
    s = setup(data_fixture)
    restricted = view_ownership_type_registry.get("restricted")
    assert restricted.default_values_authorized_when_configured is True
    assert restricted.is_compatible_with_view_type(view_type_registry.get("grid"))
    assert not restricted.is_compatible_with_view_type(view_type_registry.get("form"))
    with pytest.raises(PermissionDenied):
        restricted.change_ownership_type(s["admin"], s["view"])
    assert isinstance(
        view_ownership_type_registry.get("restricted"),
        type(restricted),
    )


@pytest.mark.django_db
def test_restricted_view_can_be_created_but_not_switched(data_fixture, api_client):
    s = setup(data_fixture)
    response = api_client.post(
        reverse(
            "api:database:views:list",
            kwargs={"table_id": s["table"].id},
        ),
        {"name": "Restricted", "type": "grid", "ownership_type": "restricted"},
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    view_id = response.json()["id"]
    assert response.json()["ownership_type"] == "restricted"

    # The ownership type can't be changed away from restricted.
    response = api_client.patch(
        reverse("api:database:views:item", kwargs={"view_id": view_id}),
        {"ownership_type": "collaborative"},
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_restricted_view_permissions_filters_hidden_fields_and_serialization(
    data_fixture,
):
    s = setup(data_fixture)
    admin, editor, workspace, table = (
        s["admin"],
        s["editor"],
        s["workspace"],
        s["table"],
    )
    scene = _create_restricted_grid(data_fixture, admin, table)
    view = scene["view"]

    set_workspace_role(workspace, editor, "NO_ACCESS")
    assign(workspace, editor, "EDITOR", view)

    restricted = view_ownership_type_registry.get("restricted")
    assert restricted.enforce_apply_filters(admin, view) is False
    assert restricted.enforce_apply_filters(editor, view) is True
    assert restricted.get_hidden_field_ids_for_user(admin, view) == set()
    assert restricted.get_hidden_field_ids_for_user(editor, view) == {
        scene["region"].id
    }

    fields_queryset = restricted.enhance_list_fields_queryset(
        editor, view, Field.objects.filter(table=table)
    )
    field_ids = set(fields_queryset.values_list("id", flat=True))
    assert scene["region"].id not in field_ids
    assert scene["text"].id in field_ids

    assert restricted.can_modify_rows(view, []) is True
    assert restricted.can_modify_rows(view, [scene["visible_row"].id]) is True
    assert restricted.can_modify_rows(view, [scene["hidden_row"].id]) is False

    # The permissions object offers the editor the fields of the restricted view
    # too, otherwise the grid would render them read-only.
    permissions = RolePermissionManagerType().get_permissions_object(editor, workspace)
    assert permissions is not None
    write_fields = permissions["database.table.field.write_values"]
    assert write_fields["default"] is False
    assert {scene["text"].id, scene["status"].id} <= set(write_fields["exceptions"])
    read_fields = permissions["database.table.field.read"]
    assert {scene["text"].id, scene["status"].id} <= set(read_fields["exceptions"])

    # The editor receives the view without its filters, without sorts on hidden
    # fields and without decorations.
    views = list(
        ViewHandler().list_views(
            editor,
            table,
            filters=True,
            sortings=True,
            decorations=True,
            group_bys=True,
            default_row_values=True,
        )
    )
    restricted_view = next(v for v in views if v.id == view.id)
    serialized = view_type_registry.get_serializer(
        [restricted_view],
        ViewSerializer,
        filters=True,
        sortings=True,
        decorations=True,
        group_bys=True,
        default_row_values=True,
        context={"user": editor},
        many=True,
    ).data[0]
    assert serialized["filters"] == []
    assert serialized["filter_groups"] == []
    assert serialized["sortings"] == []
    assert serialized["decorations"] == []

    # The admin still sees the full configuration.
    admin_views = list(
        ViewHandler().list_views(
            admin,
            table,
            filters=True,
            sortings=True,
            decorations=True,
            group_bys=True,
            default_row_values=True,
        )
    )
    admin_view = next(v for v in admin_views if v.id == view.id)
    admin_serialized = view_type_registry.get_serializer(
        [admin_view],
        ViewSerializer,
        filters=True,
        sortings=True,
        decorations=True,
        group_bys=True,
        default_row_values=True,
        context={"user": admin},
        many=True,
    ).data[0]
    assert len(admin_serialized["filters"]) == 1
    assert len(admin_serialized["sortings"]) == 1
    assert len(admin_serialized["decorations"]) == 1


@pytest.mark.django_db
def test_restricted_view_ws_page_and_realtime_type(data_fixture):
    s = setup(data_fixture)
    admin, editor, workspace, table = (
        s["admin"],
        s["editor"],
        s["workspace"],
        s["table"],
    )
    scene = _create_restricted_grid(data_fixture, admin, table)
    view = scene["view"]
    set_workspace_role(workspace, editor, "NO_ACCESS")
    assign(workspace, editor, "EDITOR", view)

    page_type = RestrictedViewPageType()
    assert page_type.can_add(editor, "ws", view.id, table.id) is True
    assert page_type.can_add(s["nobody"], "ws", view.id, table.id) is False
    assert page_type.get_group_name(view.id, table.id) == f"restricted-view-{view.id}"
    assert (
        page_type.get_permission_channel_group_name(view.id, table.id)
        == f"permissions-table-{table.id}"
    )
    realtime_type = RestrictedViewRealtimeRowsType()
    from django.db.models import Q

    assert str(realtime_type.get_views_filter()) == str(Q(ownership_type="restricted"))


@pytest.mark.django_db
def test_restricted_view_editor_api_access(data_fixture, api_client):
    s = setup(data_fixture)
    admin, editor, workspace, table = (
        s["admin"],
        s["editor"],
        s["workspace"],
        s["table"],
    )
    scene = _create_restricted_grid(data_fixture, admin, table)
    view = scene["view"]
    set_workspace_role(workspace, editor, "NO_ACCESS")
    assign(workspace, editor, "EDITOR", view)
    headers = auth(data_fixture, editor)

    views_response = api_client.get(
        reverse("api:database:views:list", kwargs={"table_id": table.id})
        + "?include=filters,sortings,decorations",
        **headers,
    )
    print(
        "VIEWS",
        views_response.status_code,
        views_response.json()
        if views_response.status_code == 200
        else views_response.content[:300],
    )
    assert views_response.status_code == HTTP_200_OK, views_response.json()

    fields_response = api_client.get(
        reverse("api:database:fields:list", kwargs={"table_id": table.id})
        + f"?view={view.id}",
        **headers,
    )
    print("FIELDS", fields_response.status_code)
    assert fields_response.status_code == HTTP_200_OK, fields_response.json()
    field_names = [f["name"] for f in fields_response.json()]
    assert "Region" not in field_names
    assert "Name" in field_names

    rows_response = api_client.get(
        reverse("api:database:views:grid:list", kwargs={"view_id": view.id}),
        **headers,
    )
    assert rows_response.status_code == HTTP_200_OK, rows_response.json()
    assert [row["id"] for row in rows_response.json()["results"]] == [
        scene["visible_row"].id
    ]

    # The row edit modal fetches a single row in the context of the view.
    row_response = api_client.get(
        reverse(
            "api:database:rows:item",
            kwargs={"table_id": table.id, "row_id": scene["visible_row"].id},
        )
        + f"?view={view.id}&include=metadata",
        **headers,
    )
    assert row_response.status_code == HTTP_200_OK, row_response.json()

    # A row outside the view filters cannot be read through the view.
    hidden_row_response = api_client.get(
        reverse(
            "api:database:rows:item",
            kwargs={"table_id": table.id, "row_id": scene["hidden_row"].id},
        )
        + f"?view={view.id}",
        **headers,
    )
    assert hidden_row_response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_restricted_view_row_writes_and_hidden_metadata(data_fixture, api_client):
    s = setup(data_fixture)
    admin, editor, workspace, table = (
        s["admin"],
        s["editor"],
        s["workspace"],
        s["table"],
    )
    scene = _create_restricted_grid(data_fixture, admin, table)
    view = scene["view"]
    set_workspace_role(workspace, editor, "NO_ACCESS")
    assign(workspace, editor, "EDITOR", view)
    headers = auth(data_fixture, editor)
    batch_url = (
        reverse("api:database:rows:batch", kwargs={"table_id": table.id})
        + f"?view={view.id}&include_metadata=true"
    )
    status_field = scene["status"]
    done_id = status_field.select_options.get(value="Done").id
    todo_id = status_field.select_options.get(value="Todo").id

    response = api_client.post(
        batch_url,
        {
            "items": [
                {
                    f"field_{scene['text'].id}": "New hidden",
                    f"field_{status_field.id}": done_id,
                }
            ]
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    new_hidden_id = body["items"][0]["id"]
    assert body["metadata"]["hidden_row_ids"] == [new_hidden_id]

    response = api_client.post(
        batch_url,
        {
            "items": [
                {
                    f"field_{scene['text'].id}": "New visible",
                    f"field_{status_field.id}": todo_id,
                }
            ]
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["metadata"]["hidden_row_ids"] == []

    # A row outside the view filters cannot be modified through the view.
    response = api_client.patch(
        batch_url,
        {
            "items": [
                {
                    "id": scene["hidden_row"].id,
                    f"field_{scene['text'].id}": "Nope",
                }
            ]
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED

    response = api_client.patch(
        batch_url,
        {
            "items": [
                {
                    "id": scene["visible_row"].id,
                    f"field_{status_field.id}": done_id,
                }
            ]
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["metadata"]["hidden_row_ids"] == [scene["visible_row"].id]
