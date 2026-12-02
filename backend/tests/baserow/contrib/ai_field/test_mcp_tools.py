import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.ai_field import tools
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError


@pytest.fixture
def ai_setup(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    source = data_fixture.create_text_field(table=table, name="Name")
    field = FieldHandler().create_field(
        user,
        table,
        "ai",
        name="AI",
        ai_generative_ai_type="test_generative_ai",
        ai_generative_ai_model="test_1",
        ai_output_type="text",
        ai_prompt=f"concat('Hello ', get('fields.field_{source.id}'))",
    )
    model = table.get_model()
    rows = [model.objects.create(**{f"field_{source.id}": v}) for v in ("a", "b")]
    return user, table.database.workspace, table, source, field, rows


@pytest.mark.django_db
def test_tool_is_registered_as_open_world_destructive_edit(data_fixture):
    tool = mcp_tool_registry.get("generate_ai_field_values")
    assert tool.group == "database_edit"
    endpoint = data_fixture.create_mcp_endpoint(
        allowed_tools=["generate_ai_field_values"]
    )
    listed = async_to_sync(tool.list)(endpoint)[0]
    assert listed.annotations.readOnlyHint is False
    assert listed.annotations.destructiveHint is True
    assert listed.annotations.openWorldHint is True


@pytest.mark.django_db(transaction=True)
def test_generate_ai_field_values_starts_the_job(data_fixture, ai_setup):
    user, workspace, table, source, field, rows = ai_setup
    context = ToolContext(user=user, workspace=workspace)

    result = tools.generate_ai_field_values(context, field.id, row_ids=[rows[0].id])
    assert result["type"] == "generate_ai_values"
    assert result["id"]

    with pytest.raises(ToolInputError):
        tools.generate_ai_field_values(
            context, field.id, row_ids=[rows[0].id], view_id=1
        )
    with pytest.raises(ToolInputError):
        tools.generate_ai_field_values(context, field.id, row_ids=[])
    with pytest.raises(ToolInputError):
        tools.generate_ai_field_values(context, source.id)


@pytest.mark.django_db
def test_generate_ai_field_values_is_limited_to_the_workspace(data_fixture, ai_setup):
    user, workspace, table, source, field, rows = ai_setup
    outsider = data_fixture.create_user()
    other = data_fixture.create_workspace(user=outsider)

    with pytest.raises(Exception):
        tools.generate_ai_field_values(
            ToolContext(user=outsider, workspace=other), field.id
        )
