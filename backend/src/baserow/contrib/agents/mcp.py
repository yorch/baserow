from baserow.core.mcp.constants import SCOPE_WORKSPACE
from baserow.core.mcp.groups import AREA_WORKSPACE, MCPToolGroup
from baserow.core.mcp.registries import DomainFunctionMCPTool

from . import tools

GROUP_AGENT_CHANNELS_READ = "agent_channels_read"
GROUP_AGENT_CHANNELS_EDIT = "agent_channels_edit"
GROUP_AGENT_CHANNELS_DELETE = "agent_channels_delete"


class AgentChannelsReadMCPToolGroup(MCPToolGroup):
    type = GROUP_AGENT_CHANNELS_READ
    title = "Read agent channels and permissions"
    area = AREA_WORKSPACE
    read_only_preset = True
    order = 70
    scope = SCOPE_WORKSPACE


class AgentChannelsEditMCPToolGroup(MCPToolGroup):
    type = GROUP_AGENT_CHANNELS_EDIT
    title = "Manage agent channels and permissions"
    area = AREA_WORKSPACE
    order = 71
    scope = SCOPE_WORKSPACE


class AgentChannelsDeleteMCPToolGroup(MCPToolGroup):
    type = GROUP_AGENT_CHANNELS_DELETE
    title = "Delete agent channels"
    area = AREA_WORKSPACE
    order = 72
    scope = SCOPE_WORKSPACE


class ListAgentChannelsMcpTool(DomainFunctionMCPTool):
    type = "list_agent_channels"
    group = GROUP_AGENT_CHANNELS_READ
    title = "List agent channels"
    read_only = True
    function = tools.list_agent_channels


class CreateAgentChannelMcpTool(DomainFunctionMCPTool):
    type = "create_agent_channel"
    group = GROUP_AGENT_CHANNELS_EDIT
    title = "Add an agent channel"
    read_only = False
    destructive = False
    function = tools.create_agent_channel


class UpdateAgentChannelMcpTool(DomainFunctionMCPTool):
    type = "update_agent_channel"
    group = GROUP_AGENT_CHANNELS_EDIT
    title = "Update an agent channel"
    read_only = False
    destructive = True
    function = tools.update_agent_channel


class DeleteAgentChannelMcpTool(DomainFunctionMCPTool):
    type = "delete_agent_channel"
    group = GROUP_AGENT_CHANNELS_DELETE
    title = "Delete an agent channel"
    read_only = False
    destructive = True
    function = tools.delete_agent_channel


class GetAgentParticipationMcpTool(DomainFunctionMCPTool):
    type = "get_agent_participation"
    group = GROUP_AGENT_CHANNELS_READ
    title = "Get who takes part in an agent"
    read_only = True
    function = tools.get_agent_participation


class ListAgentParticipationOptionsMcpTool(DomainFunctionMCPTool):
    type = "list_agent_participation_options"
    group = GROUP_AGENT_CHANNELS_READ
    title = "List people a participation rule can name"
    read_only = True
    function = tools.list_agent_participation_options


class UpdateAgentParticipationMcpTool(DomainFunctionMCPTool):
    type = "update_agent_participation"
    group = GROUP_AGENT_CHANNELS_EDIT
    title = "Set who takes part in an agent"
    read_only = False
    destructive = True
    function = tools.update_agent_participation
