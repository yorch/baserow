import pytest

from baserow.core.exceptions import IsNotAdminError
from baserow.core.models import Settings, Workspace
from baserow.core.tools import ToolContext, admin
from baserow.core.tools.errors import ToolFailedError, tool_error_message
from baserow.core.user_templates.handler import UserTemplateHandler


def _ctx(user):
    return ToolContext(user=user, workspace=None)


@pytest.fixture
def staff(data_fixture):
    return data_fixture.create_user(is_staff=True)


@pytest.mark.django_db
def test_every_admin_tool_refuses_a_user_who_is_not_staff(data_fixture):
    user = data_fixture.create_user()
    ctx = _ctx(user)

    for call in (
        lambda: admin.admin_list_users(ctx),
        lambda: admin.admin_get_user(ctx, user.id),
        lambda: admin.admin_update_user(ctx, user.id, name="Hacker"),
        lambda: admin.admin_delete_user(ctx, user.id),
        lambda: admin.admin_get_dashboard_stats(ctx),
        lambda: admin.admin_list_workspaces(ctx),
        lambda: admin.admin_get_instance_settings(ctx),
        lambda: admin.admin_update_instance_settings(ctx, allow_new_signups=False),
        lambda: admin.admin_list_ai_providers(ctx),
        lambda: admin.admin_get_user_template_counts(ctx),
    ):
        with pytest.raises(IsNotAdminError) as error:
            call()
        assert tool_error_message(error.value) == "Only active staff users can do this."


@pytest.mark.django_db
def test_the_staff_flag_is_read_from_the_database_on_every_call(data_fixture, staff):
    # The context holds a user object that is still staff, like a long-lived
    # endpoint, but the database says it isn't anymore.
    ctx = _ctx(staff)
    assert admin.admin_get_dashboard_stats(ctx)
    type(staff).objects.filter(id=staff.id).update(is_staff=False)

    with pytest.raises(IsNotAdminError):
        admin.admin_get_dashboard_stats(ctx)


@pytest.mark.django_db
def test_an_inactive_staff_user_or_one_to_be_deleted_is_refused(data_fixture):
    inactive = data_fixture.create_user(is_staff=True, is_active=False)
    deleted = data_fixture.create_user(is_staff=True, to_be_deleted=True)

    for user in (inactive, deleted):
        with pytest.raises(IsNotAdminError):
            admin.admin_list_users(_ctx(user))


@pytest.mark.django_db
def test_list_users_searches_sorts_and_pages(data_fixture, staff):
    data_fixture.create_user(first_name="Alpha One", email="alpha@example.com")
    data_fixture.create_user(first_name="Beta Two", email="beta@example.com")
    data_fixture.create_user(first_name="Gamma Three", email="gamma@example.com")
    ctx = _ctx(staff)

    result = admin.admin_list_users(ctx, search="beta")
    assert [u["username"] for u in result["results"]] == ["beta@example.com"]
    assert result["count"] == 1 and result["has_more"] is False

    result = admin.admin_list_users(ctx, sort="-name", size=2)
    assert result["count"] == 4 and result["has_more"] is True
    assert len(result["results"]) == 2
    names = [u["name"] for u in result["results"]]
    assert names == sorted(names, reverse=True)

    user = result["results"][0]
    assert set(user) == {
        "id",
        "username",
        "name",
        "is_active",
        "is_staff",
        "date_joined",
        "last_login",
        "two_factor_auth_enabled",
        "workspaces",
    }
    # A password hash is never part of the result.
    assert "password" not in str(result)


@pytest.mark.django_db
def test_get_user_includes_workspaces_and_reports_a_missing_user(data_fixture, staff):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, name="Team")

    result = admin.admin_get_user(_ctx(staff), user.id)

    assert result["workspaces"] == [
        {"id": workspace.id, "name": "Team", "permissions": "ADMIN"}
    ]
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_get_user(_ctx(staff), 999999)


@pytest.mark.django_db
def test_update_user_changes_name_staff_and_active(data_fixture, staff):
    user = data_fixture.create_user(first_name="Old Name")

    result = admin.admin_update_user(
        _ctx(staff), user.id, name="New Name", is_staff=True, is_active=False
    )

    assert result["name"] == "New Name"
    assert result["is_staff"] is True and result["is_active"] is False
    user.refresh_from_db()
    assert (user.first_name, user.is_staff, user.is_active) == ("New Name", True, False)


@pytest.mark.django_db
def test_update_user_cannot_lock_the_admin_out_or_change_nothing(data_fixture, staff):
    with pytest.raises(ToolFailedError, match="can't deactivate yourself"):
        admin.admin_update_user(_ctx(staff), staff.id, is_staff=False)
    with pytest.raises(ToolFailedError, match="can't deactivate yourself"):
        admin.admin_update_user(_ctx(staff), staff.id, is_active=False)
    with pytest.raises(ToolFailedError, match="Provide"):
        admin.admin_update_user(_ctx(staff), staff.id)
    staff.refresh_from_db()
    assert staff.is_staff and staff.is_active


