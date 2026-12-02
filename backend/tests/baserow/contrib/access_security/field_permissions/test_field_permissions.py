from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.access_security.field_permissions.actions import (
    UpdateFieldPermissionsActionType,
)
from baserow.contrib.access_security.field_permissions.handler import (
    FieldPermissionsHandler,
)
from baserow.contrib.access_security.models import FieldPermissions
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.operations import (
    SubmitAnonymousFieldValuesOperationType,
    WriteFieldValuesOperationType,
)
from baserow.contrib.database.rows.handler import RowHandler
from baserow.core.action.handler import ActionHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.handler import CoreHandler
from baserow.core.types import PermissionCheck

WRITE = WriteFieldValuesOperationType.type


@pytest.fixture
def setup(data_fixture):
    admin = data_fixture.create_user(session_id="admin-session")
    member = data_fixture.create_user(session_id="member-session")
    other_member = data_fixture.create_user()
    workspace = data_fixture.create_workspace(
        user=admin, members=[member, other_member]
    )
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    field = data_fixture.create_text_field(table=table, name="Restricted")
    return {
        "admin": admin,
        "member": member,
        "other_member": other_member,
        "workspace": workspace,
        "table": table,
        "field": field,
    }


def can_write(user, field):
    return CoreHandler().check_permissions(
        user,
        WRITE,
        workspace=field.table.database.workspace,
        context=field,
        raise_permission_exceptions=False,
    )


def headers(data_fixture, user):
    return {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}


def permissions_url(field):
    return reverse(
        "api:access_security_fields:permissions", kwargs={"field_id": field.id}
    )


@pytest.mark.django_db
def test_unrestricted_field_is_writable_by_members(setup):
    assert can_write(setup["admin"], setup["field"])
    assert can_write(setup["member"], setup["field"])


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role,admin_can,member_can",
    [
        ("NOBODY", False, False),
        ("ADMIN", True, False),
        ("BUILDER", True, True),
    ],
)
def test_role_matrix(setup, role, admin_can, member_can):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], role
    )
    assert bool(can_write(setup["admin"], setup["field"])) is admin_can
    assert bool(can_write(setup["member"], setup["field"])) is member_can


@pytest.mark.django_db
def test_custom_role_needs_a_selected_subject(setup):
    result = FieldPermissionsHandler.update_field_permissions(
        setup["admin"],
        setup["field"],
        "CUSTOM",
        subjects=[{"subject_type": "auth.User", "subject_id": setup["member"].id}],
    )
    assert result["subjects"][0]["subject_id"] == setup["member"].id
    assert can_write(setup["member"], setup["field"])
    assert not can_write(setup["other_member"], setup["field"])
    # Not selected, so even an admin can't write.
    assert not can_write(setup["admin"], setup["field"])


@pytest.mark.django_db
def test_custom_role_without_subjects_allows_nobody(setup):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "CUSTOM", subjects=[]
    )
    assert not can_write(setup["admin"], setup["field"])
    assert not can_write(setup["member"], setup["field"])


@pytest.mark.django_db
def test_user_who_left_the_workspace_is_a_hidden_subject(setup, data_fixture):
    outsider = data_fixture.create_user()
    from baserow.contrib.access_security.models import FieldPermissionsSubject

    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "CUSTOM", subjects=[]
    )
    FieldPermissionsSubject.objects.create(
        field=setup["field"], subject_type="auth.User", subject_id=outsider.id
    )
    result = FieldPermissionsHandler.get_field_permissions(
        setup["admin"], setup["field"]
    )
    assert result["subjects"] == []

    # Saving without listing the hidden subject keeps it.
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"],
        setup["field"],
        "CUSTOM",
        subjects=[{"subject_type": "auth.User", "subject_id": setup["member"].id}],
    )
    assert FieldPermissionsSubject.objects.filter(
        field=setup["field"], subject_id=outsider.id
    ).exists()


@pytest.mark.django_db
def test_editor_role_resets_everything(setup):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "NOBODY"
    )
    result = FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "EDITOR"
    )
    assert result["allow_in_forms"] is True
    assert not FieldPermissions.objects.filter(field=setup["field"]).exists()
    assert can_write(setup["member"], setup["field"])


@pytest.mark.django_db
def test_checks_are_batched(setup, data_fixture):
    fields = [
        data_fixture.create_text_field(table=setup["table"], name=f"f{i}")
        for i in range(6)
    ]
    for field in fields[:3]:
        FieldPermissionsHandler.update_field_permissions(
            setup["admin"], field, "BUILDER"
        )

    def run(count):
        checks = [PermissionCheck(setup["member"], WRITE, f) for f in fields[:count]]
        with CaptureQueriesContext(connection) as queries:
            CoreHandler().check_multiple_permissions(checks, setup["workspace"])
        return len(queries)

    # Warm the caches that the first check fills.
    # Unrestricted fields end up at the role permission manager, which caches the
    # roles it loads, so a check of all fields warms them too.
    run(6)
    assert run(2) == run(6)


