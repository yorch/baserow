"""The rows, tables, fields, views and trash tools that complete the MCP data plane."""

import json

from django.db import transaction
from django.test.utils import override_settings

import pytest
from asgiref.sync import async_to_sync
from mcp.shared.memory import (
    create_connected_server_and_client_session as client_session,
)

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.models import View
from baserow.core.mcp import BaserowMCPServer, current_key
from baserow.core.models import Application


def _call(endpoint, name, arguments=None):
    async def inner():
        token = current_key.set(endpoint.key)
        try:
            async with client_session(BaserowMCPServer()._mcp_server) as client:
                return await client.call_tool(name, arguments or {})
        finally:
            current_key.reset(token)

    with transaction.atomic():
        return async_to_sync(inner)()


def _ok(endpoint, name, arguments=None):
    result = _call(endpoint, name, arguments)
    assert result.isError is False, result.content[0].text
    return json.loads(result.content[0].text)


def _error(endpoint, name, arguments=None):
    result = _call(endpoint, name, arguments)
    assert result.isError is True
    return result.content[0].text


@pytest.fixture
def setup(data_fixture):
    endpoint = data_fixture.create_mcp_endpoint(allowed_tools=None)
    database = data_fixture.create_database_application(workspace=endpoint.workspace)
    table = data_fixture.create_database_table(database=database)
    name = data_fixture.create_text_field(table=table, name="Name", primary=True)
    price = data_fixture.create_number_field(table=table, name="Price")
    view = data_fixture.create_grid_view(table=table, name="Grid")
    model = table.get_model()
    rows = [
        model.objects.create(
            **{name.db_column: label, price.db_column: value, "order": order}
        )
        for label, value, order in [("B", 20, 1), ("A", 10, 2), ("C", 30, 3)]
    ]
    return endpoint, database, table, name, price, view, rows


def _allow(endpoint, *names):
    endpoint.allowed_tools = list(names)
    endpoint.save()


@pytest.mark.django_db
def test_list_rows_filters_orders_and_selects_fields(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "list_table_rows")

    result = _ok(
        endpoint,
        "list_table_rows",
        {
            "table_id": table.id,
            "filters": {
                "filter_type": "AND",
                "filters": [{"field": "Price", "type": "higher_than", "value": "10"}],
            },
            "order_by": ["-Name"],
            "include_fields": ["Name"],
        },
    )

    assert result["count"] == 2
    assert result["has_more"] is False
    assert [row["Name"] for row in result["results"]] == ["C", "B"]
    assert all("Price" not in row for row in result["results"])


@pytest.mark.django_db
def test_list_rows_excludes_fields_and_paginates(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "list_table_rows")

    result = _ok(
        endpoint,
        "list_table_rows",
        {"table_id": table.id, "exclude_fields": ["Price"], "size": 2, "page": 2},
    )

    assert result["count"] == 3
    assert [row["Name"] for row in result["results"]] == ["C"]
    assert "Price" not in result["results"][0]
    assert result["has_more"] is False


@pytest.mark.django_db
def test_list_rows_of_a_view_uses_its_filters_and_sorts(setup, data_fixture):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "list_table_rows")
    data_fixture.create_view_filter(
        view=view, field=price, type="higher_than", value="15"
    )
    data_fixture.create_view_sort(view=view, field=name, order="DESC")

    result = _ok(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": view.id}
    )

    assert [row["Name"] for row in result["results"]] == ["C", "B"]


@pytest.mark.django_db
def test_list_rows_rejects_a_view_of_another_table(setup, data_fixture):
    endpoint, database, table, *_ = setup
    _allow(endpoint, "list_table_rows")
    other = data_fixture.create_database_table(database=database)
    other_view = data_fixture.create_grid_view(table=other)

    assert "Not found" in _error(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": other_view.id}
    )


@pytest.mark.django_db
def test_list_rows_unknown_field_is_an_input_error(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "list_table_rows")

    message = _error(
        endpoint, "list_table_rows", {"table_id": table.id, "order_by": ["Nope"]}
    )

    assert "Internal error" not in message

    message = _error(
        endpoint, "list_table_rows", {"table_id": table.id, "include_fields": ["Nope"]}
    )
    assert "Unknown field names" in message


