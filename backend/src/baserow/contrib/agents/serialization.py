from typing import Any, Optional

from baserow.contrib.agent.models import AgentApplication
from baserow.core.models import Workspace, WorkspaceUser
from baserow.core.registries import ImportExportConfig, SerializationProcessorType

from .constants import CAPABILITIES, ROLE_CUSTOM, ROLES
from .models import AgentParticipationRule

EXPORT_KEY = "agent_participation_rules"


class AgentParticipationSerializationProcessorType(SerializationProcessorType):
    """Keeps who may take part in an agent when the agent is copied in its workspace."""

    type = "agent_participation_rules"

    @classmethod
    def export_serialized(
        cls,
        workspace: Optional[Workspace],
        scope: Any,
        import_export_config: ImportExportConfig,
    ) -> Optional[dict[str, Any]]:
        """
        :param workspace: The workspace of the agent.
        :param scope: What is exported; only agents have rules.
        :param import_export_config: How the agent is exported.
        :return: The rules, or None when the export isn't of an agent or leaves
            permissions out.
        """

        if (
            not isinstance(scope, AgentApplication)
            or not import_export_config.include_permission_data
        ):
            return None
        rules = AgentParticipationRule.objects.filter(agent=scope).prefetch_related(
            "users"
        )
        return {
            EXPORT_KEY: [
                {
                    "capability": rule.capability,
                    "role": rule.role,
                    "users": sorted(user.id for user in rule.users.all()),
                }
                for rule in rules
            ]
        }

    @classmethod
    def import_serialized(
        cls,
        workspace: Optional[Workspace],
        scope: Any,
        serialized_scope: dict,
        import_export_config: ImportExportConfig,
    ) -> None:
        """
        Recreate the rules of a copy made in the same workspace. People that left
        are dropped; a file from elsewhere never names people of this workspace.

        :param workspace: The workspace the agent is imported into.
        :param scope: The new agent.
        :param serialized_scope: What the export of the agent holds.
        :param import_export_config: How the agent is imported.
        """

        if (
            not isinstance(scope, AgentApplication)
            or not import_export_config.include_permission_data
            or not import_export_config.is_duplicate
            or workspace is None
            or scope.workspace_id != workspace.id
        ):
            return
        serialized_rules = serialized_scope.get(EXPORT_KEY)
        if not isinstance(serialized_rules, list):
            return
        for serialized in serialized_rules:
            if (
                not isinstance(serialized, dict)
                or serialized.get("capability") not in CAPABILITIES
                or serialized.get("role") not in ROLES
            ):
                continue
            user_ids = [
                user_id
                for user_id in serialized.get("users") or []
                if isinstance(user_id, int)
            ]
            members = set(
                WorkspaceUser.objects.filter(
                    workspace=workspace, user_id__in=user_ids
                ).values_list("user_id", flat=True)
            )
            if serialized["role"] == ROLE_CUSTOM and not members:
                # A custom rule nobody remains in would shut everybody out.
                continue
            rule, _ = AgentParticipationRule.objects.update_or_create(
                agent=scope,
                capability=serialized["capability"],
                defaults={"role": serialized["role"]},
            )
            rule.users.set(members)
