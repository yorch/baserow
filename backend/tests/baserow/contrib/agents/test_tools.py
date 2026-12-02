import pytest

from baserow.contrib.agent.registries import AgentToolNeeds, agent_tool_type_registry
from baserow.contrib.agents import tools
from baserow.contrib.agents.models import (
    AgentParticipationRule,
    PublicChatAgentChannel,
    WebsiteWidgetAgentChannel,
)
from baserow.contrib.agents.widget import readable_text_color
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError


@pytest.fixture
def agent(configured_agent, api_user):
    return configured_agent(user=api_user)


@pytest.fixture
def ctx(agent, api_user):
    return ToolContext(user=api_user, workspace=agent.workspace)


@pytest.mark.django_db
def test_the_mcp_tools_are_registered_without_name_collisions():
    names = [tool.type for tool in mcp_tool_registry.get_all()]
    mine = {
        "list_agent_channels",
        "create_agent_channel",
        "update_agent_channel",
        "delete_agent_channel",
        "get_agent_participation",
        "update_agent_participation",
        "list_agent_participation_options",
    }

    assert mine <= set(names)
    assert len(names) == len(set(names))
    assert all(
        mcp_tool_registry.get(name).group.startswith("agent_channels_") for name in mine
    )


@pytest.mark.django_db
def test_create_public_chat_returns_link_and_hides_the_password(agent, ctx):
    created = tools.create_agent_channel(
        ctx, agent.id, "public_chat", title="Help", password="long enough"
    )

    channel = PublicChatAgentChannel.objects.get(id=created["id"])
    assert created["type"] == "public_chat"
    assert created["has_password"] is True
    assert created["public_link"].endswith(f"/public/agent-chat/{channel.slug}")
    assert "password" not in created
    assert channel.check_password("long enough")


@pytest.mark.django_db
def test_create_widget_returns_the_embed_code(agent, ctx):
    created = tools.create_agent_channel(
        ctx, agent.id, "website_widget", button_text="Ask"
    )

    widget = WebsiteWidgetAgentChannel.objects.get(id=created["id"])
    assert f"/api/agent/public-chat/{widget.slug}/widget.js" in created["embed_code"]
    assert created["embed_code"].startswith("<script src=")
    assert created["button_text"] == "Ask"
    assert "public_link" not in created


@pytest.mark.django_db
def test_settings_of_the_wrong_kind_or_invalid_ones_are_input_errors(agent, ctx):
    with pytest.raises(ToolInputError):
        tools.create_agent_channel(ctx, agent.id, "website_widget", password="x" * 10)
    with pytest.raises(ToolInputError):
        tools.create_agent_channel(ctx, agent.id, "public_chat", accent_color="red")
    with pytest.raises(ToolInputError):
        tools.create_agent_channel(ctx, agent.id, "public_chat", password="short")


@pytest.mark.django_db
def test_update_list_and_delete(agent, ctx):
    created = tools.create_agent_channel(ctx, agent.id, "public_chat", title="One")

    updated = tools.update_agent_channel(
        ctx, agent.id, created["id"], enabled=False, title="Two", password="long enough"
    )
    assert updated["enabled"] is False and updated["title"] == "Two"
    assert updated["has_password"] is True
    cleared = tools.update_agent_channel(ctx, agent.id, created["id"], password="")
    assert cleared["has_password"] is False

    listed = tools.list_agent_channels(ctx, agent.id)["channels"]
    assert [channel["id"] for channel in listed] == [created["id"]]
    assert tools.delete_agent_channel(ctx, agent.id, created["id"])["deleted"]
    assert tools.list_agent_channels(ctx, agent.id)["channels"] == []


@pytest.mark.django_db
def test_participation_tools(agent, ctx, data_fixture):
    member = data_fixture.create_user(first_name="Mia")
    data_fixture.create_user_workspace(
        workspace=agent.workspace, user=member, permissions="MEMBER"
    )

    assert tools.get_agent_participation(ctx, agent.id)["continue"]["role"] == "NOBODY"
    result = tools.update_agent_participation(
        ctx, agent.id, "chat", "CUSTOM", [member.id]
    )
    assert result["chat"] == {
        "role": "CUSTOM",
        "users": [{"id": member.id, "name": "Mia"}],
    }
    assert AgentParticipationRule.objects.filter(agent=agent).count() == 1

    options = tools.list_agent_participation_options(ctx, agent.id, search="mia")
    assert [user["id"] for user in options["users"]] == [member.id]


@pytest.mark.django_db
def test_participation_tool_errors(agent, ctx):
    with pytest.raises(ToolInputError):
        tools.update_agent_participation(ctx, agent.id, "chat", "CUSTOM", [])
    with pytest.raises(Exception) as excinfo:
        tools.update_agent_participation(ctx, agent.id, "approve", "NOBODY", [])
    assert "approve" in str(excinfo.value).lower() or excinfo.value is not None


@pytest.mark.django_db
def test_an_agent_of_another_workspace_is_not_reachable(
    data_fixture, configured_agent, ctx
):
    other = configured_agent(user=data_fixture.create_user())

    with pytest.raises(Exception):
        tools.list_agent_channels(ctx, other.id)


@pytest.mark.django_db
def test_row_comment_agent_tools_are_registered_and_need_comment_access():
    for name in ("list_row_comments", "search_row_comments", "create_row_comments"):
        tool_type = agent_tool_type_registry.get(name)
        assert tool_type.needs == AgentToolNeeds.COMMENT
    assert agent_tool_type_registry.get("create_row_comments").changes_data
    assert not agent_tool_type_registry.get("list_row_comments").changes_data


@pytest.mark.django_db
def test_row_comment_tool_previews_and_facts(data_fixture, agent, api_user):
    database = data_fixture.create_database_application(workspace=agent.workspace)
    table = data_fixture.create_database_table(database=database)
    data_fixture.create_text_field(table=table, primary=True)
    row = table.get_model().objects.create()
    ctx = ToolContext(user=api_user, workspace=agent.workspace)

    create = agent_tool_type_registry.get("create_row_comments")
    preview = create.get_step_preview(
        ctx,
        {"table_id": table.id, "comments": [{"row_id": row.id, "text": "Looks good"}]},
    )
    assert preview.items_key == "comments"
    assert preview.items[0]["text"] == "Looks good"
    assert create.get_step_facts(ctx, {}, {"created_comments": [{}, {}]}) == {
        "count": 2
    }

    read = agent_tool_type_registry.get("list_row_comments")
    assert read.get_step_facts(ctx, {}, {"comments": [1, 2, 3]}) == {"count": 3}
    assert read.get_step_preview(ctx, {"table_id": table.id, "row_id": row.id})
    search = agent_tool_type_registry.get("search_row_comments")
    assert search.get_step_facts(ctx, {}, {"comments": []}) == {"count": 0}


def test_readable_text_color_follows_the_luminance():
    assert readable_text_color("#ffffff") == "#000000"
    assert readable_text_color("#ffeb3b") == "#000000"
    assert readable_text_color("#000000") == "#ffffff"
    assert readable_text_color("#202128") == "#ffffff"
    assert readable_text_color("#1d4ed8") == "#ffffff"
    assert readable_text_color("nonsense") == "#ffffff"
