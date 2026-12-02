import pytest

from baserow.contrib.database.tokens.models import Token
from baserow.contrib.database.tools import tokens, webhooks
from baserow.contrib.database.webhooks.models import TableWebhook
from baserow.core.exceptions import UserNotInWorkspace
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolFailedError, ToolInputError


def _ctx(user, workspace):
    return ToolContext(user=user, workspace=workspace)


@pytest.fixture
def setup(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    return user, workspace, table


@pytest.mark.django_db
def test_webhook_crud_never_returns_header_values(data_fixture, setup):
    user, workspace, table = setup
    ctx = _ctx(user, workspace)

    created = webhooks.create_webhook(
        ctx,
        table.id,
        "Hook",
        "https://example.com/hook",
        headers={"Authorization": "Bearer top-secret"},
    )
    assert created["header_names"] == ["Authorization"]
    assert "top-secret" not in str(created)
    assert {
        h.name: h.value
        for h in TableWebhook.objects.get(id=created["id"]).headers.all()
    } == {"Authorization": "Bearer top-secret"}

    listed = webhooks.list_webhooks(ctx, table.id)
    assert [w["id"] for w in listed] == [created["id"]]
    assert "top-secret" not in str(listed)

    updated = webhooks.update_webhook(ctx, created["id"], name="Renamed", active=False)
    assert updated["name"] == "Renamed" and updated["active"] is False

    assert webhooks.delete_webhook(ctx, created["id"]) == {
        "deleted": True,
        "webhook_id": created["id"],
    }
    assert not TableWebhook.objects.filter(id=created["id"]).exists()
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        webhooks.delete_webhook(ctx, created["id"])


@pytest.mark.django_db
def test_webhook_rejects_unknown_events_and_other_workspaces(data_fixture, setup):
    user, workspace, table = setup
    ctx = _ctx(user, workspace)

    with pytest.raises(ToolInputError, match="Unknown events"):
        webhooks.create_webhook(
            ctx,
            table.id,
            "Hook",
            "https://example.com",
            include_all_events=False,
            events=["nope"],
        )

    other_user = data_fixture.create_user()
    other_table = data_fixture.create_database_table(user=other_user)
    foreign = data_fixture.create_table_webhook(table=other_table)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        webhooks.update_webhook(ctx, foreign.id, name="x")
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        webhooks.delete_webhook(ctx, foreign.id)
    assert TableWebhook.objects.filter(id=foreign.id).exists()


@pytest.mark.django_db
def test_webhooks_need_workspace_membership(data_fixture, setup):
    _, workspace, table = setup
    stranger = data_fixture.create_user()

    with pytest.raises(Exception):
        webhooks.list_webhooks(_ctx(stranger, workspace), table.id)
    assert not TableWebhook.objects.filter(table=table).exists()


@pytest.mark.django_db
def test_api_tokens_never_return_the_key(data_fixture, setup):
    user, workspace, table = setup
    ctx = _ctx(user, workspace)

    created = tokens.create_api_token(ctx, "Integration")
    token = Token.objects.get(id=created["id"])
    assert created["key_hint"] == f"…{token.key[-4:]}"
    assert token.key not in str(created)

    listed = tokens.list_api_tokens(ctx)
    assert [t["id"] for t in listed] == [token.id]
    assert token.key not in str(listed)

    updated = tokens.update_api_token(
        ctx, token.id, name="Renamed", read=[["table", table.id]]
    )
    assert updated["name"] == "Renamed"

    with pytest.raises(ToolInputError, match="doesn't exist"):
        tokens.update_api_token(ctx, token.id, read=[["table", 999999]])

    assert tokens.delete_api_token(ctx, token.id)["deleted"] is True
    assert not Token.objects.filter(id=token.id).exists()


@pytest.mark.django_db
def test_api_tokens_are_limited_to_the_user_and_workspace(data_fixture, setup):
    user, workspace, table = setup
    other = data_fixture.create_user()
    other_workspace = data_fixture.create_workspace(user=other)
    foreign = Token.objects.create(
        user=other, workspace=other_workspace, name="Other", key="x" * 32
    )

    assert tokens.list_api_tokens(_ctx(user, workspace)) == []
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        tokens.delete_api_token(_ctx(user, workspace), foreign.id)
    assert Token.objects.filter(id=foreign.id).exists()
    with pytest.raises(UserNotInWorkspace):
        tokens.create_api_token(_ctx(other, workspace), "Nope")
