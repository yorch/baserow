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
from baserow.api.pagination import LimitOffsetPagination
from baserow.api.schemas import get_error_schema
from baserow.api.workspaces.errors import ERROR_INVALID_WORKSPACE_ROLE
from baserow.api.workspaces.invitation_links.errors import (
    ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST,
    ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED,
)
from baserow.api.workspaces.users.errors import ERROR_GROUP_USER_ALREADY_EXISTS
from baserow.core.action.registries import action_type_registry
from baserow.core.captcha.exceptions import CaptchaVerificationFailed
from baserow.core.captcha.handler import CaptchaHandler
from baserow.core.exceptions import (
    InvalidWorkspaceRole,
    LastAdminOfWorkspace,
    ObjectScopeTypeDoesNotExist,
    SubjectTypeNotExist,
    UserInvalidWorkspacePermissionsError,
    UserNotInWorkspace,
    WorkspaceDoesNotExist,
    WorkspaceInvitationLinkDoesNotExist,
    WorkspaceInvitationLinkSignupsDisabled,
    WorkspaceUserAlreadyExists,
)
from baserow.core.handler import CoreHandler
from baserow.core.registries import (
    object_scope_type_registry,
    subject_type_registry,
)
from baserow.core.utils import get_user_remote_ip_address_from_request

from ...actions import (
    BatchAssignRoleActionType,
    CreateScopedInvitationActionType,
    CreateScopedInvitationLinkActionType,
    DeleteScopedInvitationActionType,
    DeleteScopedInvitationLinkActionType,
    UpdateScopedInvitationActionType,
    UpdateScopedInvitationLinkActionType,
)
from ...exceptions import (
    CannotAssignRoleExceptionToAdmin,
    CannotAssignRoleToSelf,
    DuplicateRoleAssignments,
    RoleNotExist,
    RoleUnsupported,
    ScopedInvitationDoesNotExist,
    ScopeNotExist,
    SubjectNotExist,
    SubjectUnsupported,
)
from ...handler import NewRoleAssignment, RoleAssignmentHandler
from ...resolution import get_scope_key
from ...roles import role_cache
from ...scoped import ScopedInvitationHandler
from .. import errors
from ..mixins import InvitationThrottleMixin
from ..serializers import (
    BatchCreateRoleAssignmentSerializer,
    CreateRoleAssignmentSerializer,
    CreateScopedInvitationLinkSerializer,
    CreateScopedInvitationSerializer,
    EffectiveAccessSerializer,
    RoleAssignmentSerializer,
    ScopedInvitationLinkSerializer,
    ScopedInvitationSerializer,
    ScopeQuerySerializer,
    SubjectRoleAssignmentsPageSerializer,
    SubjectRoleAssignmentsQuerySerializer,
    UpdateScopedInvitationLinkSerializer,
    UpdateScopedInvitationSerializer,
)

ROLE_EXCEPTIONS = {
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    UserInvalidWorkspacePermissionsError: ERROR_USER_INVALID_GROUP_PERMISSIONS,
    RoleNotExist: errors.ERROR_ROLE_DOES_NOT_EXIST,
    ScopeNotExist: errors.ERROR_SCOPE_DOES_NOT_EXIST,
    SubjectNotExist: errors.ERROR_SUBJECT_DOES_NOT_EXIST,
    SubjectUnsupported: errors.ERROR_SUBJECT_TYPE_UNSUPPORTED,
    RoleUnsupported: errors.ERROR_ROLE_DOES_NOT_EXIST,
    ObjectScopeTypeDoesNotExist: errors.ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST,
    SubjectTypeNotExist: errors.ERROR_SUBJECT_TYPE_DOES_NOT_EXIST,
    CannotAssignRoleToSelf: errors.ERROR_CANT_ASSIGN_ROLE_TO_SELF,
    CannotAssignRoleExceptionToAdmin: errors.ERROR_CANT_ASSIGN_ROLE_EXCEPTION_TO_ADMIN,
    LastAdminOfWorkspace: errors.ERROR_LAST_ADMIN_OF_GROUP,
    ScopedInvitationDoesNotExist: errors.ERROR_SCOPED_INVITATION_DOES_NOT_EXIST,
    DuplicateRoleAssignments: lambda e: (
        errors.ERROR_DUPLICATE_ROLE_ASSIGNMENTS[0],
        errors.ERROR_DUPLICATE_ROLE_ASSIGNMENTS[1],
        f"Duplicate role assignments at the following indexes: {e.duplicates}",
    ),
    InvalidWorkspaceRole: ERROR_INVALID_WORKSPACE_ROLE,
    WorkspaceInvitationLinkDoesNotExist: ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST,
    WorkspaceInvitationLinkSignupsDisabled: ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED,
    WorkspaceUserAlreadyExists: ERROR_GROUP_USER_ALREADY_EXISTS,
    CaptchaVerificationFailed: ERROR_CAPTCHA_VERIFICATION_FAILED,
}

