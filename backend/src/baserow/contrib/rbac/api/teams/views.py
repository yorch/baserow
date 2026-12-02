from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.captcha.errors import ERROR_CAPTCHA_VERIFICATION_FAILED
from baserow.api.decorators import (
    map_exceptions,
    validate_body,
    validate_query_parameters,
)
from baserow.api.errors import (
    ERROR_GROUP_DOES_NOT_EXIST,
    ERROR_USER_INVALID_GROUP_PERMISSIONS,
    ERROR_USER_NOT_IN_GROUP,
)
from baserow.api.schemas import get_error_schema
from baserow.api.trash.errors import ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM
from baserow.api.workspaces.invitation_links.errors import (
    ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST,
    ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED,
)
from baserow.api.workspaces.users.errors import ERROR_GROUP_USER_ALREADY_EXISTS
from baserow.core.action.registries import action_type_registry
from baserow.core.captcha.exceptions import CaptchaVerificationFailed
from baserow.core.captcha.handler import CaptchaHandler
from baserow.core.exceptions import (
    UserInvalidWorkspacePermissionsError,
    UserNotInWorkspace,
    WorkspaceDoesNotExist,
    WorkspaceInvitationLinkDoesNotExist,
    WorkspaceInvitationLinkSignupsDisabled,
    WorkspaceUserAlreadyExists,
)
from baserow.core.handler import CoreHandler
from baserow.core.trash.exceptions import CannotDeleteAlreadyDeletedItem
from baserow.core.utils import get_user_remote_ip_address_from_request

from ...actions import (
    CreateTeamActionType,
    CreateTeamInvitationActionType,
    CreateTeamInvitationLinkActionType,
    CreateTeamSubjectActionType,
    DeleteTeamActionType,
    DeleteTeamInvitationActionType,
    DeleteTeamInvitationLinkActionType,
    DeleteTeamSubjectActionType,
    UpdateTeamActionType,
    UpdateTeamInvitationLinkActionType,
)
from ...exceptions import (
    RoleNotExist,
    SubjectBadRequest,
    SubjectNotExist,
    SubjectNotInWorkspace,
    SubjectUnsupported,
    TeamDoesNotExist,
    TeamInvitationDoesNotExist,
    TeamNameNotUnique,
    TeamSubjectBulkDoesNotExist,
    TeamSubjectDoesNotExist,
)
from ...handler import RoleAssignmentHandler
from ...teams import SubjectReference, TeamHandler, TeamService
from .. import errors
from ..mixins import InvitationThrottleMixin
from ..serializers import (
    CreateTeamInvitationLinkSerializer,
    CreateTeamInvitationSerializer,
    CreateTeamSerializer,
    CreateTeamSubjectSerializer,
    TeamInvitationLinkSerializer,
    TeamInvitationSerializer,
    TeamListSerializer,
    TeamSerializer,
    TeamsQuerySerializer,
    TeamSubjectSerializer,
    UpdateTeamInvitationLinkSerializer,
)

TEAM_EXCEPTIONS = {
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    UserInvalidWorkspacePermissionsError: ERROR_USER_INVALID_GROUP_PERMISSIONS,
    TeamDoesNotExist: errors.ERROR_TEAM_DOES_NOT_EXIST,
    TeamNameNotUnique: errors.ERROR_TEAM_NAME_NOT_UNIQUE,
    TeamSubjectDoesNotExist: errors.ERROR_SUBJECT_DOES_NOT_EXIST,
    TeamSubjectBulkDoesNotExist: errors.ERROR_SUBJECT_DOES_NOT_EXIST,
    TeamInvitationDoesNotExist: errors.ERROR_TEAM_INVITATION_DOES_NOT_EXIST,
    SubjectNotExist: errors.ERROR_SUBJECT_DOES_NOT_EXIST,
    SubjectUnsupported: errors.ERROR_SUBJECT_TYPE_UNSUPPORTED,
    SubjectBadRequest: errors.ERROR_SUBJECT_BAD_REQUEST,
    SubjectNotInWorkspace: errors.ERROR_SUBJECT_NOT_IN_GROUP,
    RoleNotExist: errors.ERROR_ROLE_DOES_NOT_EXIST,
    CannotDeleteAlreadyDeletedItem: ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM,
    WorkspaceInvitationLinkDoesNotExist: ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST,
    WorkspaceInvitationLinkSignupsDisabled: ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED,
    WorkspaceUserAlreadyExists: ERROR_GROUP_USER_ALREADY_EXISTS,
    CaptchaVerificationFailed: ERROR_CAPTCHA_VERIFICATION_FAILED,
}

