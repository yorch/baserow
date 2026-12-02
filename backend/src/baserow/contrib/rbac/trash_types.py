from typing import Any, Optional

from django.contrib.contenttypes.models import ContentType

from baserow.core.models import WorkspaceInvitationLink
from baserow.core.trash.registries import TrashableItemType

from .models import RoleAssignment, Team
from .operations import RestoreTeamOperationType
from .signals import team_restored


class TeamTrashableItemType(TrashableItemType):
    type = "team"
    model_class = Team

    def get_parent(self, trashed_item: Team) -> Optional[Any]:
        return trashed_item.workspace

    def get_name(self, trashed_item: Team) -> str:
        return trashed_item.name

    def get_names(self, trashed_item: Team) -> list:
        return [trashed_item.name]

    def get_type_display_name(self) -> str:
        return "team"

    def restore(self, trashed_item: Team, trash_entry):
        super().restore(trashed_item, trash_entry)
        team_restored.send(self, team=trashed_item, user=trash_entry.user_who_trashed)

    def permanently_delete_item(self, trashed_item: Team, *args, **kwargs):
        team_type = ContentType.objects.get_for_model(Team)
        WorkspaceInvitationLink.objects.filter(
            scope_type=team_type, scope_id=trashed_item.id
        ).delete()
        RoleAssignment.objects.filter(
            subject_type=team_type, subject_id=trashed_item.id
        ).delete()
        trashed_item.delete()

    def get_restore_operation_type(self) -> str:
        return RestoreTeamOperationType.type
