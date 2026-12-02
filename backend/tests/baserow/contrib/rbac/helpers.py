from django.shortcuts import reverse

from baserow.contrib.rbac.handler import NewRoleAssignment, RoleAssignmentHandler
from baserow.contrib.rbac.roles import role_cache
from baserow.core.handler import CoreHandler


def role(uid):
    return role_cache.by_uid(uid)


def auth(data_fixture, user):
    return {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}


def set_workspace_role(workspace, user, uid):
    """Stores the workspace role of a member."""

    workspace_user = workspace.workspaceuser_set.get(user=user)
    workspace_user.permissions = "MEMBER" if uid == "BUILDER" else uid
    workspace_user.save()
    from baserow.contrib.rbac.resolution import clear_resolution_cache

    clear_resolution_cache()


def assign(workspace, subject, uid, scope):
    return RoleAssignmentHandler().assign_role(subject, workspace, role(uid), scope)


def assign_batch(workspace, items):
    return RoleAssignmentHandler().assign_role_batch(
        workspace, [NewRoleAssignment(s, role(uid), scope) for s, uid, scope in items]
    )


def can(user, operation, workspace, context=None):
    return CoreHandler().check_permissions(
        user,
        operation,
        workspace=workspace,
        context=context if context is not None else workspace,
        raise_permission_exceptions=False,
    )


def setup(data_fixture):
    """
    An admin and four members (with the stored roles builder, editor, viewer and
    "no role") of a workspace with a database, a table and a grid view.
    """

    admin = data_fixture.create_user(first_name="Admin")
    builder = data_fixture.create_user(first_name="Builder")
    editor = data_fixture.create_user(first_name="Editor")
    viewer = data_fixture.create_user(first_name="Viewer")
    nobody = data_fixture.create_user(first_name="Nobody")
    workspace = data_fixture.create_workspace(
        custom_permissions=[
            (admin, "ADMIN"),
            (builder, "MEMBER"),
            (editor, "EDITOR"),
            (viewer, "VIEWER"),
            (nobody, "NO_ROLE_LOW_PRIORITY"),
        ]
    )
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    view = data_fixture.create_grid_view(table=table)
    return {
        "admin": admin,
        "builder": builder,
        "editor": editor,
        "viewer": viewer,
        "nobody": nobody,
        "workspace": workspace,
        "database": database,
        "table": table,
        "view": view,
    }


def role_url(workspace, suffix=""):
    return reverse("api:role:list", kwargs={"workspace_id": workspace.id}) + suffix
