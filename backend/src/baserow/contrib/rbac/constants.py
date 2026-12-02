"""
Names shared by the role based permission system.
"""

from django.conf import settings

ADMIN_ROLE_UID = "ADMIN"
BUILDER_ROLE_UID = "BUILDER"
EDITOR_ROLE_UID = "EDITOR"
COMMENTER_ROLE_UID = "COMMENTER"
VIEWER_ROLE_UID = "VIEWER"
# Only injected by the permission manager, never assigned: it keeps the ancestors of an
# object someone has access to navigable.
READ_ONLY_ROLE_UID = "READ_ONLY"
NO_ACCESS_ROLE_UID = "NO_ACCESS"
# "No role": the member gets the workspace role of their teams instead.
NO_ROLE_LOW_PRIORITY_ROLE_UID = "NO_ROLE_LOW_PRIORITY"
# Internal marker used by the field permissions, never effective for the roles.
FIELD_PERMISSION_EDITOR_ROLE_UID = "FIELD_PERMISSION_EDITOR"

# The alias the basic permission system stores for the builder role.
MEMBER_ROLE_ALIAS = "MEMBER"

# Subject types that can hold a role, in priority order: the role of someone is stronger
# than the role of the teams they belong to.
USER_SUBJECT_TYPE = "auth.User"
TEAM_SUBJECT_TYPE = "baserow_enterprise.Team"
TEAM_MEMBER_SUBJECT_TYPES = (USER_SUBJECT_TYPE,)

# Name of the view ownership type whose views can carry roles.
RESTRICTED_VIEW_OWNERSHIP_TYPE = "restricted"

# Operations that nobody holds through a role, but that follow another operation.
# Writing the values of a field is allowed to who may update the rows of its table,
# until a permission manager for field permissions decides about it first.
OPERATION_ALIASES = {
    "database.table.field.write_values": "database.table.update_row",
}


def get_no_access_role_uid() -> str:
    return getattr(settings, "NO_ACCESS_ROLE_UID", NO_ACCESS_ROLE_UID)


def get_read_only_role_uid() -> str:
    return getattr(settings, "READ_ONLY_ROLE_UID", READ_ONLY_ROLE_UID)


def get_no_role_low_priority_role_uid() -> str:
    return getattr(settings, "NO_ROLE_LOW_PRIORITY_UID", NO_ROLE_LOW_PRIORITY_ROLE_UID)


def get_allowed_subject_types_by_priority() -> list[str]:
    return list(
        getattr(
            settings,
            "ALLOWED_SUBJECT_TYPE_BY_PRIORITY",
            [USER_SUBJECT_TYPE, TEAM_SUBJECT_TYPE],
        )
    )


def get_role_assignable_object_map() -> dict[str, tuple[str, str]]:
    """
    :return: For each scope type that can get roles the name of the operation to read
        the assignments and the one to change them.
    """

    return getattr(
        settings,
        "GET_ROLE_ASSIGNABLE_OBJECT_MAP",
        {
            "workspace": ("workspace.read_role", "workspace.assign_role"),
            "application": ("application.read_role", "application.update_role"),
            "database_table": (
                "database.table.read_role",
                "database.table.update_role",
            ),
            "database_view": (
                "database.table.view.read_role",
                "database.table.view.update_role",
            ),
        },
    )
