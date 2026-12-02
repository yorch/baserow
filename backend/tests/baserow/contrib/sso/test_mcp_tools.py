import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.sso import tools
from baserow.core.auth_provider.models import AuthProviderModel
from baserow.core.exceptions import IsNotAdminError
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

EXPECTED = {
    "admin_list_auth_providers": (True, False),
    "admin_create_auth_provider": (False, False),
    "admin_update_auth_provider": (False, True),
    "admin_delete_auth_provider": (False, True),
}


def ctx(user):
    return ToolContext(user=user, workspace=None)


@pytest.fixture
def staff(data_fixture):
    user = data_fixture.create_user(is_staff=True)
    data_fixture.create_password_provider()
    return user


@pytest.mark.django_db
def test_tools_are_registered_as_admin_tools(data_fixture):
    endpoint = data_fixture.create_mcp_endpoint(
        user=data_fixture.create_user(is_staff=True),
        workspace=None,
        allowed_tools=list(EXPECTED),
    )
    for name, (read_only, destructive) in EXPECTED.items():
        tool = mcp_tool_registry.get(name)
        assert tool.scope == "admin"
        listed = async_to_sync(tool.list)(endpoint)[0]
        assert listed.annotations.readOnlyHint is read_only
        assert listed.annotations.destructiveHint is destructive
        assert listed.annotations.openWorldHint is True


@pytest.mark.django_db
def test_create_update_list_and_delete_provider_masks_secrets(staff):
    created = tools.admin_create_auth_provider(
        ctx(staff),
        "google",
        {"name": "Google", "client_id": "the-id", "secret": "super-secret-value"},
    )
    assert created["type"] == "google"
    assert created["client_id"] == "the-id"
    assert "super-secret-value" not in str(created)
    assert created["secret"].endswith("alue")

    listed = tools.admin_list_auth_providers(ctx(staff))["auth_provider_types"]
    google = next(t for t in listed if t["type"] == "google")
    assert [p["id"] for p in google["providers"]] == [created["id"]]
    assert "super-secret-value" not in str(listed)

    updated = tools.admin_update_auth_provider(
        ctx(staff), created["id"], {"name": "Renamed"}, enabled=False
    )
    assert updated["name"] == "Renamed" and updated["enabled"] is False
    with pytest.raises(ToolInputError):
        tools.admin_update_auth_provider(ctx(staff), created["id"])

    deleted = tools.admin_delete_auth_provider(ctx(staff), created["id"])
    assert deleted == {"deleted": True, "provider_id": created["id"]}
    assert not AuthProviderModel.objects.filter(id=created["id"]).exists()


@pytest.mark.django_db
def test_create_provider_validates_the_type_and_values(staff):
    with pytest.raises(ToolInputError):
        tools.admin_create_auth_provider(ctx(staff), "nope", {})
    with pytest.raises(Exception):
        tools.admin_create_auth_provider(ctx(staff), "google", {"name": "x"})


@pytest.mark.django_db
def test_auth_provider_tools_are_staff_only(data_fixture):
    user = data_fixture.create_user()
    with pytest.raises(IsNotAdminError):
        tools.admin_list_auth_providers(ctx(user))
    with pytest.raises(IsNotAdminError):
        tools.admin_create_auth_provider(ctx(user), "google", {})
    with pytest.raises(IsNotAdminError):
        tools.admin_delete_auth_provider(ctx(user), 1)
