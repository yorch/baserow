from django.apps import AppConfig


class AgentsConfig(AppConfig):
    name = "baserow.contrib.agents"
    label = "agents"

    def ready(self):
        from baserow.config.streaming import register_async_stream_path
        from baserow.contrib.agent.channels.registries import (
            agent_channel_type_registry,
        )
        from baserow.contrib.agent.registries import agent_tool_type_registry
        from baserow.core.action.registries import action_type_registry
        from baserow.core.mcp.groups import mcp_tool_group_registry
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.registries import (
            permission_manager_type_registry,
            plugin_registry,
            serialization_processor_registry,
        )

        from .actions import UpdateAgentParticipationRuleActionType
        from .agent_tools import (
            CreateRowCommentsAgentToolType,
            ListRowCommentsAgentToolType,
            SearchRowCommentsAgentToolType,
        )
        from .channel_types import (
            PublicChatAgentChannelType,
            WebsiteWidgetAgentChannelType,
        )
        from .mcp import (
            AgentChannelsDeleteMCPToolGroup,
            AgentChannelsEditMCPToolGroup,
            AgentChannelsReadMCPToolGroup,
            CreateAgentChannelMcpTool,
            DeleteAgentChannelMcpTool,
            GetAgentParticipationMcpTool,
            ListAgentChannelsMcpTool,
            ListAgentParticipationOptionsMcpTool,
            UpdateAgentChannelMcpTool,
            UpdateAgentParticipationMcpTool,
        )
        from .permission_manager import AgentParticipationPermissionManagerType
        from .plugins import AgentsPlugin
        from .serialization import AgentParticipationSerializationProcessorType

        agent_channel_type_registry.register(PublicChatAgentChannelType())
        agent_channel_type_registry.register(WebsiteWidgetAgentChannelType())
        action_type_registry.register(UpdateAgentParticipationRuleActionType())
        plugin_registry.register(AgentsPlugin())
        serialization_processor_registry.register(
            AgentParticipationSerializationProcessorType()
        )

        # The rules replace the core manager, which denies what only a rule grants.
        permission_manager_type_registry.unregister(
            AgentParticipationPermissionManagerType.type
        )
        permission_manager_type_registry.register(
            AgentParticipationPermissionManagerType()
        )

        for tool_type in (
            ListRowCommentsAgentToolType,
            SearchRowCommentsAgentToolType,
            CreateRowCommentsAgentToolType,
        ):
            agent_tool_type_registry.register(tool_type())

        for group in (
            AgentChannelsReadMCPToolGroup,
            AgentChannelsEditMCPToolGroup,
            AgentChannelsDeleteMCPToolGroup,
        ):
            mcp_tool_group_registry.register(group())
        for mcp_tool in (
            ListAgentChannelsMcpTool,
            CreateAgentChannelMcpTool,
            UpdateAgentChannelMcpTool,
            DeleteAgentChannelMcpTool,
            GetAgentParticipationMcpTool,
            ListAgentParticipationOptionsMcpTool,
            UpdateAgentParticipationMcpTool,
        ):
            mcp_tool_registry.register(mcp_tool())

        register_async_stream_path(
            "api:agent_public_chat_stream:stream", methods=("GET",)
        )

        import baserow.contrib.agents.receivers  # noqa: F401
