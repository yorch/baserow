"""
The staff-scoped MCP endpoint: an endpoint without a workspace that only staff users
can have, with its own tools, and whose staff status is checked on every request.
"""

import json
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import reverse

import pytest
from asgiref.sync import async_to_sync
from httpx import ASGITransport, AsyncClient
from mcp.shared.memory import (
    create_connected_server_and_client_session as client_session,
)

from baserow.core.mcp import BaserowMCPServer, current_key
from baserow.core.mcp.auth import is_endpoint_usable, resolve_bearer
from baserow.core.mcp.constants import SCOPE_ADMIN, SCOPE_WORKSPACE
from baserow.core.mcp.exceptions import MCPAdminScopeRequiresStaff, MCPToolsNotAvailable
from baserow.core.mcp.groups import mcp_tool_group_registry
from baserow.core.mcp.handler import MCPEndpointHandler
from baserow.core.mcp.models import MCPEndpoint
from baserow.core.mcp.registries import mcp_tool_registry
from tests.baserow.core.mcp.oauth.helpers import (
    REDIRECT_URI,
    authorize_query,
    cimd_client,
    pkce_pair,
)

ADMIN_TOOLS = [t.name for t in mcp_tool_registry.get_enabled_tools(SCOPE_ADMIN)]


def _call(endpoint, name, arguments=None, expect_error=False):
    async def inner():
        server = BaserowMCPServer()
        token = current_key.set(endpoint.key)
        try:
            async with client_session(server._mcp_server) as client:
                return await client.call_tool(name, arguments or {})
        finally:
            current_key.reset(token)

    with transaction.atomic():
        result = async_to_sync(inner)()
    assert result.isError is expect_error, result.content[0].text
    text = result.content[0].text
    return text if expect_error else json.loads(text)


def _admin_endpoint(data_fixture, user=None, tools=None, **kwargs):
    user = user or data_fixture.create_user(is_staff=True)
    return data_fixture.create_mcp_endpoint(
        user=user,
        workspace=None,
        allowed_tools=ADMIN_TOOLS if tools is None else tools,
        **kwargs,
    )


def test_admin_tools_are_in_the_admin_scope_with_correct_metadata():
    tools = mcp_tool_registry.get_enabled_tools(SCOPE_ADMIN)
    assert len(tools) >= 15
    names = {tool.name for tool in tools}
    assert {
        "admin_list_users",
        "admin_update_user",
        "admin_delete_user",
        "admin_disable_user_two_factor_auth",
        "admin_get_dashboard_stats",
        "admin_list_workspaces",
        "admin_delete_workspace",
        "admin_get_instance_settings",
        "admin_update_instance_settings",
        "admin_list_ai_providers",
        "admin_approve_user_template",
    } <= names
    # Impersonation hands out a session of another user, so it isn't offered.
    assert not [name for name in names if "impersonate" in name]
    for tool in tools:
        assert tool.group in {"admin_read", "admin_edit", "admin_delete"}
        assert mcp_tool_group_registry.get(tool.group).scope == SCOPE_ADMIN
        # Nothing offered to admin endpoints is read only and destructive.
        assert not (tool.read_only and tool.destructive)
        if tool.group == "admin_read":
            assert tool.read_only
        if tool.group == "admin_delete":
            assert tool.destructive and not tool.read_only
    assert mcp_tool_registry.match_by_name("admin_delete_user").destructive
    # No workspace tool is offered in the admin scope, and the other way around.
    workspace_names = {t.name for t in mcp_tool_registry.get_enabled_tools("workspace")}
    assert not names & workspace_names