@pytest.mark.django_db
def test_delete_user_removes_the_user_but_never_the_caller(data_fixture, staff):
    user = data_fixture.create_user()

    assert admin.admin_delete_user(_ctx(staff), user.id) == {
        "deleted": True,
        "user_id": user.id,
    }
    assert not type(user).objects.filter(id=user.id).exists()
    with pytest.raises(ToolFailedError, match="can't delete yourself"):
        admin.admin_delete_user(_ctx(staff), staff.id)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_delete_user(_ctx(staff), user.id)


@pytest.mark.django_db
def test_disable_two_factor_auth(data_fixture, staff):
    user = data_fixture.create_user()
    with pytest.raises(ToolFailedError, match="no two-factor"):
        admin.admin_disable_user_two_factor_auth(_ctx(staff), user.id)

    from baserow.core.two_factor_auth.models import TOTPAuthProviderModel

    TOTPAuthProviderModel.objects.create(user=user, enabled=True)
    assert admin.admin_get_user(_ctx(staff), user.id)["two_factor_auth_enabled"]

    result = admin.admin_disable_user_two_factor_auth(_ctx(staff), user.id)

    assert result == {"disabled": True, "user_id": user.id}
    assert not admin.admin_get_user(_ctx(staff), user.id)["two_factor_auth_enabled"]


@pytest.mark.django_db
def test_dashboard_stats(data_fixture, staff):
    data_fixture.create_user()
    data_fixture.create_workspace(user=staff)

    stats = admin.admin_get_dashboard_stats(_ctx(staff))

    assert stats["total_users"] == 2
    assert stats["total_workspaces"] == 1
    assert stats["new_users_last_24_hours"] == 2
    assert len(stats["new_users_per_day"]) >= 30
    assert "active_users_last_7_days" in stats


@pytest.mark.django_db
def test_list_and_delete_workspaces(data_fixture, staff):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, name="Zebra")
    data_fixture.create_workspace(user=staff, name="Other")
    data_fixture.create_database_application(workspace=workspace)

    result = admin.admin_list_workspaces(_ctx(staff), search="zeb")

    assert result["count"] == 1
    item = result["results"][0]
    assert item["id"] == workspace.id and item["application_count"] == 1
    assert item["users"] == [
        {"id": user.id, "email": user.email, "permissions": "ADMIN"}
    ]

    assert admin.admin_delete_workspace(_ctx(staff), workspace.id) == {
        "deleted": True,
        "workspace_id": workspace.id,
    }
    assert not Workspace.objects_and_trash.filter(id=workspace.id).exists()
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_delete_workspace(_ctx(staff), workspace.id)


@pytest.mark.django_db
def test_instance_settings_read_and_update(data_fixture, staff):
    ctx = _ctx(staff)

    settings = admin.admin_get_instance_settings(ctx)
    assert settings["allow_new_signups"] is True
    assert "co_branding_logo" not in settings
    assert settings["instance_id"]

    updated = admin.admin_update_instance_settings(
        ctx, allow_new_signups=False, account_deletion_grace_delay=7
    )

    assert updated["allow_new_signups"] is False
    assert updated["account_deletion_grace_delay"] == 7
    assert Settings.objects.get().allow_new_signups is False
    with pytest.raises(ToolFailedError, match="at least one"):
        admin.admin_update_instance_settings(ctx)


@pytest.mark.django_db
def test_ai_providers_never_expose_the_api_key(data_fixture, staff):
    from baserow.core.ai_provider.models import AIProviderConfig

    provider = AIProviderConfig.objects.create(
        provider_type="bedrock",
        api_key="sk-super-secret",
        extra_settings={"region": "eu-west-1", "access_key_id": "AKIAIOSFODNN7EXAMPLE"},
    )

    listed = admin.admin_list_ai_providers(_ctx(staff))

    assert "sk-super-secret" not in str(listed)
    assert "AKIAIOSFODNN7EXAMPLE" not in str(listed)
    assert listed[0]["has_api_key"] is True
    assert listed[0]["settings"] == {"region": "eu-west-1", "access_key_id": "***"}

    result = admin.admin_set_ai_provider_active(_ctx(staff), provider.id, False)
    assert result["is_active"] is False
    provider.refresh_from_db()
    assert provider.is_active is False


@pytest.mark.django_db
def test_user_template_counts_and_list(data_fixture, staff):
    ctx = _ctx(staff)

    counts = admin.admin_get_user_template_counts(ctx)
    assert counts == UserTemplateHandler().count_templates_for_admin()
    assert set(counts) == {"in_review", "public", "rejected", "blocked", "private"}

    result = admin.admin_list_user_templates(ctx, state="in_review")
    assert result["count"] == 0 and result["results"] == []


@pytest.mark.django_db
def test_template_moderation_reports_a_missing_template(data_fixture, staff):
    ctx = _ctx(staff)

    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_block_user_template(ctx, 999999, 1, "spam")
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_unblock_user_template(ctx, 999999, 1)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_approve_user_template(ctx, 999999, 1, "in_review", False, None)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        admin.admin_reject_user_template(ctx, 999999, 1, "in_review", False, None, "no")