@pytest.mark.django_db
@override_settings(BASEROW_MCP_MAX_RESPONSE_CHARS=400)
def test_list_rows_response_is_cut_to_the_size_cap(setup, data_fixture):
    endpoint, _, table, name, *_ = setup
    _allow(endpoint, "list_table_rows")
    model = table.get_model()
    for _ in range(20):
        model.objects.create(**{name.db_column: "x" * 100})

    result = _ok(endpoint, "list_table_rows", {"table_id": table.id})

    assert result["truncated"] is True
    assert len(result["results"]) < 23
    assert len(json.dumps(result)) <= 500


@pytest.mark.django_db
def test_get_count_and_aggregate_rows(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "get_row", "count_rows", "aggregate_rows")

    row = _ok(endpoint, "get_row", {"table_id": table.id, "row_id": rows[1].id})
    assert row["Name"] == "A"
    assert "Not found" in _error(
        endpoint, "get_row", {"table_id": table.id, "row_id": 9999}
    )

    assert _ok(endpoint, "count_rows", {"table_id": table.id}) == {"count": 3}
    filtered = _ok(
        endpoint,
        "count_rows",
        {
            "table_id": table.id,
            "filters": {
                "filters": [{"field": "Name", "type": "contains", "value": "A"}]
            },
        },
    )
    assert filtered == {"count": 1}

    aggregated = _ok(
        endpoint,
        "aggregate_rows",
        {
            "table_id": table.id,
            "aggregations": [
                {"field": "Price", "type": "sum"},
                {"field": "Price", "type": "max"},
                {"field": "Name", "type": "empty_count"},
            ],
        },
    )
    assert aggregated["total"] == 3
    assert float(aggregated["results"]["Price:sum"]) == 60
    assert float(aggregated["results"]["Price:max"]) == 30
    assert aggregated["results"]["Name:empty_count"] == 0


@pytest.mark.django_db
def test_aggregate_rows_rejects_unknown_input(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "aggregate_rows")

    assert "Unknown aggregation" in _error(
        endpoint,
        "aggregate_rows",
        {"table_id": table.id, "aggregations": [{"field": "Price", "type": "nope"}]},
    )
    assert "Unknown field name" in _error(
        endpoint,
        "aggregate_rows",
        {"table_id": table.id, "aggregations": [{"field": "Nope", "type": "sum"}]},
    )
    assert "doesn't support" in _error(
        endpoint,
        "aggregate_rows",
        {"table_id": table.id, "aggregations": [{"field": "Name", "type": "sum"}]},
    )


@pytest.mark.django_db
def test_move_row_and_undo(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "move_row", "list_table_rows", "undo")

    _ok(
        endpoint,
        "move_row",
        {"table_id": table.id, "row_id": rows[2].id, "before_row_id": rows[0].id},
    )
    listed = _ok(endpoint, "list_table_rows", {"table_id": table.id})
    assert [row["Name"] for row in listed["results"]] == ["C", "B", "A"]

    _ok(endpoint, "undo")
    listed = _ok(endpoint, "list_table_rows", {"table_id": table.id})
    assert [row["Name"] for row in listed["results"]] == ["B", "A", "C"]


@pytest.mark.django_db
def test_row_history_lists_the_changes_of_a_row(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "update_rows", "list_row_history")

    _ok(
        endpoint,
        "update_rows",
        {"table_id": table.id, "rows": [{"id": rows[0].id, "Name": "Changed"}]},
    )
    history = _ok(
        endpoint, "list_row_history", {"table_id": table.id, "row_id": rows[0].id}
    )

    assert history["count"] == 1
    assert history["results"][0]["field_names"] == ["Name"]
    assert "Not found" in _error(
        endpoint, "list_row_history", {"table_id": table.id, "row_id": 9999}
    )


@pytest.mark.django_db
def test_create_rows_is_bounded(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "create_rows")

    message = _error(
        endpoint,
        "create_rows",
        {"table_id": table.id, "rows": [{"Name": "x"}] * 201},
    )

    assert "at most 200" in message or "too_long" in message or "200" in message