TEAM_ID_PARAMETER = OpenApiParameter(
    name="team_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the team.",
)


def _references(data: dict):
    if data.get("subjects") is None:
        return None
    return [
        SubjectReference(
            subject_type=item.get("subject_type", "auth.User"),
            subject_id=item.get("subject_id"),
            subject_user_email=item.get("subject_user_email"),
        )
        for item in data["subjects"]
    ]


def _team_kwargs(data: dict) -> dict:
    kwargs = {"subjects": _references(data)}
    if "default_role" in data:
        kwargs["default_role_uid"] = data["default_role"]
    return kwargs


def _serialize_team(team):
    """Reloads the team with its annotations for the response."""

    team = TeamHandler().get_teams_queryset(team.workspace).get(id=team.id)
    return TeamSerializer(team).data


class WorkspaceTeamsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="workspace_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the workspace.",
            ),
            OpenApiParameter(
                name="search",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Only teams whose name contains the value.",
            ),
            OpenApiParameter(
                name="sorts",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Sorts by `name` or `subjects`; prefix with `-` to "
                "descend.",
            ),
        ],
        tags=["Teams"],
        operation_id="workspace_list_teams",
        description="Lists the teams of the workspace.",
        responses={
            200: TeamListSerializer(many=True),
            404: get_error_schema(["ERROR_GROUP_DOES_NOT_EXIST"]),
        },
    )
    @validate_query_parameters(TeamsQuerySerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        sorts = [s for s in query_params.get("sorts", "").split(",") if s]
        teams = list(
            TeamService().list_teams(
                request.user, workspace, query_params.get("search"), sorts
            )
        )
        counts = RoleAssignmentHandler().count_subject_role_assignments(
            request.user, workspace, teams
        )
        return Response(
            TeamListSerializer(
                teams, many=True, context={"role_assignment_counts": counts}
            ).data
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="workspace_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the workspace.",
            )
        ],
        tags=["Teams"],
        operation_id="workspace_create_team",
        description="Creates a team in the workspace.",
        request=CreateTeamSerializer,
        responses={
            200: TeamSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_SUBJECT_BAD_REQUEST",
                    "ERROR_TEAM_NAME_NOT_UNIQUE",
                    "ERROR_SUBJECT_NOT_IN_GROUP",
                    "ERROR_SUBJECT_TYPE_UNSUPPORTED",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_GROUP_DOES_NOT_EXIST",
                    "ERROR_SUBJECT_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @validate_body(CreateTeamSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def post(self, request, workspace_id: int, data):
        workspace = CoreHandler().get_workspace(workspace_id)
        team = action_type_registry.get(CreateTeamActionType.type).do(
            request.user, workspace, data["name"], **_team_kwargs(data)
        )
        return Response(_serialize_team(team))


class TeamView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="get_team",
        description="Returns a team.",
        responses={
            200: TeamSerializer,
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, team_id: int):
        team = TeamService().get_team(request.user, team_id)
        return Response(_serialize_team(team))

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="update_team",
        description=(
            "Updates a team. Without `subjects` the members stay as they are. "
            "Without `default_role` the team gets no access by default."
        ),
        request=CreateTeamSerializer,
        responses={
            200: TeamSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_TEAM_NAME_NOT_UNIQUE",
                    "ERROR_SUBJECT_NOT_IN_GROUP",
                ]
            ),
            404: get_error_schema(
                ["ERROR_TEAM_DOES_NOT_EXIST", "ERROR_ROLE_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_body(CreateTeamSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def put(self, request, team_id: int, data):
        team = action_type_registry.get(UpdateTeamActionType.type).do(
            request.user, team_id, data["name"], **_team_kwargs(data)
        )
        return Response(_serialize_team(team))

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="delete_team",
        description="Deletes a team. It goes to the trash and can be restored.",
        responses={
            204: None,
            400: get_error_schema(["ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM"]),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, team_id: int):
        action_type_registry.get(DeleteTeamActionType.type).do(request.user, team_id)
        return Response(status=204)


class TeamSubjectsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="list_team_subjects",
        description="Lists the members of a team.",
        responses={
            200: TeamSubjectSerializer(many=True),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, team_id: int):
        subjects = TeamService().list_subjects(request.user, team_id)
        return Response(TeamSubjectSerializer(subjects, many=True).data)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="create_subject",
        description="Adds a person to a team, by id or by email address.",
        request=CreateTeamSubjectSerializer,
        responses={
            200: TeamSubjectSerializer,
            400: get_error_schema(
                [
                    "ERROR_SUBJECT_NOT_IN_GROUP",
                    "ERROR_SUBJECT_TYPE_UNSUPPORTED",
                    "ERROR_SUBJECT_BAD_REQUEST",
                ]
            ),
            404: get_error_schema(
                ["ERROR_TEAM_DOES_NOT_EXIST", "ERROR_SUBJECT_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_body(CreateTeamSubjectSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def post(self, request, team_id: int, data):
        team_subject = action_type_registry.get(CreateTeamSubjectActionType.type).do(
            request.user,
            team_id,
            SubjectReference(
                subject_type=data.get("subject_type", "auth.User"),
                subject_id=data.get("subject_id"),
                subject_user_email=data.get("subject_user_email"),
            ),
        )
        return Response(TeamSubjectSerializer(team_subject).data)


class TeamSubjectView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            TEAM_ID_PARAMETER,
            OpenApiParameter(
                name="subject_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the team membership.",
            ),
        ],
        tags=["Teams"],
        operation_id="get_subject",
        description="Returns a team membership.",
        responses={
            200: TeamSubjectSerializer,
            404: get_error_schema(
                ["ERROR_TEAM_DOES_NOT_EXIST", "ERROR_SUBJECT_DOES_NOT_EXIST"]
            ),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, team_id: int, subject_id: int):
        team_subject = TeamService().get_subject(request.user, team_id, subject_id)
        return Response(TeamSubjectSerializer(team_subject).data)

    @extend_schema(
        parameters=[
            TEAM_ID_PARAMETER,
            OpenApiParameter(
                name="subject_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the team membership.",
            ),
        ],
        tags=["Teams"],
        operation_id="delete_subject",
        description="Removes a person from a team.",
        responses={
            204: None,
            404: get_error_schema(
                ["ERROR_TEAM_DOES_NOT_EXIST", "ERROR_SUBJECT_DOES_NOT_EXIST"]
            ),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, team_id: int, subject_id: int):
        action_type_registry.get(DeleteTeamSubjectActionType.type).do(
            request.user, team_id, subject_id
        )
        return Response(status=204)


class TeamInvitationsView(InvitationThrottleMixin, APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="list_team_invitations",
        description="Lists the pending invitations that add people to the team.",
        responses={
            200: TeamInvitationSerializer(many=True),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, team_id: int):
        invitations = TeamService().list_team_invitations(request.user, team_id)
        return Response(TeamInvitationSerializer(invitations, many=True).data)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="create_team_invitation",
        description="Invites someone by email to the workspace and to the team.",
        request=CreateTeamInvitationSerializer,
        responses={
            200: TeamInvitationSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_GROUP_USER_ALREADY_EXISTS",
                    "ERROR_CAPTCHA_VERIFICATION_FAILED",
                ]
            ),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
            429: None,
        },
    )
    @validate_body(CreateTeamInvitationSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    def post(self, request, team_id: int, data):
        CaptchaHandler.validate_if_required(
            "workspace_invitation",
            data.get("captcha_token"),
            get_user_remote_ip_address_from_request(request),
        )
        with transaction.atomic():
            team_invitation = action_type_registry.get(
                CreateTeamInvitationActionType.type
            ).do(request.user, team_id, data["email"])
        return Response(TeamInvitationSerializer(team_invitation).data)


class TeamInvitationView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            TEAM_ID_PARAMETER,
            OpenApiParameter(
                name="team_invitation_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the team invitation.",
            ),
        ],
        tags=["Teams"],
        operation_id="delete_team_invitation",
        description="Removes the team from an invitation. The invitation stays.",
        responses={
            204: None,
            404: get_error_schema(
                ["ERROR_TEAM_DOES_NOT_EXIST", "ERROR_TEAM_INVITATION_DOES_NOT_EXIST"]
            ),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, team_id: int, team_invitation_id: int):
        action_type_registry.get(DeleteTeamInvitationActionType.type).do(
            request.user, team_id, team_invitation_id
        )
        return Response(status=204)


class TeamInvitationLinksView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="list_team_invitation_links",
        description="Lists the invitation links that add people to the team.",
        responses={
            200: TeamInvitationLinkSerializer(many=True),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    def get(self, request, team_id: int):
        links = TeamService().list_team_invitation_links(request.user, team_id)
        return Response(TeamInvitationLinkSerializer(links, many=True).data)

    @extend_schema(
        parameters=[TEAM_ID_PARAMETER],
        tags=["Teams"],
        operation_id="create_team_invitation_link",
        description="Creates an invitation link that adds people to the team.",
        request=CreateTeamInvitationLinkSerializer,
        responses={
            200: TeamInvitationLinkSerializer,
            400: get_error_schema(["ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED"]),
            404: get_error_schema(["ERROR_TEAM_DOES_NOT_EXIST"]),
        },
    )
    @validate_body(CreateTeamInvitationLinkSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def post(self, request, team_id: int, data):
        link = action_type_registry.get(CreateTeamInvitationLinkActionType.type).do(
            request.user, team_id, data.get("name", "")
        )
        return Response(TeamInvitationLinkSerializer(link).data)


class TeamInvitationLinkView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            TEAM_ID_PARAMETER,
            OpenApiParameter(
                name="invitation_link_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the invitation link.",
            ),
        ],
        tags=["Teams"],
        operation_id="update_team_invitation_link",
        description="Updates the name or the password of a team invitation link.",
        request=UpdateTeamInvitationLinkSerializer,
        responses={
            200: TeamInvitationLinkSerializer,
            404: get_error_schema(
                [
                    "ERROR_TEAM_DOES_NOT_EXIST",
                    "ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @validate_body(UpdateTeamInvitationLinkSerializer, return_validated=True)
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def patch(self, request, team_id: int, invitation_link_id: int, data):
        link = action_type_registry.get(UpdateTeamInvitationLinkActionType.type).do(
            request.user,
            team_id,
            invitation_link_id,
            name=data.get("name"),
            password=data.get("password"),
        )
        return Response(TeamInvitationLinkSerializer(link).data)

    @extend_schema(
        parameters=[
            TEAM_ID_PARAMETER,
            OpenApiParameter(
                name="invitation_link_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the invitation link.",
            ),
        ],
        tags=["Teams"],
        operation_id="delete_team_invitation_link",
        description="Deletes a team invitation link. Members who joined stay.",
        responses={
            204: None,
            404: get_error_schema(
                [
                    "ERROR_TEAM_DOES_NOT_EXIST",
                    "ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(TEAM_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, team_id: int, invitation_link_id: int):
        action_type_registry.get(DeleteTeamInvitationLinkActionType.type).do(
            request.user, team_id, invitation_link_id
        )
        return Response(status=204)