@pytest.mark.django_db
def test_permissions_object_lists_the_unwritable_fields(setup):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "ADMIN", allow_in_forms=False
    )
    permissions = {
        p["name"]: p["permissions"]
        for p in CoreHandler().get_permissions(setup["member"], setup["workspace"])
    }
    assert permissions["write_field_values"] == {
        WRITE: {"default": True, "exceptions": [setup["field"].id]},
        SubmitAnonymousFieldValuesOperationType.type: {
            "default": True,
            "exceptions": [setup["field"].id],
        },
    }
    admin_permissions = {
        p["name"]: p["permissions"]
        for p in CoreHandler().get_permissions(setup["admin"], setup["workspace"])
    }
    assert admin_permissions["write_field_values"][WRITE]["exceptions"] == []


@pytest.mark.django_db
def test_anonymous_form_submission_follows_allow_in_forms(setup):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "BUILDER", allow_in_forms=False
    )
    allowed = data_field = Field.objects.filter(table=setup["table"])
    kept = CoreHandler().filter_queryset(
        AnonymousUser(),
        SubmitAnonymousFieldValuesOperationType.type,
        allowed,
        setup["workspace"],
    )
    assert setup["field"].id not in {f.id for f in kept}
    assert data_field.count() == 1

    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "BUILDER", allow_in_forms=True
    )
    kept = CoreHandler().filter_queryset(
        AnonymousUser(),
        SubmitAnonymousFieldValuesOperationType.type,
        allowed,
        setup["workspace"],
    )
    assert setup["field"].id in {f.id for f in kept}


@pytest.mark.django_db
def test_anonymous_cannot_write_values(setup):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "CUSTOM", subjects=[]
    )
    assert not can_write(AnonymousUser(), setup["field"])


@pytest.mark.django_db
def test_row_creation_is_blocked_for_restricted_fields(setup, data_fixture):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "ADMIN"
    )
    field_key = f"field_{setup['field'].id}"
    with pytest.raises(Exception):
        RowHandler().create_rows(
            setup["member"], setup["table"], [{field_key: "value"}]
        )
    rows = RowHandler().create_rows(
        setup["admin"], setup["table"], [{field_key: "value"}]
    )
    assert len(rows.created_rows) == 1


@pytest.mark.django_db
def test_row_endpoint_rejects_restricted_fields(setup, data_fixture, api_client):
    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "NOBODY"
    )
    response = api_client.post(
        reverse("api:database:rows:list", kwargs={"table_id": setup["table"].id}),
        {f"field_{setup['field'].id}": "x"},
        format="json",
        **headers(data_fixture, setup["member"]),
    )
    assert response.status_code in (
        HTTP_400_BAD_REQUEST,
        HTTP_401_UNAUTHORIZED,
        HTTP_403_FORBIDDEN,
    )


@pytest.mark.django_db
@pytest.mark.undo_redo
def test_undo_and_redo_restore_role_and_subjects(setup):
    admin = setup["admin"]
    field = setup["field"]
    action_type_registry.get_by_type(UpdateFieldPermissionsActionType).do(
        admin,
        field,
        "CUSTOM",
        False,
        [{"subject_type": "auth.User", "subject_id": setup["member"].id}],
    )
    action_type_registry.get_by_type(UpdateFieldPermissionsActionType).do(
        admin, field, "NOBODY", False
    )
    scope = UpdateFieldPermissionsActionType.scope(setup["table"].id)

    ActionHandler.undo(admin, [scope], "admin-session")
    permission = FieldPermissions.objects.get(field=field)
    assert permission.role == "CUSTOM"
    assert can_write(setup["member"], field)

    ActionHandler.undo(admin, [scope], "admin-session")
    assert not FieldPermissions.objects.filter(field=field).exists()

    ActionHandler.redo(admin, [scope], "admin-session")
    ActionHandler.redo(admin, [scope], "admin-session")
    assert FieldPermissions.objects.get(field=field).role == "NOBODY"


