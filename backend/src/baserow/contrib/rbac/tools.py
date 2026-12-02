"""
Team and role tools shared by the clients that act for a user, see
``baserow.core.tools``. Each tool goes through the same handlers, actions and
permission checks as the REST API, so a member only does what their role allows.
"""

from typing import Annotated, Any, Literal, Optional

from django.db import transaction

from pydantic import Field

from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import (
    LastAdminOfWorkspace,
    ObjectScopeTypeDoesNotExist,
    SubjectTypeNotExist,
    WorkspaceUserAlreadyExists,
)
from baserow.core.registries import object_scope_type_registry, subject_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.management import (
    Page,
    PageSize,
    paginate,
    plain,
    translate_errors,
)
from baserow.core.trash.exceptions import CannotDeleteAlreadyDeletedItem

from .actions import (
    BatchAssignRoleActionType,
    CreateScopedInvitationActionType,
    CreateTeamActionType,
    CreateTeamInvitationActionType,
    CreateTeamInvitationLinkActionType,
    CreateTeamSubjectActionType,
    DeleteTeamActionType,
    DeleteTeamInvitationLinkActionType,
    DeleteTeamSubjectActionType,
    UpdateTeamActionType,
)
from .constants import TEAM_SUBJECT_TYPE, USER_SUBJECT_TYPE
from .exceptions import (
    CannotAssignRoleToSelf,
    DuplicateRoleAssignments,
    RoleNotExist,
    ScopedInvitationDoesNotExist,
    ScopeNotExist,
    SubjectBadRequest,
    SubjectNotExist,
    SubjectNotInWorkspace,
    SubjectUnsupported,
    TeamDoesNotExist,
    TeamNameNotUnique,
    TeamSubjectDoesNotExist,
)
from .handler import NewRoleAssignment, RoleAssignmentHandler
from .models import TeamSubject
from .resolution import get_scope_key
from .roles import role_cache
from .teams import SubjectReference, TeamHandler, TeamService

TeamId = Annotated[int, Field(ge=1, description="The id of the team.")]
RoleUid = Annotated[
    str,
    Field(
        description=(
            "The uid of the role: ADMIN, BUILDER, EDITOR, COMMENTER, VIEWER, "
            "NO_ACCESS or NO_ROLE_LOW_PRIORITY (workspace level only). See list_roles."
        )
    ),
]
ScopeType = Annotated[
    Literal["workspace", "application", "database_table", "database_view"],
    Field(description="The kind of object the role is given on."),
]
ScopeId = Annotated[int, Field(ge=1, description="The id of that object.")]

ERRORS = {
    TeamDoesNotExist: "The team doesn't exist.",
    TeamNameNotUnique: "A team with this name already exists in the workspace.",
    TeamSubjectDoesNotExist: "That person isn't a member of the team.",
    SubjectNotExist: "The person or team doesn't exist in this workspace.",
    SubjectUnsupported: "That kind of subject can't be used here.",
    SubjectBadRequest: "Give the id or the email address of the person.",
    SubjectNotInWorkspace: "The person isn't a member of this workspace.",
    RoleNotExist: "The role doesn't exist.",
    ScopeNotExist: "The object doesn't exist or can't be given roles.",
    ObjectScopeTypeDoesNotExist: "The kind of object doesn't exist.",
    SubjectTypeNotExist: "The kind of subject doesn't exist.",
    CannotAssignRoleToSelf: "You can't change your own role. Ask another admin.",
    DuplicateRoleAssignments: "A subject gets two roles on the same object.",
    LastAdminOfWorkspace: "The workspace needs at least one admin.",
    ScopedInvitationDoesNotExist: "The invitation doesn't exist.",
    WorkspaceUserAlreadyExists: "That person is already a member of the workspace.",
    CannotDeleteAlreadyDeletedItem: "The team is already deleted.",
}

SUBJECT_TYPE_NAMES = {"user": USER_SUBJECT_TYPE, "team": TEAM_SUBJECT_TYPE}
SUBJECT_TYPE_SHORT = {value: key for key, value in SUBJECT_TYPE_NAMES.items()}