@pytest.mark.django_db
def test_update_and_delete_table_then_restore_from_trash(setup):
    endpoint, database, table, *_ = setup
    _allow(endpoint, "update_table", "delete_table", "list_trash", "restore_from_trash")

    renamed = _ok(endpoint, "update_table", {"table_id": table.id, "name": "Renamed"})
    assert renamed["updated_table"]["name"] == "Renamed"
    same = _ok(endpoint, "update_table", {"table_id": table.id, "name": "Renamed"})
    assert same["changed"] is False

    _ok(endpoint, "delete_table", {"table_id": table.id})
    assert Table.objects_and_trash.filter(id=table.id, trashed=True).exists()

    trash = _ok(endpoint, "list_trash", {})
    entry = next(e for e in trash["results"] if e["trash_item_type"] == "table")
    assert entry["trash_item_id"] == table.id

    _ok(
        endpoint,
        "restore_from_trash",
        {"trash_item_type": "table", "trash_item_id": table.id},
    )
    assert Table.objects_and_trash.filter(id=table.id, trashed=False).exists()


@pytest.mark.django_db
def test_delete_database_and_restore(setup):
    endpoint, database, *_ = setup
    _allow(endpoint, "delete_database", "list_trash", "restore_from_trash")

    result = _ok(endpoint, "delete_database", {"database_id": database.id})
    assert result["deleted_database"]["id"] == database.id
    assert Application.objects_and_trash.get(id=database.id).trashed is True

    _ok(
        endpoint,
        "restore_from_trash",
        {"trash_item_type": "application", "trash_item_id": database.id},
    )
    assert Application.objects_and_trash.get(id=database.id).trashed is False


@pytest.mark.django_db
def test_restore_from_trash_of_another_workspace_is_refused(setup, data_fixture):
    endpoint, *_ = setup
    _allow(endpoint, "restore_from_trash")
    other_table = data_fixture.create_database_table()
    other_table.trashed = True
    other_table.save()
    from baserow.core.trash.handler import TrashHandler

    TrashHandler.trash(
        other_table.database.workspace.users.first() or data_fixture.create_user(),
        other_table.database.workspace,
        other_table.database,
        other_table,
    )

    message = _error(
        endpoint,
        "restore_from_trash",
        {"trash_item_type": "table", "trash_item_id": other_table.id},
    )
    assert "not in the trash of this workspace" in message


@pytest.mark.django_db
def test_create_update_fields_of_more_types(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "create_fields", "update_fields", "get_table_schema")

    created = _ok(
        endpoint,
        "create_fields",
        {
            "table_id": table.id,
            "fields": [
                {"name": "Mail", "type": "email"},
                {"name": "Site", "type": "url"},
                {"name": "Phone", "type": "phone"},
                {
                    "name": "Time",
                    "type": "duration",
                    "settings": {"duration_format": "h:mm"},
                },
                {
                    "name": "Created",
                    "type": "created_on",
                    "settings": {"date_include_time": True},
                },
                {"name": "Changed", "type": "last_modified"},
                {"name": "Who", "type": "created_by"},
                {"name": "ChangedBy", "type": "last_modified_by"},
                {"name": "People", "type": "collaborator"},
                {"name": "Number", "type": "autonumber"},
                {"name": "Id", "type": "uuid"},
                {"name": "Go", "type": "button", "settings": {"label": "Open"}},
            ],
        },
    )

    assert "errors" not in created, created
    types = {f["name"]: f["type"] for f in created["created_fields"]}
    assert types == {
        "Mail": "email",
        "Site": "url",
        "Phone": "phone_number",
        "Time": "duration",
        "Created": "created_on",
        "Changed": "last_modified",
        "Who": "created_by",
        "ChangedBy": "last_modified_by",
        "People": "multiple_collaborators",
        "Number": "autonumber",
        "Id": "uuid",
        "Go": "button",
    }
    time_field = next(f for f in created["created_fields"] if f["name"] == "Time")
    assert time_field["settings"]["duration_format"] == "h:mm"

    updated = _ok(
        endpoint,
        "update_fields",
        {
            "fields": [
                {
                    "field_id": time_field["id"],
                    "settings": {"duration_format": "h:mm:ss"},
                }
            ]
        },
    )
    assert updated["updated_fields"][0]["settings"]["duration_format"] == "h:mm:ss"


