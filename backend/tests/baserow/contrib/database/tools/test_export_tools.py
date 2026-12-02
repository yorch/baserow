import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.database.tools.exports import (
    export_table,
    get_table_export,
    list_export_types,
)
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

EXPECTED = {
    "list_export_types": (True, False),
    "export_table": (False, False),
    "get_table_export": (True, False),
}


@pytest.fixture
def setup(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    table.get_model().objects.create()
    return user, ToolContext(user=user, workspace=table.database.workspace), table


@pytest.mark.django_db
def test_tools_are_registered_with_annotations(data_fixture):
    endpoint = data_fixture.create_mcp_endpoint(allowed_tools=list(EXPECTED))
    for name, (read_only, destructive) in EXPECTED.items():
        listed = async_to_sync(mcp_tool_registry.get(name).list)(endpoint)[0]
        assert listed.annotations.readOnlyHint is read_only
        assert listed.annotations.destructiveHint is destructive
        assert listed.annotations.openWorldHint is False


@pytest.mark.django_db
def test_list_export_types_includes_the_registered_types(setup):
    _, ctx, _ = setup
    types = {t["type"]: t for t in list_export_types(ctx)}
    assert "csv" in types
    assert {"json", "xml", "excel"} <= set(types)
    assert types["csv"]["file_extension"].lstrip(".") == "csv"


@pytest.mark.django_db(transaction=True)
def test_export_table_and_read_it_back(setup):
    user, ctx, table = setup
    job = export_table(ctx, table.id, "csv")
    assert job["table"] == table.id and job["exporter_type"] == "csv"
    assert get_table_export(ctx, job["id"])["id"] == job["id"]

    other = export_table(ctx, table.id, "json")
    assert other["exporter_type"] == "json"


@pytest.mark.django_db
def test_export_table_validates_input(setup):
    _, ctx, table = setup
    with pytest.raises(ToolInputError):
        export_table(ctx, table.id, "nope")
    with pytest.raises(ToolInputError):
        export_table(ctx, table.id, "csv", options={"view_id": 1})


@pytest.mark.django_db(transaction=True)
def test_exports_are_limited_to_the_workspace(data_fixture, setup):
    user, ctx, table = setup
    job = export_table(ctx, table.id, "csv")
    outsider = data_fixture.create_user()
    other = ToolContext(
        user=outsider, workspace=data_fixture.create_workspace(user=outsider)
    )
    with pytest.raises(Exception):
        export_table(other, table.id, "csv")
    with pytest.raises(Exception):
        get_table_export(other, job["id"])