WORKSPACE_ID_PARAMETER = OpenApiParameter(
    name="workspace_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the workspace.",
)


def get_scope(workspace, scope_type: str, scope_id: int):
    """
    :raises ObjectScopeTypeDoesNotExist: When no object scope type has the name.
    :raises ScopeNotExist: When the scope can't get roles or doesn't exist.
    """

    object_scope_type_registry.get(scope_type)
    return RoleAssignmentHandler().get_scope(workspace, scope_type, scope_id)


def get_subject(subject_type: str, subject_id: int):
    """
    :raises SubjectTypeNotExist: When no subject type has the name.
    :raises SubjectNotExist: When the subject doesn't exist.
    """

    subject = (
        subject_type_registry.get(subject_type)
        .get_queryset()
        .filter(id=subject_id)
        .first()
    )
    if subject is None:
        raise SubjectNotExist()
    return subject


def to_new_role_assignment(workspace, item: dict) -> NewRoleAssignment:
    return NewRoleAssignment(
        subject=get_subject(item["subject_type"], item["subject_id"]),
        role=item["role"],
        scope=get_scope(workspace, item["scope_type"], item["scope_id"]),
    )


def serialize_assignment(assignment):
    return None if assignment is None else RoleAssignmentSerializer(assignment).data


class RoleAssignmentsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="list_role_assignments",
        description="Lists the roles given on a scope of the workspace.",
        responses={
            200: RoleAssignmentSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                ["ERROR_GROUP_DOES_NOT_EXIST", "ERROR_SCOPE_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_query_parameters(ScopeQuerySerializer, return_validated=True)
    @map_exceptions(ROLE_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        handler = RoleAssignmentHandler()
        scope = get_scope(
            workspace, query_params["scope_type"], query_params["scope_id"]
        )
        handler.check_scope_permission(request.user, workspace, scope, "READ")
        return Response(
            RoleAssignmentSerializer(
                handler.get_role_assignments(workspace, scope), many=True
            ).data
        )

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="assign_role",
        description=(
            "Gives a user, identity or team a role on a scope of the workspace. "
            "Without a role the role of the subject on the scope is removed."
        ),
        request=CreateRoleAssignmentSerializer,
        responses={
            200: RoleAssignmentSerializer,
            204: None,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_CANT_ASSIGN_ROLE_TO_SELF",
                    "ERROR_LAST_ADMIN_OF_GROUP",
                    "ERROR_SUBJECT_TYPE_UNSUPPORTED",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_GROUP_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST",
                    "ERROR_SUBJECT_TYPE_DOES_NOT_EXIST",
                    "ERROR_SUBJECT_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(CreateRoleAssignmentSerializer, return_validated=True)
    @transaction.atomic
    def post(self, request, workspace_id: int, data):
        workspace = CoreHandler().get_workspace(workspace_id)
        item = to_new_role_assignment(workspace, data)
        assignments = action_type_registry.get(BatchAssignRoleActionType.type).do(
            request.user, workspace, [item]
        )
        if item.role is None:
            return Response(status=204)
        return Response(serialize_assignment(assignments[0]))


class BatchRoleAssignmentsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="batch_assign_role",
        description="Gives roles to several subjects in one request.",
        request=BatchCreateRoleAssignmentSerializer,
        responses={
            200: RoleAssignmentSerializer(many=True),
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_DUPLICATE_ROLE_ASSIGNMENTS",
                    "ERROR_CANT_ASSIGN_ROLE_TO_SELF",
                    "ERROR_LAST_ADMIN_OF_GROUP",
                    "ERROR_SUBJECT_TYPE_UNSUPPORTED",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_GROUP_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST",
                    "ERROR_SUBJECT_TYPE_DOES_NOT_EXIST",
                    "ERROR_SUBJECT_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(BatchCreateRoleAssignmentSerializer, return_validated=True)
    @transaction.atomic
    def post(self, request, workspace_id: int, data):
        workspace = CoreHandler().get_workspace(workspace_id)
        items = [to_new_role_assignment(workspace, item) for item in data["items"]]
        assignments = action_type_registry.get(BatchAssignRoleActionType.type).do(
            request.user, workspace, items
        )
        return Response([serialize_assignment(a) for a in assignments])


class EffectiveAccessView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="list_effective_access",
        description=(
            "Lists everyone who has access to the scope, with the role they have "
            "there and where it comes from."
        ),
        responses={
            200: EffectiveAccessSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                ["ERROR_GROUP_DOES_NOT_EXIST", "ERROR_SCOPE_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_query_parameters(ScopeQuerySerializer, return_validated=True)
    @map_exceptions(ROLE_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        handler = RoleAssignmentHandler()
        scope = get_scope(
            workspace, query_params["scope_type"], query_params["scope_id"]
        )
        handler.check_scope_permission(request.user, workspace, scope, "READ")

        accesses = handler.get_effective_access(workspace, scope)
        visible_team_ids = handler.get_visible_effective_access_team_ids(
            request.user, workspace, accesses
        )
        scope_type, scope_id = None, None
        results = []
        for access in accesses:
            scope_type, scope_id = access.source_scope_key
            results.append(
                {
                    "subject_type": handler.get_subject_type_name(access.subject),
                    "subject_id": access.subject.id,
                    "user_type": getattr(access.subject, "user_type", None),
                    "role": access.role.uid,
                    "source_scope_type": scope_type,
                    "source_scope_id": scope_id,
                    "through_teams": bool(access.teams),
                    "teams": [
                        {"id": team.id, "name": team.name}
                        for team in access.teams
                        if team.id in visible_team_ids
                    ],
                }
            )
        return Response(EffectiveAccessSerializer(results, many=True).data)


class SubjectRoleAssignmentsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="list_subject_role_assignments",
        description=(
            "Lists the roles a subject has on applications, tables and views of the "
            "workspace that the requester may read."
        ),
        responses={
            200: SubjectRoleAssignmentsPageSerializer,
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                ["ERROR_GROUP_DOES_NOT_EXIST", "ERROR_SUBJECT_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_query_parameters(
        SubjectRoleAssignmentsQuerySerializer, return_validated=True
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        subject_type = subject_type_registry.get(query_params["subject_type"])
        CoreHandler().check_permissions(
            request.user,
            subject_type.options_list_operation_type,
            workspace=workspace,
            context=workspace,
        )
        subject = (
            subject_type.get_queryset().filter(id=query_params["subject_id"]).first()
        )
        if (
            subject is None
            or not subject_type.are_in_workspace([subject], workspace)[0]
        ):
            raise SubjectNotExist()

        handler = RoleAssignmentHandler()
        by_subject = handler.get_subject_role_assignments(
            request.user, workspace, [subject]
        )
        subject_key = (type(subject).__name__, subject.id)
        items = []
        for entry in by_subject.get(subject_key, []):
            scope_type, scope_id = get_scope_key(entry.scope)
            locked_by = entry.locked_by
            items.append(
                {
                    "scope_type": scope_type,
                    "scope_id": scope_id,
                    "name": entry.scope.name,
                    "type": _scope_object_type(entry.scope),
                    "parents": [
                        {
                            "scope_type": get_scope_key(p)[0],
                            "scope_id": p.id,
                            "name": p.name,
                        }
                        for p in entry.parent_scopes
                    ],
                    "role": role_cache.by_id(entry.role_assignment.role_id).uid,
                    "locked_by": None
                    if locked_by is None
                    else {
                        "scope_type": get_scope_key(locked_by)[0],
                        "scope_id": locked_by.id,
                        "name": locked_by.name,
                    },
                }
            )
        paginator = LimitOffsetPagination()
        paginator.default_limit = 10
        paginator.max_limit = 100
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response(page)


def _scope_object_type(scope):
    from baserow.core.models import Application

    if isinstance(scope, Application):
        return scope.specific.get_type().type
    if hasattr(scope, "ownership_type"):
        specific = scope.specific
        from baserow.contrib.database.views.registries import view_type_registry

        return view_type_registry.get_by_model(specific).type
    return None


class ScopedInvitationsView(InvitationThrottleMixin, APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="list_scoped_invitations",
        description="Lists the pending invitations that carry a role on the scope.",
        responses={
            200: ScopedInvitationSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                ["ERROR_GROUP_DOES_NOT_EXIST", "ERROR_SCOPE_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_query_parameters(ScopeQuerySerializer, return_validated=True)
    @map_exceptions(ROLE_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        scope = get_scope(
            workspace, query_params["scope_type"], query_params["scope_id"]
        )
        handler = ScopedInvitationHandler()
        handler.check_scoped_invitation_permissions(
            request.user, workspace, scope, "READ"
        )
        return Response(
            ScopedInvitationSerializer(
                handler.get_scoped_invitations(workspace, scope), many=True
            ).data
        )

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="create_scoped_invitation",
        description=(
            "Invites someone by email with a role on one application, table or view."
        ),
        request=CreateScopedInvitationSerializer,
        responses={
            200: ScopedInvitationSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_GROUP_USER_ALREADY_EXISTS",
                    "ERROR_CAPTCHA_VERIFICATION_FAILED",
                    "ERROR_REQUEST_BODY_VALIDATION",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_GROUP_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
            429: None,
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(CreateScopedInvitationSerializer, return_validated=True)
    def post(self, request, workspace_id: int, data):
        CaptchaHandler.validate_if_required(
            "workspace_invitation",
            data.get("captcha_token"),
            get_user_remote_ip_address_from_request(request),
        )
        with transaction.atomic():
            workspace = CoreHandler().get_workspace(workspace_id)
            scope = get_scope(workspace, data["scope_type"], data["scope_id"])
            scoped_invitation = action_type_registry.get(
                CreateScopedInvitationActionType.type
            ).do(request.user, workspace, data["email"], data["role"], scope)
        return Response(ScopedInvitationSerializer(scoped_invitation).data)


class ScopedInvitationView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="scoped_invitation_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the scoped invitation.",
            )
        ],
        tags=["Role assignments"],
        operation_id="update_scoped_invitation",
        description="Changes the role a scoped invitation carries.",
        request=UpdateScopedInvitationSerializer,
        responses={
            200: ScopedInvitationSerializer,
            404: get_error_schema(
                [
                    "ERROR_SCOPED_INVITATION_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(UpdateScopedInvitationSerializer, return_validated=True)
    @transaction.atomic
    def patch(self, request, scoped_invitation_id: int, data):
        scoped_invitation = ScopedInvitationHandler().get_scoped_invitation(
            scoped_invitation_id
        )
        action_type_registry.get(UpdateScopedInvitationActionType.type).do(
            request.user, scoped_invitation, data["role"]
        )
        return Response(ScopedInvitationSerializer(scoped_invitation).data)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="scoped_invitation_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the scoped invitation.",
            )
        ],
        tags=["Role assignments"],
        operation_id="delete_scoped_invitation",
        description="Removes the role a scoped invitation carries.",
        responses={
            204: None,
            404: get_error_schema(
                ["ERROR_SCOPED_INVITATION_DOES_NOT_EXIST", "ERROR_SCOPE_DOES_NOT_EXIST"]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, scoped_invitation_id: int):
        scoped_invitation = ScopedInvitationHandler().get_scoped_invitation(
            scoped_invitation_id
        )
        action_type_registry.get(DeleteScopedInvitationActionType.type).do(
            request.user, scoped_invitation
        )
        return Response(status=204)


class ScopedInvitationLinksView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="list_scoped_invitation_links",
        description="Lists the invitation links that give a role on the scope.",
        responses={
            200: ScopedInvitationLinkSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                ["ERROR_GROUP_DOES_NOT_EXIST", "ERROR_SCOPE_DOES_NOT_EXIST"]
            ),
        },
    )
    @validate_query_parameters(ScopeQuerySerializer, return_validated=True)
    @map_exceptions(ROLE_EXCEPTIONS)
    def get(self, request, workspace_id: int, query_params):
        workspace = CoreHandler().get_workspace(workspace_id)
        scope = get_scope(
            workspace, query_params["scope_type"], query_params["scope_id"]
        )
        handler = ScopedInvitationHandler()
        handler.check_scoped_invitation_permissions(
            request.user, workspace, scope, "UPDATE"
        )
        return Response(
            ScopedInvitationLinkSerializer(
                handler.get_scoped_invitation_links(workspace, scope), many=True
            ).data
        )

    @extend_schema(
        parameters=[WORKSPACE_ID_PARAMETER],
        tags=["Role assignments"],
        operation_id="create_scoped_invitation_link",
        description="Creates an invitation link that gives a role on the scope.",
        request=CreateScopedInvitationLinkSerializer,
        responses={
            200: ScopedInvitationLinkSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED",
                    "ERROR_INVALID_WORKSPACE_ROLE",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_GROUP_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(CreateScopedInvitationLinkSerializer, return_validated=True)
    @transaction.atomic
    def post(self, request, workspace_id: int, data):
        workspace = CoreHandler().get_workspace(workspace_id)
        scope = get_scope(workspace, data["scope_type"], data["scope_id"])
        link = action_type_registry.get(CreateScopedInvitationLinkActionType.type).do(
            request.user, workspace, scope, data["permissions"], data.get("name", "")
        )
        return Response(ScopedInvitationLinkSerializer(link).data)


class ScopedInvitationLinkView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="invitation_link_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the invitation link.",
            )
        ],
        tags=["Role assignments"],
        operation_id="update_scoped_invitation_link",
        description="Updates the name, role or password of a scoped invitation link.",
        request=UpdateScopedInvitationLinkSerializer,
        responses={
            200: ScopedInvitationLinkSerializer,
            404: get_error_schema(
                [
                    "ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                    "ERROR_ROLE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @validate_body(UpdateScopedInvitationLinkSerializer, return_validated=True)
    @transaction.atomic
    def patch(self, request, invitation_link_id: int, data):
        link = ScopedInvitationHandler().get_scoped_invitation_link(invitation_link_id)
        action_type_registry.get(UpdateScopedInvitationLinkActionType.type).do(
            request.user,
            link,
            role=data.get("permissions"),
            name=data.get("name"),
            password=data.get("password"),
        )
        return Response(ScopedInvitationLinkSerializer(link).data)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="invitation_link_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the invitation link.",
            )
        ],
        tags=["Role assignments"],
        operation_id="delete_scoped_invitation_link",
        description="Deletes a scoped invitation link. Members who joined keep their role.",
        responses={
            204: None,
            404: get_error_schema(
                [
                    "ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST",
                    "ERROR_SCOPE_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(ROLE_EXCEPTIONS)
    @transaction.atomic
    def delete(self, request, invitation_link_id: int):
        link = ScopedInvitationHandler().get_scoped_invitation_link(invitation_link_id)
        action_type_registry.get(DeleteScopedInvitationLinkActionType.type).do(
            request.user, link
        )
        return Response(status=204)