@pytest.mark.django_db
def test_unknown_field_settings_are_refused(setup):
    endpoint, _, table, *_ = setup
    _allow(endpoint, "create_fields")

    result = _ok(
        endpoint,
        "create_fields",
        {
            "table_id": table.id,
            "fields": [{"name": "Mail", "type": "email", "settings": {"bogus": 1}}],
        },
    )

    assert result["changed"] is False
    assert "Unknown settings" in result["errors"][0]["message"]


@pytest.mark.django_db
def test_create_count_and_rollup_fields(setup, data_fixture):
    endpoint, database, table, *_ = setup
    _allow(endpoint, "create_fields")
    other = data_fixture.create_database_table(database=database, name="Other")
    data_fixture.create_text_field(table=other, name="N", primary=True)
    amount = data_fixture.create_number_field(table=other, name="Amount")
    link = data_fixture.create_link_row_field(
        table=table, link_row_table=other, name="Link"
    )

    result = _ok(
        endpoint,
        "create_fields",
        {
            "table_id": table.id,
            "fields": [
                {"name": "How many", "type": "count", "through_field": "Link"},
                {
                    "name": "Total",
                    "type": "rollup",
                    "through_field": "Link",
                    "target_field": "Amount",
                    "settings": {"rollup_function": "sum"},
                },
            ],
        },
    )

    assert "errors" not in result, result
    created = {f["name"]: f for f in result["created_fields"]}
    assert created["How many"]["type"] == "count"
    assert created["Total"]["type"] == "rollup"
    assert created["Total"]["target_field"] == amount.id
    assert created["Total"]["through_field"] == link.id


@pytest.mark.django_db
def test_change_primary_field_and_duplicate_field(setup):
    endpoint, _, table, name, price, *_ = setup
    _allow(endpoint, "change_primary_field", "duplicate_field")

    result = _ok(endpoint, "change_primary_field", {"field_id": price.id})
    assert result["primary_field"]["id"] == price.id
    assert result["previous_primary_field"]["id"] == name.id
    assert Field.objects.get(id=price.id).primary is True

    copy = _ok(endpoint, "duplicate_field", {"field_id": name.id, "with_data": True})
    assert copy["duplicated_field"]["name"] == "Name 2"
    model = table.get_model()
    copied_column = Field.objects.get(id=copy["duplicated_field"]["id"]).db_column
    assert sorted(getattr(row, copied_column) for row in model.objects.all()) == [
        "A",
        "B",
        "C",
    ]


@pytest.mark.django_db
def test_update_view_shares_and_rotates_public_link(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "update_view")

    shared = _ok(endpoint, "update_view", {"view_id": view.id, "public": True})
    url = shared["updated_view"]["public_url"]
    assert url.endswith(f"/public/grid/{View.objects.get(id=view.id).slug}")

    rotated = _ok(
        endpoint, "update_view", {"view_id": view.id, "rotate_public_link": True}
    )
    assert rotated["updated_view"]["public_url"] != url

    renamed = _ok(
        endpoint,
        "update_view",
        {"view_id": view.id, "name": "Renamed", "public": False, "filter_type": "OR"},
    )
    assert renamed["updated_view"]["name"] == "Renamed"
    assert renamed["updated_view"]["public_url"] is None
    assert renamed["updated_view"]["filter_type"] == "OR"


@pytest.mark.django_db
def test_duplicate_view(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "duplicate_view")

    copy = _ok(endpoint, "duplicate_view", {"view_id": view.id})

    assert copy["duplicated_view"]["id"] != view.id
    assert copy["duplicated_view"]["name"] == "Grid 2"


