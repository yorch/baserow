from django.apps import AppConfig


class SsoConfig(AppConfig):
    name = "baserow.contrib.sso"
    label = "sso"

    def ready(self):
        from baserow.core.app_auth_providers.registries import (
            app_auth_provider_type_registry,
        )
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.registries import (
            auth_provider_type_registry,
            plugin_registry,
        )
        from baserow.core.user_sources.registries import user_source_type_registry

        from .app_auth_provider_types import (
            LocalBaserowPasswordAppAuthProviderType,
            OpenIdConnectAppAuthProviderType,
            SamlAppAuthProviderType,
        )
        from .auth_provider_types import (
            FacebookAuthProviderType,
            GitHubAuthProviderType,
            GitLabAuthProviderType,
            GoogleAuthProviderType,
            OpenIdConnectAuthProviderType,
            SamlAuthProviderType,
        )
        from .mcp import MCP_TOOL_TYPES
        from .plugins import SsoPlugin
        from .user_source_types import LocalBaserowUserSourceType

        plugin_registry.register(SsoPlugin())

        for provider_type in (
            SamlAuthProviderType,
            GoogleAuthProviderType,
            FacebookAuthProviderType,
            GitHubAuthProviderType,
            GitLabAuthProviderType,
            OpenIdConnectAuthProviderType,
        ):
            auth_provider_type_registry.register(provider_type())

        user_source_type_registry.register(LocalBaserowUserSourceType())

        for app_provider_type in (
            LocalBaserowPasswordAppAuthProviderType,
            SamlAppAuthProviderType,
            OpenIdConnectAppAuthProviderType,
        ):
            app_auth_provider_type_registry.register(app_provider_type())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())