def _team(ctx: ToolContext, team_id: int):
    """
    :raises TeamDoesNotExist: When it doesn't exist or is in another workspace.
    """

    team = TeamHandler().get_team(team_id)
    if team.workspace_id != ctx.workspace.id:
        raise TeamDoesNotExist()
    return team


def _serialize_team(team) -> dict[str, Any]:
    handler = TeamHandler()
    team = handler.get_teams_queryset(team.workspace).get(id=team.id)
    return {
        "id": team.id,
        "name": team.name,
        "default_role": team.default_role_uid,
        "member_count": team.annotated_subject_count,
        "created_on": team.created_on,
    }


def _serialize_member(team_subject: TeamSubject, users: dict) -> dict[str, Any]:
    user = users.get(team_subject.subject_id)
    return {
        "id": team_subject.id,
        "user_id": team_subject.subject_id,
        "name": user.first_name if user else None,
        "email": user.email if user else None,
    }


@tool_execution
def list_teams(
    ctx: ToolContext,
    search: Annotated[Optional[str], Field(max_length=200)] = None,
    page: Page = 1,
    size: PageSize = 50,
) -> dict[str, Any]:
    """List the teams of the workspace with their default role and member count."""

    with translate_errors(ERRORS):
        queryset = TeamService().list_teams(ctx.user, ctx.workspace, search)
        return paginate(
            queryset,
            page,
            size,
            lambda teams: [
                {
                    "id": t.id,
                    "name": t.name,
                    "default_role": t.default_role_uid,
                    "member_count": t.annotated_subject_count,
                    "created_on": t.created_on,
                }
                for t in teams
            ],
        )


@tool_execution
def get_team(ctx: ToolContext, team_id: TeamId) -> dict[str, Any]:
    """Get one team of the workspace."""

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        TeamService().get_team(ctx.user, team.id)
        return plain(_serialize_team(team))


@tool_execution
def create_team(
    ctx: ToolContext,
    name: Annotated[str, Field(min_length=1, max_length=160)],
    default_role: Annotated[
        Optional[RoleUid],
        Field(
            description=(
                "The role the team has on the whole workspace. Omit for NO_ACCESS. "
                "Members without a role of their own get this role."
            )
        ),
    ] = "NO_ACCESS",
) -> dict[str, Any]:
    """Create a team in the workspace. Needs admin rights."""

    with translate_errors(ERRORS):
        with transaction.atomic():
            team = action_type_registry.get_by_type(CreateTeamActionType).do(
                ctx.user, ctx.workspace, name, default_role_uid=default_role
            )
        return plain(_serialize_team(team))


@tool_execution
def update_team(
    ctx: ToolContext,
    team_id: TeamId,
    name: Annotated[str, Field(min_length=1, max_length=160)],
    default_role: Annotated[
        Optional[RoleUid],
        Field(description="The role the team has on the whole workspace."),
    ] = "NO_ACCESS",
) -> dict[str, Any]:
    """
    Rename a team and set its default role. The members stay as they are. Needs
    admin rights.
    """

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            team = action_type_registry.get_by_type(UpdateTeamActionType).do(
                ctx.user, team.id, name, default_role_uid=default_role
            )
        return plain(_serialize_team(team))


@tool_execution
def delete_team(ctx: ToolContext, team_id: TeamId) -> dict[str, Any]:
    """
    Move a team to the trash. Its members lose the access the team gave them. It
    can be restored from the trash in the Baserow web app. Needs admin rights.
    """

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            action_type_registry.get_by_type(DeleteTeamActionType).do(ctx.user, team.id)
        return {"deleted": True, "team_id": team.id}


@tool_execution
def list_team_members(
    ctx: ToolContext, team_id: TeamId, page: Page = 1, size: PageSize = 50
) -> dict[str, Any]:
    """List the members of a team."""

    from baserow.core.models import User

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        queryset = TeamService().list_subjects(ctx.user, team.id).order_by("id")

        def serialize(items):
            users = {
                u.id: u
                for u in User.objects_and_identities.filter(
                    id__in=[i.subject_id for i in items]
                )
            }
            return [_serialize_member(i, users) for i in items]

        return paginate(queryset, page, size, serialize)