@pytest.mark.django_db
def test_staff_can_create_an_admin_endpoint_with_read_tools(data_fixture):
    staff = data_fixture.create_user(is_staff=True)

    endpoint = MCPEndpointHandler().create_admin_endpoint(staff, "Admin")

    assert endpoint.workspace is None
    assert endpoint.scope == SCOPE_ADMIN and endpoint.is_admin
    assert endpoint.key and len(endpoint.key) == 32
    allowed = mcp_tool_registry.get_allowed_names(endpoint)
    assert "admin_list_users" in allowed
    assert "admin_delete_user" not in allowed
    assert all(mcp_tool_registry.match_by_name(n).read_only for n in allowed)


@pytest.mark.django_db
def test_a_user_who_is_not_staff_cannot_create_an_admin_endpoint(data_fixture):
    user = data_fixture.create_user()

    with pytest.raises(MCPAdminScopeRequiresStaff):
        MCPEndpointHandler().create_admin_endpoint(user, "Admin")
    with pytest.raises(MCPAdminScopeRequiresStaff):
        MCPEndpointHandler().grant_oauth_client(
            user, None, "client", "Client", ["admin_list_users"]
        )
    assert not MCPEndpoint.objects.exists()


@pytest.mark.django_db
def test_an_inactive_staff_user_cannot_create_an_admin_endpoint(data_fixture):
    user = data_fixture.create_user(is_staff=True, is_active=False)

    with pytest.raises(MCPAdminScopeRequiresStaff):
        MCPEndpointHandler().create_admin_endpoint(user, "Admin")


