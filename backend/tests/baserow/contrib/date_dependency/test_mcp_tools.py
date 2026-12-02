import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.date_dependency import tools
from baserow.contrib.date_dependency.models import DateDependency
from baserow.core.exceptions import UserNotInWorkspace
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

EXPECTED = {
    "get_date_dependency": (True, False),
    "create_date_dependency": (False, False),
    "update_date_dependency": (False, True),
    "delete_date_dependency": (False, True),
}


def ctx(user, workspace):
    return ToolContext(user=user, workspace=workspace)


@pytest.fixture
def setup(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    start = data_fixture.create_date_field(table=table, name="Start", primary=True)
    end = data_fixture.create_date_field(table=table, name="End")
    duration = data_fixture.create_duration_field(
        table=table, name="Duration", duration_format="d h"
    )
    link = FieldHandler().create_field(
        user,
        table,
        "link_row",
        name="Parents",
        link_row_table=table,
        has_related_field=False,
    )
    return user, table.database.workspace, table, start, end, duration, link


@pytest.mark.django_db
def test_tools_are_registered_with_annotations(data_fixture):
    endpoint = data_fixture.create_mcp_endpoint(allowed_tools=list(EXPECTED))
    for name, (read_only, destructive) in EXPECTED.items():
        tool = mcp_tool_registry.get(name)
        listed = async_to_sync(tool.list)(endpoint)[0]
        assert listed.annotations.title == tool.title
        assert listed.annotations.readOnlyHint is read_only
        assert listed.annotations.destructiveHint is destructive
        assert listed.annotations.openWorldHint is False


@pytest.mark.django_db(transaction=True)
def test_create_get_update_and_delete_date_dependency(data_fixture, setup):
    user, workspace, table, start, end, duration, link = setup

    assert tools.get_date_dependency(ctx(user, workspace), table.id) == {
        "date_dependency": None
    }

    created = tools.create_date_dependency(
        ctx(user, workspace),
        table.id,
        start.id,
        end.id,
        duration.id,
        dependency_linkrow_field_id=link.id,
    )["date_dependency"]
    assert created["type"] == "date_dependency"
    assert created["start_date_field_id"] == start.id
    assert created["dependency_linkrow_field_id"] == link.id
    assert created["is_valid"] is True
    assert DateDependency.objects.filter(table=table).count() == 1

    assert (
        tools.get_date_dependency(ctx(user, workspace), table.id)["date_dependency"][
            "id"
        ]
        == created["id"]
    )

    with pytest.raises(ToolInputError):
        tools.update_date_dependency(ctx(user, workspace), table.id)

    new_end = data_fixture.create_date_field(table=table, name="End 2")
    updated = tools.update_date_dependency(
        ctx(user, workspace), table.id, end_date_field_id=new_end.id
    )["date_dependency"]
    assert updated["end_date_field_id"] == new_end.id
    assert updated["start_date_field_id"] == start.id

    deleted = tools.delete_date_dependency(ctx(user, workspace), table.id)
    assert deleted == {"deleted": True, "table_id": table.id}
    assert not DateDependency.objects.filter(table=table).exists()
    with pytest.raises(ToolInputError):
        tools.delete_date_dependency(ctx(user, workspace), table.id)
    with pytest.raises(ToolInputError):
        tools.update_date_dependency(
            ctx(user, workspace), table.id, end_date_field_id=end.id
        )


@pytest.mark.django_db(transaction=True)
def test_create_date_dependency_validates_the_fields(data_fixture, setup):
    user, workspace, table, start, end, duration, link = setup
    text = data_fixture.create_text_field(table=table, name="Text")

    with pytest.raises(Exception) as error:
        tools.create_date_dependency(
            ctx(user, workspace), table.id, start.id, text.id, duration.id
        )
    assert "Invalid field type" in str(error.value.detail)
    assert not DateDependency.objects.filter(table=table).exists()

    tools.create_date_dependency(
        ctx(user, workspace), table.id, start.id, end.id, duration.id
    )
    with pytest.raises(Exception) as error:
        tools.create_date_dependency(
            ctx(user, workspace), table.id, start.id, end.id, duration.id
        )
    assert type(error.value).__name__ == "FieldRuleAlreadyExistsError"


@pytest.mark.django_db
def test_date_dependency_tools_check_the_workspace_and_permissions(data_fixture, setup):
    user, workspace, table, start, end, duration, link = setup
    other_table = data_fixture.create_database_table()
    outsider = data_fixture.create_user()

    with pytest.raises(Exception):
        tools.get_date_dependency(ctx(user, workspace), other_table.id)
    with pytest.raises((UserNotInWorkspace, Exception)):
        tools.get_date_dependency(ctx(outsider, workspace), table.id)