@pytest.mark.django_db
def test_api_get_and_patch(
    setup, data_fixture, api_client, django_capture_on_commit_callbacks
):
    admin_headers = headers(data_fixture, setup["admin"])
    response = api_client.get(permissions_url(setup["field"]), **admin_headers)
    assert response.status_code == HTTP_200_OK
    assert response.json() == {
        "field_id": setup["field"].id,
        "role": "EDITOR",
        "allow_in_forms": True,
        "subjects": [],
    }

    with (
        patch("baserow.ws.tasks.broadcast_to_users.delay") as broadcast,
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = api_client.patch(
            permissions_url(setup["field"]),
            {"role": "BUILDER", "allow_in_forms": False},
            format="json",
            **admin_headers,
        )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["role"] == "BUILDER"
    assert body["can_write_values"] is True
    broadcast.assert_called_once()
    payload = broadcast.call_args[0][1]
    assert payload["type"] == "field_permissions_updated"
    assert payload["field_id"] == setup["field"].id
    assert set(broadcast.call_args[0][0]) == {
        setup["admin"].id,
        setup["member"].id,
        setup["other_member"].id,
    }


@pytest.mark.django_db
def test_api_requires_an_admin(setup, data_fixture, api_client):
    # Builders may manage the permissions of the fields, so use a lower role.
    editor = data_fixture.create_user()
    data_fixture.create_user_workspace(
        workspace=setup["workspace"], user=editor, permissions="EDITOR"
    )
    member_headers = headers(data_fixture, editor)
    response = api_client.get(permissions_url(setup["field"]), **member_headers)
    assert response.status_code == HTTP_401_UNAUTHORIZED
    response = api_client.patch(
        permissions_url(setup["field"]),
        {"role": "NOBODY"},
        format="json",
        **member_headers,
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_api_unknown_field(setup, data_fixture, api_client):
    response = api_client.get(
        reverse("api:access_security_fields:permissions", kwargs={"field_id": 9999}),
        **headers(data_fixture, setup["admin"]),
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_FIELD_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_api_validation(setup, data_fixture, api_client):
    admin_headers = headers(data_fixture, setup["admin"])
    url = permissions_url(setup["field"])
    member = {"subject_type": "auth.User", "subject_id": setup["member"].id}

    response = api_client.patch(
        url, {"role": "ADMIN", "subjects": [member]}, format="json", **admin_headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.patch(
        url,
        {"role": "CUSTOM", "subjects": [member, member]},
        format="json",
        **admin_headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST

    response = api_client.patch(
        url,
        {"role": "CUSTOM", "subjects": [{"subject_type": "team", "subject_id": 1}]},
        format="json",
        **admin_headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_missing_and_foreign_subjects_look_the_same(setup, data_fixture, api_client):
    outsider = data_fixture.create_user()
    admin_headers = headers(data_fixture, setup["admin"])

    def patch(subject_id):
        return api_client.patch(
            permissions_url(setup["field"]),
            {
                "role": "CUSTOM",
                "subjects": [{"subject_type": "auth.User", "subject_id": subject_id}],
            },
            format="json",
            **admin_headers,
        )

    missing = patch(999999)
    foreign = patch(outsider.id)
    assert missing.status_code == foreign.status_code == HTTP_404_NOT_FOUND
    assert missing.json() == foreign.json()
    assert missing.json()["error"] == "ERROR_SUBJECT_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_subject_options(setup, data_fixture, api_client):
    admin_headers = headers(data_fixture, setup["admin"])
    url = reverse(
        "api:access_security_fields:subjects", kwargs={"field_id": setup["field"].id}
    )
    response = api_client.get(url, **admin_headers)
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["count"] == 3
    assert {r["subject_id"] for r in body["results"]} == {
        setup["admin"].id,
        setup["member"].id,
        setup["other_member"].id,
    }
    assert {r["subject_type"] for r in body["results"]} == {"auth.User"}

    response = api_client.get(
        url,
        {"exclude_user_ids": f"{setup['admin'].id},{setup['member'].id}"},
        **admin_headers,
    )
    assert [r["subject_id"] for r in response.json()["results"]] == [
        setup["other_member"].id
    ]

    response = api_client.get(url, {"size": 2, "page": 2}, **admin_headers)
    assert len(response.json()["results"]) == 1

    response = api_client.get(
        url, {"search": setup["member"].first_name}, **admin_headers
    )
    assert setup["member"].id in [r["subject_id"] for r in response.json()["results"]]


@pytest.mark.django_db
def test_changes_are_recorded_in_the_audit_log(setup):
    from baserow.contrib.access_security.models import AuditLogEntry

    action_type_registry.get_by_type(UpdateFieldPermissionsActionType).do(
        setup["admin"], setup["field"], "ADMIN", False
    )
    entry = AuditLogEntry.objects.get(action_type="update_field_permissions")
    assert entry.workspace_id == setup["workspace"].id
    assert entry.action_params["role"] == "ADMIN"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "workspace_role,builder_field,custom_field",
    [
        ("ADMIN", True, True),
        ("MEMBER", True, True),
        # The roles the rbac permission manager stores on the membership.
        ("BUILDER", True, True),
        ("EDITOR", False, True),
        ("COMMENTER", False, False),
        ("VIEWER", False, False),
        ("NO_ACCESS", False, False),
    ],
)
def test_role_levels_follow_the_stored_workspace_role(
    setup, data_fixture, workspace_role, builder_field, custom_field
):
    user = data_fixture.create_user()
    data_fixture.create_user_workspace(
        workspace=setup["workspace"], user=user, permissions=workspace_role
    )

    FieldPermissionsHandler.update_field_permissions(
        setup["admin"], setup["field"], "BUILDER"
    )
    assert bool(can_write(user, setup["field"])) is builder_field

    FieldPermissionsHandler.update_field_permissions(
        setup["admin"],
        setup["field"],
        "CUSTOM",
        subjects=[{"subject_type": "auth.User", "subject_id": user.id}],
    )
    assert bool(can_write(user, setup["field"])) is custom_field