@pytest.mark.django_db
def test_tools_never_cross_scopes(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    workspace = data_fixture.create_workspace(user=staff)
    admin = _admin_endpoint(data_fixture, staff, tools=[*ADMIN_TOOLS, "list_tables"])
    member = data_fixture.create_mcp_endpoint(
        user=staff,
        workspace=workspace,
        allowed_tools=["list_tables", "admin_list_users"],
    )

    assert mcp_tool_registry.get_allowed_tool(admin, "admin_list_users")
    assert mcp_tool_registry.get_allowed_tool(admin, "list_tables") is None
    assert mcp_tool_registry.get_allowed_tool(member, "list_tables")
    # Even a staff user's workspace endpoint, with the name stored by mistake.
    assert mcp_tool_registry.get_allowed_tool(member, "admin_list_users") is None
    assert [t.name for t in mcp_tool_registry.get_allowed_tools(member)] == [
        "list_tables"
    ]
    assert all(
        t.scope == SCOPE_ADMIN for t in mcp_tool_registry.get_allowed_tools(admin)
    )


@pytest.mark.django_db
def test_allowed_tools_of_an_admin_endpoint_only_accept_admin_tools(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    endpoint = _admin_endpoint(data_fixture, staff, tools=["admin_list_users"])
    handler = MCPEndpointHandler()

    handler.update_allowed_tools(
        staff, endpoint, ["admin_list_users", "admin_get_user"]
    )
    endpoint.refresh_from_db()
    assert endpoint.allowed_tools == ["admin_list_users", "admin_get_user"]

    with pytest.raises(MCPToolsNotAvailable):
        handler.update_allowed_tools(staff, endpoint, ["list_tables"])

    workspace = data_fixture.create_workspace(user=staff)
    workspace_endpoint = data_fixture.create_mcp_endpoint(
        user=staff, workspace=workspace, allowed_tools=["list_tables"]
    )
    with pytest.raises(MCPToolsNotAvailable):
        handler.update_allowed_tools(staff, workspace_endpoint, ["admin_list_users"])


@pytest.mark.django_db
def test_a_demoted_user_cannot_add_tools_but_can_remove_them_and_delete(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    endpoint = _admin_endpoint(data_fixture, staff, tools=["admin_list_users"])
    staff.is_staff = False
    staff.save()
    handler = MCPEndpointHandler()

    with pytest.raises(MCPAdminScopeRequiresStaff):
        handler.update_allowed_tools(
            staff, endpoint, ["admin_list_users", "admin_get_user"]
        )
    handler.update_allowed_tools(staff, endpoint, [])
    handler.delete_endpoint(staff, endpoint)
    assert not MCPEndpoint.objects.filter(id=endpoint.id).exists()


@pytest.mark.django_db
def test_is_endpoint_usable_checks_staff_active_and_deletion_every_time(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    endpoint = _admin_endpoint(data_fixture, staff)
    endpoint = MCPEndpoint.objects.select_related("user", "user__profile").get(
        id=endpoint.id
    )
    assert is_endpoint_usable(endpoint)

    endpoint.user.is_staff = False
    assert not is_endpoint_usable(endpoint)
    endpoint.user.is_staff = True
    endpoint.user.is_active = False
    assert not is_endpoint_usable(endpoint)
    endpoint.user.is_active = True
    endpoint.user.profile.to_be_deleted = True
    assert not is_endpoint_usable(endpoint)


@pytest.mark.django_db
def test_resolve_bearer_rejects_a_key_after_the_user_loses_staff(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    endpoint = _admin_endpoint(data_fixture, staff)

    resolved, error = async_to_sync(resolve_bearer)(endpoint.key)
    assert resolved.id == endpoint.id and error is None

    staff.is_staff = False
    staff.save()
    assert async_to_sync(resolve_bearer)(endpoint.key) == (None, "invalid_token")


@pytest.mark.django_db
def test_staff_check_is_repeated_on_every_call_through_the_server(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    endpoint = _admin_endpoint(data_fixture, staff)

    stats = _call(endpoint, "admin_get_dashboard_stats")
    assert stats["total_users"] >= 1

    staff.is_staff = False
    staff.save()
    # The endpoint resolves no more, so the server answers as for a missing endpoint.
    assert "Endpoint not found" in _call(
        endpoint, "admin_get_dashboard_stats", expect_error=True
    )


@pytest.mark.django_db
def test_the_server_lists_only_the_admin_tools_of_an_admin_endpoint(data_fixture):
    endpoint = _admin_endpoint(data_fixture)

    async def inner():
        server = BaserowMCPServer()
        token = current_key.set(endpoint.key)
        try:
            async with client_session(server._mcp_server) as client:
                return await client.list_tools()
        finally:
            current_key.reset(token)

    tools = {t.name: t for t in async_to_sync(inner)().tools}
    assert set(tools) == set(ADMIN_TOOLS)
    assert tools["admin_list_users"].annotations.readOnlyHint is True
    assert tools["admin_delete_user"].annotations.destructiveHint is True


@pytest.mark.django_db
def test_admin_tools_run_as_the_staff_user_through_the_server(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    other = data_fixture.create_user(first_name="Findme Person")
    endpoint = _admin_endpoint(data_fixture, staff)

    users = _call(endpoint, "admin_list_users", {"search": "Findme"})

    assert [u["id"] for u in users["results"]] == [other.id]
    assert users["count"] == 1


@pytest.mark.django_db
def test_a_workspace_tool_is_not_found_on_an_admin_endpoint(data_fixture):
    endpoint = _admin_endpoint(data_fixture, tools=["list_workspaces", "list_tables"])

    assert _call(endpoint, "list_workspaces", expect_error=True) == (
        "Tool 'list_workspaces' not found."
    )


@pytest.mark.django_db
def test_admin_grants_are_unique_per_user_and_client(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    handler = MCPEndpointHandler()

    first, created = handler.grant_oauth_client(
        staff, None, "client", "Client", ["admin_list_users"]
    )
    second, created_again = handler.grant_oauth_client(
        staff, None, "client", "Client 2", ["admin_get_user"]
    )

    assert created and not created_again
    assert first.id == second.id
    assert second.allowed_tools == ["admin_get_user"]
    with pytest.raises(IntegrityError), transaction.atomic():
        MCPEndpoint.objects.create(
            user=staff, workspace=None, oauth_client_id="client", name="x"
        )


@pytest.mark.django_db
def test_deleting_a_workspace_keeps_the_admin_endpoint(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    workspace = data_fixture.create_workspace(user=staff)
    admin = _admin_endpoint(data_fixture, staff)
    member = data_fixture.create_mcp_endpoint(user=staff, workspace=workspace)

    workspace.delete()

    assert MCPEndpoint.objects.filter(id=admin.id).exists()
    assert not MCPEndpoint.objects.filter(id=member.id).exists()


# REST API


@pytest.mark.django_db
def test_api_creates_lists_updates_and_deletes_an_admin_endpoint(
    api_client, data_fixture
):
    staff, token = data_fixture.create_user_and_token(is_staff=True)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    response = api_client.post(
        reverse("api:mcp:list_endpoints"),
        {"name": "Admin", "scope": "admin"},
        format="json",
        **auth,
    )
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["scope"] == "admin"
    assert body["workspace_id"] is None and body["workspace_name"] is None
    assert body["key"]
    assert "admin_list_users" in body["allowed_tools"]

    response = api_client.get(reverse("api:mcp:list_endpoints"), **auth)
    assert [e["id"] for e in response.json()] == [body["id"]]

    url = reverse("api:mcp:endpoint", kwargs={"endpoint_id": body["id"]})
    response = api_client.patch(
        url,
        {"allowed_tools": ["admin_list_users", "admin_delete_user"]},
        format="json",
        **auth,
    )
    assert response.status_code == 200, response.content
    assert response.json()["allowed_tools"] == ["admin_list_users", "admin_delete_user"]

    response = api_client.patch(
        url, {"allowed_tools": ["list_tables"]}, format="json", **auth
    )
    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_MCP_TOOLS_NOT_AVAILABLE"

    assert api_client.get(url, **auth).status_code == 200
    assert api_client.delete(url, **auth).status_code == 204
    assert not MCPEndpoint.objects.exists()


@pytest.mark.django_db
def test_api_refuses_an_admin_endpoint_to_a_user_who_is_not_staff(
    api_client, data_fixture
):
    user, token = data_fixture.create_user_and_token()

    response = api_client.post(
        reverse("api:mcp:list_endpoints"),
        {"name": "Admin", "scope": "admin"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    assert response.status_code == 403
    assert response.json()["error"] == "ERROR_MCP_ADMIN_SCOPE_REQUIRES_STAFF"
    assert not MCPEndpoint.objects.exists()


@pytest.mark.django_db
def test_api_validates_the_workspace_of_the_scopes(api_client, data_fixture):
    staff, token = data_fixture.create_user_and_token(is_staff=True)
    workspace = data_fixture.create_workspace(user=staff)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}
    url = reverse("api:mcp:list_endpoints")

    response = api_client.post(
        url,
        {"name": "A", "scope": "admin", "workspace_id": workspace.id},
        format="json",
        **auth,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["workspace_id"]

    response = api_client.post(
        url, {"name": "A", "scope": "workspace"}, format="json", **auth
    )
    assert response.status_code == 400
    assert response.json()["detail"]["workspace_id"][0]["code"] == "required"

    response = api_client.post(
        url, {"name": "A", "workspace_id": workspace.id}, format="json", **auth
    )
    assert response.status_code == 200
    assert response.json()["scope"] == "workspace"


# OAuth


def _consent(api_client, token, client_id, body):
    _, challenge = pkce_pair()
    query = authorize_query(client_id, challenge)
    return api_client.post(
        reverse("api:mcp:oauth_consent"),
        {"query": query, "allow": True, **body},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )


@pytest.mark.django_db
def test_consent_offers_admin_tools_only_to_staff(client, api_client, data_fixture):
    staff, staff_token = data_fixture.create_user_and_token(is_staff=True)
    user, user_token = data_fixture.create_user_and_token()
    client_id = cimd_client(client)
    _, challenge = pkce_pair()
    query = authorize_query(client_id, challenge)
    url = reverse("api:mcp:oauth_consent")

    staff_data = api_client.get(
        url, {"query": query}, HTTP_AUTHORIZATION=f"JWT {staff_token}"
    ).json()
    user_data = api_client.get(
        url, {"query": query}, HTTP_AUTHORIZATION=f"JWT {user_token}"
    ).json()

    assert staff_data["admin_available"] is True
    assert {t["scope"] for t in staff_data["tools"]} == {"workspace", "admin"}
    assert {g["scope"] for g in staff_data["groups"]} == {"workspace", "admin"}
    assert user_data["admin_available"] is False
    assert {t["scope"] for t in user_data["tools"]} == {"workspace"}


@pytest.mark.django_db
def test_consent_creates_an_admin_grant_and_the_token_resolves_it(
    client, api_client, data_fixture
):
    staff, token = data_fixture.create_user_and_token(is_staff=True)
    client_id = cimd_client(client)
    verifier, challenge = pkce_pair()
    query = authorize_query(client_id, challenge)

    response = api_client.post(
        reverse("api:mcp:oauth_consent"),
        {
            "query": query,
            "allow": True,
            "scope": "admin",
            "tools": ["admin_list_users", "admin_get_user"],
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == 200, response.content
    grant = MCPEndpoint.objects.get(user=staff, oauth_client_id=client_id)
    assert grant.workspace is None and grant.allowed_tools == [
        "admin_list_users",
        "admin_get_user",
    ]

    code = parse_qs(urlparse(response.json()["redirect_url"]).query)["code"][0]
    response = client.post(
        "/oauth/token/",
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": verifier,
            "resource": settings.MCP_RESOURCE_URL,
        },
    )
    assert response.status_code == 200, response.content
    access_token = response.json()["access_token"]

    resolved, error = async_to_sync(resolve_bearer)(access_token)
    assert resolved.id == grant.id and error is None

    # A token that hasn't expired stops working as soon as the user isn't staff.
    staff.is_staff = False
    staff.save()
    assert async_to_sync(resolve_bearer)(access_token) == (None, "invalid_token")


@pytest.mark.django_db
def test_consent_refuses_an_admin_grant_for_a_user_who_is_not_staff(
    client, api_client, data_fixture
):
    user, token = data_fixture.create_user_and_token()
    response = _consent(
        api_client,
        token,
        cimd_client(client),
        {"scope": "admin", "tools": ["admin_list_users"]},
    )

    assert response.status_code == 403
    assert response.json()["error"] == "ERROR_MCP_ADMIN_SCOPE_REQUIRES_STAFF"
    assert not MCPEndpoint.objects.exists()


@pytest.mark.django_db
def test_consent_refuses_tools_of_the_other_scope(client, api_client, data_fixture):
    staff, token = data_fixture.create_user_and_token(is_staff=True)
    workspace = data_fixture.create_workspace(user=staff)
    client_id = cimd_client(client)

    response = _consent(
        api_client, token, client_id, {"scope": "admin", "tools": ["list_tables"]}
    )
    assert response.status_code == 400

    response = _consent(
        api_client,
        token,
        client_id,
        {"workspace_id": workspace.id, "tools": ["admin_list_users"]},
    )
    assert response.status_code == 400
    assert not MCPEndpoint.objects.exists()


@pytest.mark.django_db
def test_connections_list_admin_grants_only_while_staff(
    client, api_client, data_fixture
):
    staff, token = data_fixture.create_user_and_token(is_staff=True)
    MCPEndpointHandler().grant_oauth_client(
        staff, None, "client-1", "Client", ["admin_list_users"]
    )
    url = reverse("api:mcp:oauth_connections")
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    connections = api_client.get(url, **auth).json()["connections"]
    assert [(c["scope"], c["workspace_id"]) for c in connections] == [("admin", None)]

    staff.is_staff = False
    staff.save()
    assert api_client.get(url, **auth).json()["connections"] == []
