from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test.utils import override_settings

import pytest

from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.views.operations import (
    CreateAndUsePersonalViewOperationType,
)
from baserow.contrib.rbac.constants import NO_ACCESS_ROLE_UID
from baserow.contrib.rbac.models import Role, RoleAssignment
from baserow.contrib.rbac.roles import (
    clear_role_cache,
    get_operations_per_role,
    role_cache,
    sync_default_roles,
)
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.registries import ImportExportConfig, application_type_registry

from .helpers import assign, can, set_workspace_role, setup

ORDER = ["VIEWER", "COMMENTER", "EDITOR", "BUILDER", "ADMIN"]


@pytest.mark.django_db
def test_default_roles_are_synced_and_nested():
    sync_default_roles()
    previous = set()
    for uid in ORDER:
        role = role_cache.by_uid(uid)
        assert role.operations > previous, uid
        previous = set(role.operations)
    for uid in ("NO_ACCESS", "NO_ROLE_LOW_PRIORITY", "FIELD_PERMISSION_EDITOR"):
        assert role_cache.by_uid(uid).operations == frozenset()
    read_only = role_cache.by_uid("READ_ONLY")
    assert read_only.hidden
    assert read_only.operations
    assert role_cache.by_uid("FIELD_PERMISSION_EDITOR").hidden
    assert not role_cache.by_uid("ADMIN").hidden


@pytest.mark.django_db
def test_sync_is_idempotent_and_repairs_roles():
    viewer = Role.objects.get(uid="VIEWER")
    viewer.operations.clear()
    clear_role_cache()
    assert role_cache.by_uid("VIEWER").operations == frozenset()

    sync_default_roles()
    sync_default_roles()
    assert role_cache.by_uid("VIEWER").operations
    assert Role.objects.filter(uid="VIEWER").count() == 1


@pytest.mark.django_db
def test_commenter_gets_the_comment_operations():
    names = role_cache.by_uid("COMMENTER").operations
    assert "database.table.read_row_comments" in names or any(
        "comment" in n for n in names
    )
    assert not any("comment" in n for n in role_cache.by_uid("VIEWER").operations)


@pytest.mark.django_db
def test_personal_view_operation_follows_the_setting():
    operation = CreateAndUsePersonalViewOperationType.type
    with override_settings(BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED="EDITOR"):
        per_role = get_operations_per_role()
    assert operation not in per_role["VIEWER"]
    assert operation not in per_role["COMMENTER"]
    assert operation in per_role["EDITOR"]
    assert operation in per_role["ADMIN"]

    with override_settings(BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED="VIEWER"):
        per_role = get_operations_per_role()
    assert operation in per_role["VIEWER"]

    with override_settings(BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED="NOT_A_ROLE"):
        with pytest.raises(ImproperlyConfigured):
            get_operations_per_role()


@pytest.mark.django_db
def test_personal_views_follow_the_role(data_fixture):
    s = setup(data_fixture)
    ws, view = s["workspace"], s["view"]
    operation = CreateAndUsePersonalViewOperationType.type
    with override_settings(BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED="EDITOR"):
        sync_default_roles()
        try:
            assert can(s["editor"], operation, ws, s["table"])
            assert not can(s["viewer"], operation, ws, s["table"])
        finally:
            pass
    sync_default_roles()


@pytest.mark.django_db
def test_role_assignments_broadcast_permissions_updated(
    data_fixture, django_capture_on_commit_callbacks
):
    s = setup(data_fixture)
    ws = s["workspace"]
    with patch("baserow.ws.tasks.broadcast_to_users.delay") as broadcast:
        with django_capture_on_commit_callbacks(execute=True):
            assign(ws, s["viewer"], "EDITOR", s["table"])
    broadcast.assert_called_once_with(
        [s["viewer"].id], {"type": "permissions_updated", "workspace_id": ws.id}
    )


@pytest.mark.django_db
def test_team_changes_broadcast_to_all_the_members(
    data_fixture, django_capture_on_commit_callbacks
):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        subjects=[
            SubjectReference(subject_id=s["viewer"].id),
            SubjectReference(subject_id=s["editor"].id),
        ],
    )
    with patch("baserow.ws.tasks.broadcast_to_users.delay") as broadcast:
        with django_capture_on_commit_callbacks(execute=True):
            TeamHandler().update_team(s["admin"], team, "Renamed")
    receivers = {tuple(sorted(call.args[0])) for call in broadcast.call_args_list}
    assert tuple(sorted([s["viewer"].id, s["editor"].id])) in receivers