@pytest.mark.django_db
def test_view_filters_and_filter_groups(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(
        endpoint,
        "add_view_filter",
        "update_view_filter",
        "create_view_filter_group",
        "update_view_filter_group",
        "delete_view_filter_group",
        "list_table_rows",
    )

    group = _ok(
        endpoint, "create_view_filter_group", {"view_id": view.id, "filter_type": "OR"}
    )["created_filter_group"]
    assert group["filter_type"] == "OR"

    first = _ok(
        endpoint,
        "add_view_filter",
        {
            "view_id": view.id,
            "field_id": name.id,
            "type": "equal",
            "value": "A",
            "group_id": group["id"],
        },
    )["created_filter"]
    _ok(
        endpoint,
        "add_view_filter",
        {
            "view_id": view.id,
            "field_id": name.id,
            "type": "equal",
            "value": "B",
            "group_id": group["id"],
        },
    )
    listed = _ok(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": view.id}
    )
    assert sorted(row["Name"] for row in listed["results"]) == ["A", "B"]

    updated = _ok(
        endpoint, "update_view_filter", {"filter_id": first["id"], "value": "C"}
    )["updated_filter"]
    assert updated["value"] == "C"
    listed = _ok(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": view.id}
    )
    assert sorted(row["Name"] for row in listed["results"]) == ["B", "C"]

    changed = _ok(
        endpoint,
        "update_view_filter_group",
        {"group_id": group["id"], "filter_type": "AND"},
    )
    assert changed["updated_filter_group"]["filter_type"] == "AND"
    listed = _ok(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": view.id}
    )
    assert listed["results"] == []

    _ok(endpoint, "delete_view_filter_group", {"group_id": group["id"]})
    listed = _ok(
        endpoint, "list_table_rows", {"table_id": table.id, "view_id": view.id}
    )
    assert listed["count"] == 3


@pytest.mark.django_db
def test_filter_of_another_workspace_is_not_found(setup, data_fixture):
    endpoint, *_ = setup
    _allow(endpoint, "update_view_filter", "update_view_filter_group")
    other_view = data_fixture.create_grid_view()
    other_filter = data_fixture.create_view_filter(view=other_view)

    assert "Not found" in _error(
        endpoint, "update_view_filter", {"filter_id": other_filter.id, "value": "x"}
    )


@pytest.mark.django_db
def test_set_view_group_bys_replaces_the_grouping(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "set_view_group_bys")

    first = _ok(
        endpoint,
        "set_view_group_bys",
        {"view_id": view.id, "group_bys": [{"field_id": name.id}]},
    )
    assert [g["field_id"] for g in first["group_bys"]] == [name.id]

    second = _ok(
        endpoint,
        "set_view_group_bys",
        {
            "view_id": view.id,
            "group_bys": [
                {"field_id": price.id, "order": "DESC"},
                {"field_id": name.id},
            ],
        },
    )
    assert [(g["field_id"], g["order"]) for g in second["group_bys"]] == [
        (price.id, "DESC"),
        (name.id, "ASC"),
    ]

    cleared = _ok(endpoint, "set_view_group_bys", {"view_id": view.id, "group_bys": []})
    assert cleared["group_bys"] == []

    assert "once" in _error(
        endpoint,
        "set_view_group_bys",
        {
            "view_id": view.id,
            "group_bys": [{"field_id": name.id}, {"field_id": name.id}],
        },
    )


@pytest.mark.django_db
def test_update_view_field_options(setup):
    endpoint, _, table, name, price, view, rows = setup
    _allow(endpoint, "update_view_field_options")

    result = _ok(
        endpoint,
        "update_view_field_options",
        {
            "view_id": view.id,
            "field_options": [{"field_id": price.id, "options": {"width": 321}}],
        },
    )

    assert result == {"updated_fields": [price.id]}
    assert view.get_field_options()[0].width == 321 or any(
        option.width == 321 for option in view.get_field_options()
    )

    message = _error(
        endpoint,
        "update_view_field_options",
        {
            "view_id": view.id,
            "field_options": [{"field_id": price.id, "options": {"bogus": 1}}],
        },
    )
    assert "Unknown options" in message