@tool_execution
def add_team_member(
    ctx: ToolContext,
    team_id: TeamId,
    user_id: Annotated[
        Optional[int], Field(ge=1, description="The id of the workspace member.")
    ] = None,
    email: Annotated[
        Optional[str], Field(description="The email address of the workspace member.")
    ] = None,
) -> dict[str, Any]:
    """
    Add a member of the workspace to a team, by user id or email address. Needs
    admin rights.
    """

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            team_subject = action_type_registry.get_by_type(
                CreateTeamSubjectActionType
            ).do(
                ctx.user,
                team.id,
                SubjectReference(
                    subject_type=USER_SUBJECT_TYPE,
                    subject_id=user_id,
                    subject_user_email=email,
                ),
            )
        return {"id": team_subject.id, "user_id": team_subject.subject_id}


@tool_execution
def remove_team_member(
    ctx: ToolContext,
    team_id: TeamId,
    team_member_id: Annotated[
        int, Field(ge=1, description="The `id` from list_team_members.")
    ],
) -> dict[str, Any]:
    """Remove a person from a team. Needs admin rights."""

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            action_type_registry.get_by_type(DeleteTeamSubjectActionType).do(
                ctx.user, team.id, team_member_id
            )
        return {"removed": True, "team_id": team.id, "team_member_id": team_member_id}


@tool_execution
def invite_to_team(
    ctx: ToolContext,
    team_id: TeamId,
    email: Annotated[str, Field(description="The email address to invite.")],
) -> dict[str, Any]:
    """
    Invite a person by email to the workspace and to a team. They join the team
    when they accept. Needs permission to invite people to the workspace.
    """

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            team_invitation = action_type_registry.get_by_type(
                CreateTeamInvitationActionType
            ).do(ctx.user, team.id, email)
        return {
            "id": team_invitation.id,
            "invitation_id": team_invitation.invitation_id,
            "email": team_invitation.invitation.email,
        }


@tool_execution
def create_team_invitation_link(
    ctx: ToolContext,
    team_id: TeamId,
    name: Annotated[Optional[str], Field(max_length=255)] = "",
) -> dict[str, Any]:
    """
    Create a link that adds the people who open it to a team. Share the `slug`
    with them as part of the invitation link of the Baserow web app.
    """

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            link = action_type_registry.get_by_type(
                CreateTeamInvitationLinkActionType
            ).do(ctx.user, team.id, name or "")
        return {"id": link.id, "name": link.name, "slug": link.slug}


@tool_execution
def delete_team_invitation_link(
    ctx: ToolContext,
    team_id: TeamId,
    invitation_link_id: Annotated[int, Field(ge=1)],
) -> dict[str, Any]:
    """Delete a team invitation link. The people who joined through it stay."""

    with translate_errors(ERRORS):
        team = _team(ctx, team_id)
        with transaction.atomic():
            action_type_registry.get_by_type(DeleteTeamInvitationLinkActionType).do(
                ctx.user, team.id, invitation_link_id
            )
        return {"deleted": True, "invitation_link_id": invitation_link_id}


@tool_execution
def list_roles(ctx: ToolContext) -> list[dict[str, Any]]:
    """List the roles that can be given to members, identities and teams."""

    return [
        {
            "uid": role.uid,
            "name": role.uid.replace("_", " ").title(),
            "workspace_only": role.uid == "NO_ROLE_LOW_PRIORITY",
        }
        for role in sorted(role_cache.all(), key=lambda r: (len(r.operations), r.id))
        if not role.hidden
    ]


def _get_scope(ctx: ToolContext, scope_type: str, scope_id: int):
    object_scope_type_registry.get(scope_type)
    return RoleAssignmentHandler().get_scope(ctx.workspace, scope_type, scope_id)


def _serialize_assignment(item, assignment) -> dict[str, Any]:
    handler = RoleAssignmentHandler()
    return {
        "subject_type": SUBJECT_TYPE_SHORT.get(
            handler.get_subject_type_name(item.subject)
        ),
        "subject_id": item.subject.id,
        "scope_type": get_scope_key(item.scope)[0],
        "scope_id": item.scope.id,
        "role": item.role.uid if item.role else None,
    }