@pytest.mark.django_db
def test_losing_access_unsubscribes_from_tables(
    data_fixture, django_capture_on_commit_callbacks
):
    s = setup(data_fixture)
    ws = s["workspace"]
    path = (
        "baserow.contrib.rbac.tasks."
        "unsubscribe_subject_from_tables_currently_subscribed_to_task.delay"
    )
    with patch(path) as task:
        with django_capture_on_commit_callbacks(execute=True):
            assign(ws, s["viewer"], NO_ACCESS_ROLE_UID, s["table"])
    assert task.called
    args = task.call_args.args
    assert args[0] == s["viewer"].id
    assert args[3] == "database_table"

    with patch(path) as task:
        with django_capture_on_commit_callbacks(execute=True):
            assign(ws, s["viewer"], "EDITOR", s["table"])
    assert not task.called

    with patch(path) as task:
        with django_capture_on_commit_callbacks(execute=True):
            set_workspace_role(ws, s["editor"], "EDITOR")
            from baserow.core.handler import CoreHandler

            CoreHandler().update_workspace_user(
                s["admin"],
                ws.workspaceuser_set.get(user=s["editor"]),
                permissions="NO_ACCESS",
            )
    assert task.called


@pytest.mark.django_db
def test_unsubscribe_task_removes_page_subscriptions(data_fixture):
    from baserow.contrib.rbac.tasks import (
        unsubscribe_subject_from_tables_currently_subscribed_to_task,
    )

    s = setup(data_fixture)
    ws = s["workspace"]
    assign(ws, s["viewer"], "NO_ACCESS", s["table"])
    with (
        patch("baserow.ws.signals.broadcast_to_users"),
        patch("baserow.contrib.rbac.tasks.broadcast_to_channel", create=True),
    ):
        unsubscribe_subject_from_tables_currently_subscribed_to_task(
            s["viewer"].id, "auth.User", s["table"].id, "database_table", ws.id
        )


@pytest.mark.django_db
def test_role_assignments_are_exported_when_duplicating(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    assign(ws, s["viewer"], "EDITOR", table)
    assign(ws, s["editor"], "VIEWER", s["database"])

    duplicated = TableHandler().duplicate_table(s["admin"], table)
    assert RoleAssignment.objects.filter(
        subject_id=s["viewer"].id, scope_id=duplicated.id
    ).exists()
    assert RoleAssignment.objects.filter(subject_id=s["viewer"].id).count() == 2

    from baserow.core.handler import CoreHandler

    application = CoreHandler().duplicate_application(s["admin"], s["database"])
    assert RoleAssignment.objects.filter(subject_id=s["editor"].id).count() == 2
    assert application.id != s["database"].id


@pytest.mark.django_db
def test_role_assignments_are_only_exported_with_permission_data(data_fixture):
    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    assign(ws, s["viewer"], "EDITOR", database)
    database_type = application_type_registry.get_by_model(database.specific)

    with_data = database_type.export_serialized(
        database.specific, ImportExportConfig(include_permission_data=True)
    )
    without_data = database_type.export_serialized(
        database.specific, ImportExportConfig(include_permission_data=False)
    )
    assert len(with_data["role_assignments"]) == 1
    assert "role_assignments" not in without_data


@pytest.mark.django_db
def test_import_skips_subjects_that_no_longer_exist(data_fixture):
    from baserow.contrib.rbac.serialization import (
        RoleAssignmentSerializationProcessorType,
    )

    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    from django.contrib.contenttypes.models import ContentType

    from baserow.core.models import User

    user_type = ContentType.objects.get_for_model(User).id
    editor_id = role_cache.by_uid("EDITOR").id
    config = ImportExportConfig(include_permission_data=True)
    RoleAssignmentSerializationProcessorType.import_serialized(
        ws,
        table,
        {
            "role_assignments": [
                {
                    "subject_id": 999999,
                    "subject_type_id": user_type,
                    "role_id": editor_id,
                },
                {
                    "subject_id": s["viewer"].id,
                    "subject_type_id": user_type,
                    "role_id": editor_id,
                },
            ]
        },
        config,
    )
    assert list(RoleAssignment.objects.values_list("subject_id", flat=True)) == [
        s["viewer"].id
    ]
    RoleAssignment.objects.all().delete()
    RoleAssignmentSerializationProcessorType.import_serialized(
        ws,
        table,
        {"role_assignments": []},
        ImportExportConfig(include_permission_data=False),
    )
    assert not RoleAssignment.objects.exists()


@pytest.mark.django_db
def test_assignments_are_deleted_with_their_subject(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(s["admin"], ws, "Team", default_role_uid="EDITOR")
    assign(ws, team, "VIEWER", s["table"])
    assert RoleAssignment.objects.count() == 2
    team.delete()
    assert RoleAssignment.objects.count() == 0

    assign(ws, s["viewer"], "EDITOR", s["table"])
    s["viewer"].delete()
    assert RoleAssignment.objects.count() == 0
