from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from baserow.core.mixins import (
    CreatedAndUpdatedOnMixin,
    HierarchicalModelMixin,
    TrashableModelMixin,
    make_trashable_mixin,
)
from baserow.core.models import Operation, Workspace, WorkspaceInvitation


class Role(CreatedAndUpdatedOnMixin, models.Model):
    """
    A named set of operations. The roles shipped with Baserow are kept up to date by
    `sync_default_roles`, a workspace can't change them.
    """

    uid = models.CharField(
        max_length=255,
        unique=True,
        db_index=True,
        help_text="The stable identifier of the role, stored where the role is used.",
    )
    name = models.CharField(
        max_length=255,
        help_text="The translation key of the name of the role.",
    )
    operations = models.ManyToManyField(
        Operation,
        related_name="roles",
        help_text="The operations the role allows.",
    )
    default = models.BooleanField(
        default=False, help_text="Whether the role ships with Baserow."
    )
    hidden = models.BooleanField(
        db_default=False,
        default=False,
        help_text="Hidden roles can't be listed or assigned through the API.",
    )
    workspace = models.ForeignKey(
        Workspace,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="roles",
        help_text="The only workspace the role can be used in, empty for every one.",
    )

    class Meta:
        ordering = ("id",)

    def natural_key(self):
        return (self.uid,)

    def __str__(self):
        return self.uid


class RoleAssignment(CreatedAndUpdatedOnMixin, models.Model):
    """
    Gives a subject (a person, an identity or a team) a role on a scope: the workspace
    or one of its applications, tables or views. The workspace role of a person or an
    identity isn't stored here but on their workspace membership.
    """

    subject_type = models.ForeignKey(
        ContentType, on_delete=models.CASCADE, related_name="role_subject_assignments"
    )
    subject_id = models.PositiveIntegerField()
    subject = GenericForeignKey("subject_type", "subject_id")
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="role_assignments"
    )
    scope_type = models.ForeignKey(
        ContentType, on_delete=models.CASCADE, related_name="role_scope_assignments"
    )
    scope_id = models.PositiveIntegerField()
    scope = GenericForeignKey("scope_type", "scope_id")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope_id", "scope_type", "subject_id", "subject_type"],
                name="subject_and_scope_uniqueness",
            )
        ]
        indexes = [
            models.Index(
                fields=["workspace", "subject_type", "subject_id"],
                name="rbac_ra_subject_idx",
            ),
            models.Index(fields=["scope_type", "scope_id"], name="rbac_ra_scope_idx"),
        ]


class Team(
    HierarchicalModelMixin,
    TrashableModelMixin,
    CreatedAndUpdatedOnMixin,
    models.Model,
):
    """A group of people that is given roles together."""

    name = models.CharField(max_length=160)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.CASCADE, related_name="teams"
    )

    class Meta:
        unique_together = [["name", "workspace"]]
        ordering = ("name", "id")

    def get_parent(self):
        return self.workspace

    @property
    def default_role_uid(self) -> str | None:
        """The uid of the workspace role of the team, None if it has none."""

        annotated = getattr(self, "_annotated_default_role_uid", False)
        if annotated is not False:
            return annotated

        assignment = (
            RoleAssignment.objects.filter(
                workspace_id=self.workspace_id,
                subject_type=ContentType.objects.get_for_model(Team),
                subject_id=self.id,
                scope_type=ContentType.objects.get_for_model(Workspace),
                scope_id=self.workspace_id,
            )
            .select_related("role")
            .first()
        )
        return assignment.role.uid if assignment else None


TeamSubjectTrashableMixin = make_trashable_mixin("team")


class TeamSubject(
    HierarchicalModelMixin,
    TeamSubjectTrashableMixin,
    CreatedAndUpdatedOnMixin,
    models.Model,
):
    """A person that belongs to a team."""

    subject_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    subject_id = models.PositiveIntegerField(db_index=True)
    subject = GenericForeignKey("subject_type", "subject_id")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="subjects")

    class Meta:
        ordering = ("id",)
        indexes = [
            models.Index(fields=["-created_on"], name="rbac_ts_created_idx"),
            models.Index(
                fields=["team", "-created_on"], name="rbac_ts_team_created_idx"
            ),
        ]

    def get_parent(self):
        return self.team


class WorkspaceScopedInvitation(CreatedAndUpdatedOnMixin, models.Model):
    """
    The role an invitation gives on one scope once it's accepted. One invitation can
    carry several of them.
    """

    invitation = models.ForeignKey(
        WorkspaceInvitation, on_delete=models.CASCADE, related_name="scoped_invitations"
    )
    scope_type = models.ForeignKey(
        ContentType, on_delete=models.CASCADE, related_name="+"
    )
    scope_id = models.PositiveIntegerField()
    scope = GenericForeignKey("scope_type", "scope_id")
    role = models.ForeignKey(Role, on_delete=models.CASCADE)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=["invitation", "scope_id", "scope_type"],
                name="scoped_invitation_scope_uniqueness",
            )
        ]


class WorkspaceTeamInvitation(CreatedAndUpdatedOnMixin, models.Model):
    """The team an invitation adds the invited person to once it's accepted."""

    invitation = models.ForeignKey(
        WorkspaceInvitation, on_delete=models.CASCADE, related_name="team_invitations"
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invitations")

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=["invitation", "team"], name="team_invitation_team_uniqueness"
            )
        ]