@tool_execution
def assign_role(
    ctx: ToolContext,
    subject_type: Annotated[
        Literal["user", "team"], Field(description="A member or identity, or a team.")
    ],
    subject_id: Annotated[int, Field(ge=1, description="The user id or the team id.")],
    scope_type: ScopeType,
    scope_id: ScopeId,
    role: Annotated[
        Optional[RoleUid],
        Field(description="The role to give. Omit to remove the role on the object."),
    ] = None,
) -> dict[str, Any]:
    """
    Give a member, identity or team a role on the workspace, an application, a
    table or a restricted view. The role of a member on the workspace is their
    workspace role. Needs admin rights on the object. You can't change your own role.
    """

    with translate_errors(ERRORS):
        subject = (
            subject_type_registry.get(SUBJECT_TYPE_NAMES[subject_type])
            .get_queryset()
            .filter(id=subject_id)
            .first()
        )
        if subject is None:
            raise SubjectNotExist()
        scope = _get_scope(ctx, scope_type, scope_id)
        role_object = None
        if role is not None:
            role_object = role_cache.by_uid("BUILDER" if role == "MEMBER" else role)
            if role_object is None or role_object.hidden:
                raise RoleNotExist()
        item = NewRoleAssignment(subject=subject, role=role_object, scope=scope)
        with transaction.atomic():
            action_type_registry.get_by_type(BatchAssignRoleActionType).do(
                ctx.user, ctx.workspace, [item]
            )
        return plain(_serialize_assignment(item, None))


@tool_execution
def list_role_assignments(
    ctx: ToolContext, scope_type: ScopeType, scope_id: ScopeId
) -> list[dict[str, Any]]:
    """
    List the roles given on the workspace, an application, a table or a restricted
    view, with who has them.
    """

    handler = RoleAssignmentHandler()
    with translate_errors(ERRORS):
        scope = _get_scope(ctx, scope_type, scope_id)
        handler.check_scope_permission(ctx.user, ctx.workspace, scope, "READ")
        return plain(
            [
                {
                    "subject_type": SUBJECT_TYPE_SHORT.get(
                        handler._subject_type_name_of_content_type(a.subject_type)
                    ),
                    "subject_id": a.subject_id,
                    "role": role_cache.by_id(a.role_id).uid,
                }
                for a in handler.get_role_assignments(ctx.workspace, scope)
            ]
        )


@tool_execution
def list_effective_access(
    ctx: ToolContext, scope_type: ScopeType, scope_id: ScopeId
) -> list[dict[str, Any]]:
    """
    List everyone who has access to the workspace, an application, a table or a
    restricted view, with the role they get there, also through their teams.
    """

    handler = RoleAssignmentHandler()
    with translate_errors(ERRORS):
        scope = _get_scope(ctx, scope_type, scope_id)
        handler.check_scope_permission(ctx.user, ctx.workspace, scope, "READ")
        accesses = handler.get_effective_access(ctx.workspace, scope)
        visible = handler.get_visible_effective_access_team_ids(
            ctx.user, ctx.workspace, accesses
        )
        return plain(
            [
                {
                    "user_id": access.subject.id,
                    "name": access.subject.first_name,
                    "role": access.role.uid,
                    "through_teams": bool(access.teams),
                    "teams": [
                        {"id": t.id, "name": t.name}
                        for t in access.teams
                        if t.id in visible
                    ],
                }
                for access in accesses
            ]
        )


@tool_execution
def invite_with_role_on_object(
    ctx: ToolContext,
    email: Annotated[str, Field(description="The email address to invite.")],
    role: RoleUid,
    scope_type: Literal["application", "database_table", "database_view"],
    scope_id: ScopeId,
) -> dict[str, Any]:
    """
    Invite a person by email with a role on one application, table or restricted
    view only. They get no other access to the workspace. Needs admin rights on the
    object and permission to invite people.
    """

    with translate_errors(ERRORS):
        scope = _get_scope(ctx, scope_type, scope_id)
        role_object = role_cache.by_uid("BUILDER" if role == "MEMBER" else role)
        if role_object is None or role_object.hidden:
            raise RoleNotExist()
        with transaction.atomic():
            scoped = action_type_registry.get_by_type(
                CreateScopedInvitationActionType
            ).do(ctx.user, ctx.workspace, email, role_object, scope)
        return {
            "id": scoped.id,
            "invitation_id": scoped.invitation_id,
            "email": scoped.invitation.email,
            "role": role_object.uid,
        }
