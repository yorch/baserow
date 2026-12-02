import dataclasses

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.core.action.registries import ActionType, ActionTypeDescription
from baserow.core.action.scopes import (
    WORKSPACE_ACTION_CONTEXT,
    RootActionScopeType,
    WorkspaceActionScopeType,
)
from baserow.core.models import Workspace

from .handler import MCPEndpointHandler
from .models import MCPEndpoint
from .registries import mcp_tool_registry


def _workspace_id(workspace: Workspace | None) -> int | None:
    return workspace.id if workspace else None


def _workspace_name(workspace: Workspace | None) -> str:
    return workspace.name if workspace else ""


def _scope(workspace_id: int | None):
    # Staff-scoped endpoints have no workspace, so their actions are in the root scope.
    if workspace_id is None:
        return RootActionScopeType.value()
    return WorkspaceActionScopeType.value(workspace_id)


class CreateMCPEndpointActionType(ActionType):
    type = "create_mcp_endpoint"
    description = ActionTypeDescription(
        _("Create MCP endpoint"),
        _(
            'An MCP Endpoint with name "%(endpoint_name)s" (%(endpoint_id)s) has been created'
        ),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        endpoint_name: str
        endpoint_key: str
        workspace_id: int | None
        workspace_name: str

    @classmethod
    def do(cls, user: AbstractUser, workspace: Workspace | None, name: str):
        """
        :param workspace: The workspace of the endpoint, None creates a
            staff-scoped endpoint.
        """

        handler = MCPEndpointHandler()
        if workspace is None:
            endpoint = handler.create_admin_endpoint(user, name)
        else:
            endpoint = handler.create_endpoint(user, workspace, name)
        cls.register_action(
            user,
            cls.Params(
                endpoint.id,
                endpoint.name,
                endpoint.key,
                _workspace_id(workspace),
                _workspace_name(workspace),
            ),
            cls.scope(_workspace_id(workspace)),
            workspace,
        )
        return endpoint

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)


class UpdateMCPEndpointActionType(ActionType):
    type = "update_mcp_endpoint"
    description = ActionTypeDescription(
        _("Update MCP endpoint name"),
        _(
            'The MCP Endpoint (%(endpoint_id)s) name changed from "%(original_endpoint_name)s" to "%(endpoint_name)s"'
        ),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        endpoint_name: str
        workspace_id: int | None
        workspace_name: str
        original_endpoint_name: str

    @classmethod
    def do(cls, user: AbstractUser, endpoint: MCPEndpoint, name: str):
        original_endpoint_name = endpoint.name
        workspace = endpoint.workspace

        endpoint = MCPEndpointHandler().update_endpoint(user, endpoint, name)

        cls.register_action(
            user,
            cls.Params(
                endpoint.id,
                endpoint.name,
                _workspace_id(workspace),
                _workspace_name(workspace),
                original_endpoint_name,
            ),
            cls.scope(_workspace_id(workspace)),
            workspace,
        )
        return endpoint

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)


class UpdateMCPEndpointToolsActionType(ActionType):
    type = "update_mcp_endpoint_tools"
    description = ActionTypeDescription(
        _("Change MCP tools"),
        _('The tools of "%(endpoint_name)s" (%(endpoint_id)s) changed'),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        endpoint_name: str
        workspace_id: int | None
        workspace_name: str
        original_allowed_tools: list[str]
        allowed_tools: list[str]
        tool_count: int

    @classmethod
    def do(cls, user: AbstractUser, endpoint: MCPEndpoint, names: list[str]):
        original = mcp_tool_registry.get_allowed_names(endpoint)
        workspace = endpoint.workspace

        endpoint = MCPEndpointHandler().update_allowed_tools(user, endpoint, names)

        cls.register_action(
            user,
            cls.Params(
                endpoint.id,
                endpoint.name,
                _workspace_id(workspace),
                _workspace_name(workspace),
                original,
                endpoint.allowed_tools,
                len(mcp_tool_registry.get_allowed_tools(endpoint)),
            ),
            cls.scope(_workspace_id(workspace)),
            workspace,
        )
        return endpoint

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)


class DeleteMCPEndpointActionType(ActionType):
    type = "delete_mcp_endpoint"
    description = ActionTypeDescription(
        _("Delete MCP endpoint"),
        _('The MCP Endpoint "%(endpoint_name)s" (%(endpoint_id)s) has been deleted'),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        endpoint_name: str
        endpoint_key: str
        workspace_id: int | None
        workspace_name: str

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        endpoint: MCPEndpoint,
    ):
        workspace = endpoint.workspace
        endpoint_id = endpoint.id
        endpoint_name = endpoint.name
        endpoint_key = endpoint.key

        MCPEndpointHandler().delete_endpoint(user, endpoint)

        cls.register_action(
            user,
            cls.Params(
                endpoint_id,
                endpoint_name,
                endpoint_key,
                _workspace_id(workspace),
                _workspace_name(workspace),
            ),
            cls.scope(_workspace_id(workspace)),
            workspace,
        )

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)


class ConnectMCPOAuthClientActionType(ActionType):
    type = "connect_mcp_oauth_client"
    description = ActionTypeDescription(
        _("Connect app to MCP"),
        _(
            '"%(client_name)s" was connected to the MCP server with %(tool_count)s tools'
        ),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        client_id: str
        client_name: str
        workspace_id: int | None
        workspace_name: str
        allowed_tools: list[str]
        tool_count: int
        reconnect: bool

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        workspace: Workspace | None,
        client_id: str,
        name: str,
        allowed_tools: list[str],
    ) -> MCPEndpoint:
        endpoint, created = MCPEndpointHandler().grant_oauth_client(
            user, workspace, client_id, name, allowed_tools
        )
        params = cls.Params(
            endpoint.id,
            client_id,
            name,
            _workspace_id(workspace),
            _workspace_name(workspace),
            endpoint.allowed_tools,
            len(mcp_tool_registry.get_allowed_tools(endpoint)),
            not created,
        )
        cls.register_action(
            user, params, cls.scope(_workspace_id(workspace)), workspace
        )
        return endpoint

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)


class DisconnectMCPOAuthClientActionType(ActionType):
    type = "disconnect_mcp_oauth_client"
    description = ActionTypeDescription(
        _("Disconnect app from MCP"),
        _('"%(client_name)s" was disconnected from the MCP server'),
        WORKSPACE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        endpoint_id: int
        client_id: str
        client_name: str
        workspace_id: int | None
        workspace_name: str

    @classmethod
    def do(cls, user: AbstractUser, endpoint: MCPEndpoint):
        workspace = endpoint.workspace
        params = cls.Params(
            endpoint.id,
            endpoint.oauth_client_id,
            endpoint.name,
            _workspace_id(workspace),
            _workspace_name(workspace),
        )

        MCPEndpointHandler().disconnect_oauth_grant(endpoint)

        cls.register_action(
            user, params, cls.scope(_workspace_id(workspace)), workspace
        )

    @classmethod
    def scope(cls, workspace_id: int | None):
        return _scope(workspace_id)
