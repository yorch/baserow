from django.apps import AppConfig
from django.db.models.signals import post_migrate


def sync_roles_after_migrate(sender, **kwargs):
    """Creates the default roles once the tables of this app exist."""

    from .roles import sync_default_roles

    if sender.label != "rbac":
        return
    sync_default_roles()


class RbacConfig(AppConfig):
    name = "baserow.contrib.rbac"
    label = "rbac"

    def ready(self):
        from baserow.api.user.registries import member_data_registry
        from baserow.api.workspaces.invitations.registries import (
            invitation_data_registry,
        )
        from baserow.core.action.registries import (
            action_scope_registry,
            action_type_registry,
        )
        from baserow.core.identities.registries import identity_extension_type_registry
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.registries import (
            invitation_link_scope_type_registry,
            object_scope_type_registry,
            operation_type_registry,
            permission_manager_type_registry,
            plugin_registry,
            serialization_processor_registry,
            subject_type_registry,
        )
        from baserow.core.trash.registries import trash_item_type_registry

        from . import receivers  # noqa: F401
        from .actions import ROLE_ACTION_TYPES, TEAM_ACTION_TYPES, TeamsActionScopeType
        from .api.data_types import (
            RoleAssignmentCountMemberDataType,
            RoleMemberDataType,
            ScopesInvitationDataType,
            TeamsInvitationDataType,
            TeamsMemberDataType,
            TeamWorkspaceRoleMemberDataType,
        )
        from .identities import IdentityTeamsExtensionType
        from .invitation_link_types import (
            RoleInvitationLinkScopeType,
            TeamInvitationLinkScopeType,
        )
        from .mcp import MCP_TOOL_TYPES
        from .object_scopes import TeamObjectScopeType, TeamSubjectObjectScopeType
        from .operations import ROLE_OPERATION_TYPES, TEAM_OPERATION_TYPES
        from .permission_manager import RolePermissionManagerType
        from .plugins import RbacPlugin
        from .receivers import connect_cleanup_receivers
        from .serialization import RoleAssignmentSerializationProcessorType
        from .subjects import TeamSubjectType
        from .trash_types import TeamTrashableItemType

        plugin_registry.register(RbacPlugin())

        for operation_type in (*ROLE_OPERATION_TYPES, *TEAM_OPERATION_TYPES):
            operation_type_registry.register(operation_type())

        object_scope_type_registry.register(TeamObjectScopeType())
        object_scope_type_registry.register(TeamSubjectObjectScopeType())

        subject_type_registry.register(TeamSubjectType())
        permission_manager_type_registry.register(RolePermissionManagerType())
        trash_item_type_registry.register(TeamTrashableItemType())

        action_scope_registry.register(TeamsActionScopeType())
        for action_type in (*TEAM_ACTION_TYPES, *ROLE_ACTION_TYPES):
            action_type_registry.register(action_type())

        for scope_type_name in ("application", "database_table", "database_view"):
            invitation_link_scope_type_registry.register(
                RoleInvitationLinkScopeType(scope_type_name)
            )
        invitation_link_scope_type_registry.register(TeamInvitationLinkScopeType())

        member_data_registry.register(TeamsMemberDataType())
        member_data_registry.register(RoleMemberDataType())
        member_data_registry.register(RoleAssignmentCountMemberDataType())
        member_data_registry.register(TeamWorkspaceRoleMemberDataType())
        invitation_data_registry.register(ScopesInvitationDataType())
        invitation_data_registry.register(TeamsInvitationDataType())

        serialization_processor_registry.register(
            RoleAssignmentSerializationProcessorType()
        )
        identity_extension_type_registry.register(IdentityTeamsExtensionType())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())

        connect_cleanup_receivers()
        post_migrate.connect(
            sync_roles_after_migrate, dispatch_uid="rbac_sync_roles_after_migrate"
        )
