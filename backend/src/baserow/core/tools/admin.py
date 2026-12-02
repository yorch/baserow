"""
Instance administration tools of the staff-scoped MCP endpoint. Every tool acts as
the staff user of the endpoint and runs the same operations and permission checks as
the admin REST views in ``baserow.api.admin``. There is no workspace: the tools take
the ids they work on.

``admin_tool_execution`` reloads the user and refuses the call unless they are still
active, still staff and not scheduled for deletion, on every call.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Annotated, Any, Literal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Prefetch, Q

from pydantic import Field

from baserow.core.admin.dashboard.handler import AdminDashboardHandler
from baserow.core.admin.users.exceptions import (
    CannotDeactivateYourselfException,
    CannotDeleteYourselfException,
    UserDoesNotExistException,
)
from baserow.core.admin.users.handler import UserAdminHandler
from baserow.core.admin.workspaces.exceptions import CannotDeleteATemplateGroupError
from baserow.core.admin.workspaces.handler import WorkspacesAdminHandler
from baserow.core.db import specific_queryset
from baserow.core.exceptions import (
    IsNotAdminError,
    TemplateDoesNotExist,
    WorkspaceDoesNotExist,
)
from baserow.core.handler import CoreHandler
from baserow.core.models import Application, Settings, Workspace
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolFailedError
from baserow.core.tools.management import (
    Page,
    PageSize,
    SearchText,
    paginate,
    plain,
    translate_errors,
)
from baserow.core.two_factor_auth.exceptions import TwoFactorAuthNotConfigured
from baserow.core.two_factor_auth.models import TwoFactorAuthProviderModel
from baserow.core.user.exceptions import UserAlreadyExist
from baserow.core.user_templates.constants import USER_TEMPLATE_ADMIN_STATES
from baserow.core.user_templates.exceptions import (
    TemplateAlreadyApproved,
    TemplateAlreadyRejected,
    TemplateBlocked,
    TemplateHasNoContent,
    TemplateNotReviewable,
    TemplateUpdated,
)
from baserow.core.user_templates.handler import UserTemplateHandler

User = get_user_model()

NOT_STAFF_MESSAGE = "This tool is only available to active staff users."


def admin_tool_execution(function):
    """
    Like ``tool_execution`` for the tools of a staff-scoped endpoint: a fresh
    permission cache per call, and the staff flag is read from the database on every
    call, so demoting or deactivating the user stops the endpoint immediately, also
    for an OAuth token that hasn't expired.
    """

    @wraps(function)
    def wrapped(ctx: ToolContext, *args, **kwargs):
        from baserow.core.cache import local_cache

        with local_cache.isolated():
            user = User.objects.select_related("profile").filter(pk=ctx.user.pk).first()
            if (
                user is None
                or not user.is_active
                or not user.is_staff
                or user.profile.to_be_deleted
            ):
                raise IsNotAdminError(NOT_STAFF_MESSAGE)
            return function(replace(ctx, user=user, workspace=None), *args, **kwargs)

    wrapped.is_tool_execution = True
    return wrapped


UserId = Annotated[int, Field(ge=1, description="The id of the user.")]
WorkspaceId = Annotated[int, Field(ge=1, description="The id of the workspace.")]
TemplateId = Annotated[int, Field(ge=1, description="The id of the template.")]
UserSort = Literal[
    "id",
    "-id",
    "name",
    "-name",
    "username",
    "-username",
    "date_joined",
    "-date_joined",
    "last_login",
    "-last_login",
]
WorkspaceSort = Literal[
    "id",
    "-id",
    "name",
    "-name",
    "created_on",
    "-created_on",
    "application_count",
    "-application_count",
]

USER_ERRORS = {
    UserDoesNotExistException: "The user doesn't exist.",
    CannotDeactivateYourselfException: "You can't deactivate yourself or remove "
    "your own staff status.",
    CannotDeleteYourselfException: "You can't delete yourself.",
    UserAlreadyExist: None,
}
TEMPLATE_ERRORS = {
    TemplateDoesNotExist: "The template doesn't exist.",
    TemplateBlocked: "The template is blocked.",
    TemplateUpdated: "The template changed since it was listed. List it again and "
    "use the new values.",
    TemplateAlreadyApproved: "The template is already approved.",
    TemplateAlreadyRejected: "The template is already rejected.",
    TemplateNotReviewable: "The template can't be reviewed in its current state.",
    TemplateHasNoContent: "The template has no content.",
}


def _serialize_user(user) -> dict[str, Any]:
    try:
        two_factor = user.two_factor_auth_provider
    except User.two_factor_auth_provider.RelatedObjectDoesNotExist:
        two_factor = None
    return {
        "id": user.id,
        "username": user.username,
        "name": user.first_name,
        "is_active": user.is_active,
        "is_staff": user.is_staff,
        "date_joined": user.date_joined,
        "last_login": user.last_login,
        "two_factor_auth_enabled": bool(two_factor and two_factor.is_enabled),
        "workspaces": [
            {
                "id": membership.workspace_id,
                "name": membership.workspace.name,
                "permissions": membership.permissions,
            }
            for membership in user.workspaceuser_set.all()
        ],
    }


def _users():
    return User.objects.prefetch_related(
        "workspaceuser_set__workspace",
        Prefetch(
            "two_factor_auth_provider",
            queryset=specific_queryset(TwoFactorAuthProviderModel.objects.all()),
        ),
    )


@admin_tool_execution
def admin_list_users(
    ctx: ToolContext,
    search: SearchText = None,
    sort: Annotated[
        UserSort, Field(description="Prefix with - to sort descending.")
    ] = "id",
    page: Page = 1,
    size: PageSize = 25,
) -> dict[str, Any]:
    """
    List the users of this Baserow instance with their status and workspaces. Search
    matches the id, email and name. Only available to staff users.
    """

    queryset = _users()
    if search:
        query = Q(username__icontains=search) | Q(first_name__icontains=search)
        if search.isdigit():
            query |= Q(id=int(search))
        queryset = queryset.filter(query)
    descending = sort.startswith("-")
    field = {"name": "first_name"}.get(sort.lstrip("-"), sort.lstrip("-"))
    queryset = queryset.order_by(f"-{field}" if descending else field, "id")
    return paginate(
        queryset, page, size, lambda users: [_serialize_user(u) for u in users]
    )


@admin_tool_execution
def admin_get_user(ctx: ToolContext, user_id: UserId) -> dict[str, Any]:
    """Get one user of this Baserow instance. Only available to staff users."""

    with translate_errors(USER_ERRORS):
        user = _users().filter(id=user_id).first()
        if user is None:
            raise UserDoesNotExistException()
    return plain(_serialize_user(user))


@admin_tool_execution
def admin_update_user(
    ctx: ToolContext,
    user_id: UserId,
    name: Annotated[
        str | None, Field(min_length=2, max_length=60, description="The new name.")
    ] = None,
    is_staff: Annotated[
        bool | None,
        Field(description="Whether the user is an instance admin (staff)."),
    ] = None,
    is_active: Annotated[
        bool | None,
        Field(description="Whether the user can log in. False deactivates the user."),
    ] = None,
) -> dict[str, Any]:
    """
    Change the name, the staff status or the active status of a user. You can't
    deactivate yourself or remove your own staff status. The email and password
    can't be changed with this tool. Only available to staff users.
    """

    if name is None and is_staff is None and is_active is None:
        raise ToolFailedError("Provide name, is_staff or is_active to change.")
    with translate_errors(USER_ERRORS):
        with transaction.atomic():
            UserAdminHandler().update_user(
                ctx.user, user_id, name=name, is_staff=is_staff, is_active=is_active
            )
    return admin_get_user(ctx, user_id)


@admin_tool_execution
def admin_delete_user(ctx: ToolContext, user_id: UserId) -> dict[str, Any]:
    """
    Permanently delete a user and the data that depends on them. You can't delete
    yourself. This can't be undone. Only available to staff users.
    """

    with translate_errors(USER_ERRORS):
        UserAdminHandler().delete_user(ctx.user, user_id)
    return {"deleted": True, "user_id": user_id}


@admin_tool_execution
def admin_disable_user_two_factor_auth(
    ctx: ToolContext, user_id: UserId
) -> dict[str, Any]:
    """
    Remove the two-factor authentication of a user, for example because they lost
    their device and backup codes. They can log in with only their password and
    configure it again. Only available to staff users.
    """

    from baserow.core.action.registries import action_type_registry
    from baserow.core.admin.users.actions import AdminDisableTwoFactorAuthActionType

    with translate_errors(
        {
            **USER_ERRORS,
            TwoFactorAuthNotConfigured: "The user has no two-factor authentication.",
        }
    ):
        with transaction.atomic():
            action_type_registry.get_by_type(AdminDisableTwoFactorAuthActionType).do(
                ctx.user, user_id
            )
    return {"disabled": True, "user_id": user_id}


@admin_tool_execution
def admin_get_dashboard_stats(ctx: ToolContext) -> dict[str, Any]:
    """
    Instance statistics: the total users, workspaces and applications, and the new
    and active users over the last 24 hours, 7 days and 30 days, with the previous
    period for comparison, and per day for the last 30 days. Only available to staff
    users.
    """

    handler = AdminDashboardHandler()
    now = datetime.now(timezone.utc)
    result = {
        "total_users": User.objects.filter(is_active=True).count(),
        "total_workspaces": Workspace.objects.filter(template__isnull=True)
        .exclude(id__in=UserTemplateHandler().get_workspaces_held_by_jobs())
        .count(),
        "total_applications": Application.objects_without_shared.filter(
            workspace__template__isnull=True
        ).count(),
    }
    result.update(
        handler.get_new_user_counts(
            {
                "new_users_last_24_hours": timedelta(hours=24),
                "new_users_last_7_days": timedelta(days=7),
                "new_users_last_30_days": timedelta(days=30),
            },
            include_previous=True,
        )
    )
    result.update(
        handler.get_active_user_count(
            {
                "active_users_last_24_hours": timedelta(hours=24),
                "active_users_last_7_days": timedelta(days=7),
                "active_users_last_30_days": timedelta(days=30),
            },
            include_previous=True,
        )
    )
    result["new_users_per_day"] = handler.get_new_user_count_per_day(
        timedelta(days=30), now=now
    )
    result["active_users_per_day"] = handler.get_active_user_count_per_day(
        timedelta(days=30), now=now
    )
    return plain(result)


@admin_tool_execution
def admin_list_workspaces(
    ctx: ToolContext,
    search: SearchText = None,
    sort: WorkspaceSort = "id",
    page: Page = 1,
    size: PageSize = 25,
) -> dict[str, Any]:
    """
    List every workspace of this Baserow instance with its members and application
    count. Search matches the id and name. Only available to staff users.
    """

    queryset = (
        Workspace.objects.prefetch_related("workspaceuser_set__user")
        .annotate(
            application_count=Count(
                "application", filter=Q(application__sharedapplication__isnull=True)
            ),
            template_count=Count("template"),
        )
        .exclude(template_count__gt=0)
        .exclude(id__in=UserTemplateHandler().get_workspaces_held_by_jobs())
    )
    if search:
        query = Q(name__icontains=search)
        if search.isdigit():
            query |= Q(id=int(search))
        queryset = queryset.filter(query)
    descending = sort.startswith("-")
    field = sort.lstrip("-")
    queryset = queryset.order_by(f"-{field}" if descending else field, "id")

    def serialize(workspaces):
        return [
            {
                "id": w.id,
                "name": w.name,
                "created_on": w.created_on,
                "application_count": w.application_count,
                "users": [
                    {
                        "id": m.user_id,
                        "email": m.user.email,
                        "permissions": m.permissions,
                    }
                    for m in w.workspaceuser_set.all()
                ],
            }
            for w in workspaces
        ]

    return paginate(queryset, page, size, serialize)


@admin_tool_execution
def admin_delete_workspace(
    ctx: ToolContext, workspace_id: WorkspaceId
) -> dict[str, Any]:
    """
    Permanently delete a workspace and every application in it, bypassing the trash.
    This can't be undone. Only available to staff users.
    """

    with translate_errors(
        {
            WorkspaceDoesNotExist: "The workspace doesn't exist.",
            CannotDeleteATemplateGroupError: "The workspace belongs to a template "
            "and can't be deleted.",
        }
    ):
        with transaction.atomic():
            workspace = CoreHandler().get_workspace(
                workspace_id,
                base_queryset=Workspace.objects.select_for_update(of=("self",)),
            )
            if UserTemplateHandler().is_workspace_held_by_job(workspace):
                raise CannotDeleteATemplateGroupError()
            WorkspacesAdminHandler().delete_workspace(ctx.user, workspace)
    return {"deleted": True, "workspace_id": workspace_id}


def _serialize_settings(settings: Settings) -> dict[str, Any]:
    from baserow.api.settings.serializers import SettingsSerializer

    data = dict(SettingsSerializer(settings).data)
    # The logo is a file reference, not a setting an assistant can use.
    data.pop("co_branding_logo", None)
    return plain(data)


@admin_tool_execution
def admin_get_instance_settings(ctx: ToolContext) -> dict[str, Any]:
    """
    Get the instance settings: signups, password reset, account deletion delay,
    email verification, user templates and more. Only available to staff users.
    """

    settings = CoreHandler().get_settings()
    return {**_serialize_settings(settings), "instance_id": str(settings.instance_id)}


@admin_tool_execution
def admin_update_instance_settings(
    ctx: ToolContext,
    allow_new_signups: bool | None = None,
    allow_signups_via_workspace_invitations: bool | None = None,
    allow_reset_password: bool | None = None,
    allow_global_workspace_creation: bool | None = None,
    account_deletion_grace_delay: Annotated[int | None, Field(ge=0)] = None,
    track_workspace_usage: bool | None = None,
    show_baserow_help_request: bool | None = None,
    email_verification: Literal["no_verification", "recommended", "mandatory"]
    | None = None,
    verify_import_signature: bool | None = None,
    allow_reporting_abuse: bool | None = None,
    user_templates_require_approval: bool | None = None,
    allow_user_templates: bool | None = None,
) -> dict[str, Any]:
    """
    Change instance settings. Only the settings you pass are changed. Settings that
    control who can sign up or reset passwords affect everyone on the instance.
    Only available to staff users.
    """

    from baserow.core.action.registries import action_type_registry
    from baserow.core.actions import UpdateAdminSettingsActionType

    values = {
        key: value
        for key, value in {
            "allow_new_signups": allow_new_signups,
            "allow_signups_via_workspace_invitations": (
                allow_signups_via_workspace_invitations
            ),
            "allow_reset_password": allow_reset_password,
            "allow_global_workspace_creation": allow_global_workspace_creation,
            "account_deletion_grace_delay": account_deletion_grace_delay,
            "track_workspace_usage": track_workspace_usage,
            "show_baserow_help_request": show_baserow_help_request,
            "email_verification": email_verification,
            "verify_import_signature": verify_import_signature,
            "allow_reporting_abuse": allow_reporting_abuse,
            "user_templates_require_approval": user_templates_require_approval,
            "allow_user_templates": allow_user_templates,
        }.items()
        if value is not None
    }
    if not values:
        raise ToolFailedError("Provide at least one setting to change.")
    with transaction.atomic():
        settings = action_type_registry.get_by_type(UpdateAdminSettingsActionType).do(
            ctx.user, **values
        )
    return _serialize_settings(settings)


_SECRET_NAME_PARTS = ("key", "secret", "token", "password", "auth", "credential")


def _serialize_ai_provider(provider) -> dict[str, Any]:
    return {
        "id": provider.id,
        "provider_type": provider.provider_type,
        "is_active": provider.is_active,
        "has_api_key": bool(getattr(provider, "api_key", "")),
        # The API key is never returned. Setting names that look like credentials are
        # hidden too.
        "settings": {
            name: (
                "***"
                if any(part in name.lower() for part in _SECRET_NAME_PARTS) and value
                else value
            )
            for name, value in (provider.extra_settings or {}).items()
        },
        "models": [
            {
                "id": model.id,
                "model_identifier": model.model_identifier,
                "is_enabled": model.is_enabled,
                "feature_types": model.feature_types,
            }
            for model in provider.models.all()
        ],
    }


@admin_tool_execution
def admin_list_ai_providers(ctx: ToolContext) -> list[dict[str, Any]]:
    """
    List the AI providers configured for the whole instance with their models. API
    keys are never returned. Only available to staff users.
    """

    from baserow.core.ai_provider.service import AIProviderService

    providers = AIProviderService.list_providers(ctx.user)
    return plain([_serialize_ai_provider(provider) for provider in providers])


@admin_tool_execution
def admin_set_ai_provider_active(
    ctx: ToolContext,
    provider_id: Annotated[int, Field(ge=1, description="The id of the provider.")],
    is_active: bool,
) -> dict[str, Any]:
    """
    Turn an instance AI provider on or off. Keys and settings can only be changed in
    the Baserow admin settings, so secrets never pass through a chat. Only available
    to staff users.
    """

    from baserow.core.ai_provider.service import AIProviderService

    with transaction.atomic():
        provider = AIProviderService.update_provider(
            ctx.user, provider_id, is_active=is_active
        )
    return plain(_serialize_ai_provider(provider))


@admin_tool_execution
def admin_get_user_template_counts(ctx: ToolContext) -> dict[str, int]:
    """
    The number of user templates per moderation state: in_review, public, rejected,
    blocked and private. Only available to staff users.
    """

    return UserTemplateHandler().count_templates_for_admin()


@admin_tool_execution
def admin_list_user_templates(
    ctx: ToolContext,
    state: Annotated[
        Literal[tuple(USER_TEMPLATE_ADMIN_STATES)],
        Field(description="The moderation state to list."),
    ],
    search: SearchText = None,
    page: Page = 1,
    size: PageSize = 25,
) -> dict[str, Any]:
    """
    List the user templates of one moderation state. Each item has the values
    (revision_id, state, listed, reviewed_on) the approve, reject, block and unblock
    tools need. Only available to staff users.
    """

    from baserow.api.admin.templates.serializers import AdminUserTemplateSerializer

    queryset = (
        UserTemplateHandler()
        .list_templates_for_admin(state)
        .prefetch_related("categories")
    )
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(author_name__icontains=search)
            | Q(author__email__icontains=search)
            | Q(root__author__email__icontains=search)
        )
    queryset = queryset.order_by("-template_updated_on", "-id")
    return paginate(
        queryset,
        page,
        size,
        lambda rows: AdminUserTemplateSerializer(rows, many=True).data,
    )


def _serialize_template_row(revision) -> dict[str, Any]:
    from baserow.api.admin.templates.views import serialize_admin_row

    return plain(serialize_admin_row(revision))


RevisionId = Annotated[
    int, Field(ge=1, description="The `revision_id` of the listed template.")
]
SeenState = Annotated[
    Literal[tuple(USER_TEMPLATE_ADMIN_STATES)],
    Field(description="The `state` of the template as listed."),
]
SeenListed = Annotated[bool, Field(description="The `listed` value as listed.")]
SeenReviewedOn = Annotated[
    datetime | None, Field(description="The `reviewed_on` value as listed.")
]
Reason = Annotated[str, Field(min_length=1, max_length=1000)]


@admin_tool_execution
def admin_approve_user_template(
    ctx: ToolContext,
    template_id: TemplateId,
    revision_id: RevisionId,
    state: SeenState,
    listed: SeenListed,
    reviewed_on: SeenReviewedOn,
) -> dict[str, Any]:
    """
    Approve a user template in review so it is listed for everybody on the instance.
    Pass the values from `admin_list_user_templates`; the call fails when the
    template changed since. Only available to staff users.
    """

    from baserow.core.action.registries import action_type_registry
    from baserow.core.user_templates.actions import ApproveUserTemplateAdminActionType

    with translate_errors(TEMPLATE_ERRORS):
        with transaction.atomic():
            revision = action_type_registry.get_by_type(
                ApproveUserTemplateAdminActionType
            ).do(ctx.user, template_id, revision_id, state, listed, reviewed_on)
            return _serialize_template_row(revision)


@admin_tool_execution
def admin_reject_user_template(
    ctx: ToolContext,
    template_id: TemplateId,
    revision_id: RevisionId,
    state: SeenState,
    listed: SeenListed,
    reviewed_on: SeenReviewedOn,
    reason: Reason,
) -> dict[str, Any]:
    """
    Reject a user template in review or a listed one, with a reason its author sees.
    Pass the values from `admin_list_user_templates`. Only available to staff users.
    """

    from baserow.core.action.registries import action_type_registry
    from baserow.core.user_templates.actions import RejectUserTemplateAdminActionType

    with translate_errors(TEMPLATE_ERRORS):
        with transaction.atomic():
            revision = action_type_registry.get_by_type(
                RejectUserTemplateAdminActionType
            ).do(ctx.user, template_id, revision_id, reason, state, listed, reviewed_on)
            return _serialize_template_row(revision)


@admin_tool_execution
def admin_block_user_template(
    ctx: ToolContext, template_id: TemplateId, revision_id: RevisionId, reason: Reason
) -> dict[str, Any]:
    """
    Block a user template: only its author and instance admins can open it, and its
    private link stops working. The reason is shown to its author. Only available to
    staff users.
    """

    from baserow.core.action.registries import action_type_registry
    from baserow.core.user_templates.actions import BlockUserTemplateAdminActionType

    with translate_errors(TEMPLATE_ERRORS):
        with transaction.atomic():
            revision = action_type_registry.get_by_type(
                BlockUserTemplateAdminActionType
            ).do(ctx.user, template_id, revision_id, reason)
            return _serialize_template_row(revision)


@admin_tool_execution
def admin_unblock_user_template(
    ctx: ToolContext, template_id: TemplateId, revision_id: RevisionId
) -> dict[str, Any]:
    """Unblock a blocked user template. Only available to staff users."""

    from baserow.core.action.registries import action_type_registry
    from baserow.core.user_templates.actions import UnblockUserTemplateAdminActionType

    with translate_errors(TEMPLATE_ERRORS):
        with transaction.atomic():
            revision = action_type_registry.get_by_type(
                UnblockUserTemplateAdminActionType
            ).do(ctx.user, template_id, revision_id)
            return _serialize_template_row(revision)
