from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test.utils import override_settings

import pytest
from rest_framework.exceptions import AuthenticationFailed

from baserow.api.exceptions import RequestBodyValidationException
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.search.handler import SearchHandler
from baserow.core.trash.handler import TrashHandler
from baserow.core.user.exceptions import UserNotFound
from baserow.core.user_sources.exceptions import UserSourceImproperlyConfigured
from baserow.core.user_sources.handler import UserSourceHandler
from baserow.core.user_sources.registries import user_source_type_registry

from .helpers import setup_user_source


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


def refresh(user_source):
    return UserSourceHandler().get_user_source(user_source.id)


@pytest.mark.django_db
def test_type_is_registered(data_fixture):
    user_source_type = user_source_type_registry.get("local_baserow")
    assert user_source_type.integration_type == "local_baserow"


@pytest.mark.django_db
def test_gen_uid_changes_with_the_identifying_configuration(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = data["user_source"]
    user_source_type = user_source.get_type()

    uid = user_source_type.gen_uid(user_source)
    assert uid == (
        f"{user_source.id}_{data['table'].id}_{data['email_field'].id}"
        f"_{data['role_field'].id}"
    )

    user_source.role_field = None
    assert user_source_type.gen_uid(user_source) != uid
    user_source.table = None
    user_source.email_field = None
    assert user_source_type.gen_uid(user_source) == f"{user_source.id}_0_0_0"


@pytest.mark.django_db
def test_is_configured(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()
    assert user_source_type.is_configured(user_source) is True

    for field in ("table", "email_field", "name_field", "integration"):
        user_source = refresh(data["user_source"])
        setattr(user_source, field, None)
        assert user_source_type.is_configured(user_source) is False, field

    # The role is optional.
    user_source = refresh(data["user_source"])
    user_source.role_field = None
    assert user_source_type.is_configured(user_source) is True


@pytest.mark.django_db
def test_is_not_configured_when_the_table_or_integration_is_trashed(data_fixture):
    data = setup_user_source(data_fixture)
    user_source_type = data["user_source"].get_type()

    TrashHandler.trash(
        data["user"], data["database"].workspace, data["database"], data["table"]
    )
    assert user_source_type.is_configured(refresh(data["user_source"])) is False
    assert list(user_source_type.list_users(refresh(data["user_source"]))) == []
    with pytest.raises(ImproperlyConfigured):
        user_source_type.get_user_model(refresh(data["user_source"]))

    TrashHandler.restore_item(
        data["user"], "table", data["table"].id, parent_trash_item_id=None
    )
    assert user_source_type.is_configured(refresh(data["user_source"])) is True

    data["integration"].trashed = True
    data["integration"].save()
    assert user_source_type.is_configured(refresh(data["user_source"])) is False


@pytest.mark.django_db
def test_get_user_by_email_and_id(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    user = user_source_type.get_user(user_source, email="member@example.COM")
    assert user.email == "Member@Example.com"
    assert user.username == "Member User"
    assert user.role == "Member"

    same = user_source_type.get_user(user_source, user_id=user.id)
    assert same.id == user.id

    with pytest.raises(UserNotFound):
        user_source_type.get_user(user_source, email="unknown@example.com")
    with pytest.raises(UserNotFound):
        user_source_type.get_user(user_source, user_id=99999)
    with pytest.raises(UserNotFound):
        user_source_type.get_user(user_source)


@pytest.mark.django_db
def test_get_user_returns_the_first_match(data_fixture):
    data = setup_user_source(
        data_fixture,
        rows=[
            ["dup@example.com", "First", "", "a"],
            ["DUP@example.com", "Second", "", "b"],
        ],
    )
    user_source = refresh(data["user_source"])

    user = user_source.get_type().get_user(user_source, email="dup@example.com")

    assert user.username == "First"


@pytest.mark.django_db
def test_default_role_without_a_role_field_or_value(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    # A row without a role value gets the role of the user source.
    user = user_source_type.get_user(user_source, email="other@example.com")
    assert user.role == "" or user.role == f"__user_source_{user_source.id}"

    user_source.role_field = None
    user = user_source_type.get_user(user_source, email="admin@example.com")
    assert user.role == f"__user_source_{user_source.id}"
    assert user_source_type.get_roles(user_source) == [
        f"__user_source_{user_source.id}"
    ]


@pytest.mark.django_db
def test_roles_of_a_text_field(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])

    assert user_source.get_type().get_roles(user_source) == ["Admin", "Member"]


@pytest.mark.django_db
def test_roles_and_users_of_a_single_select_field(data_fixture):
    data = setup_user_source(data_fixture, role_type="single_select")
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    # All the options, even the ones that aren't used.
    assert user_source_type.get_roles(user_source) == ["Admin", "Member", "Viewer"]
    user = user_source_type.get_user(user_source, email="admin@example.com")
    assert user.role == "Admin"


@pytest.mark.django_db
def test_list_users_and_search(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    users = list(user_source_type.list_users(user_source, count=10))
    assert [u.email for u in users] == [
        "admin@example.com",
        "Member@Example.com",
        "other@example.com",
    ]
    assert len(list(user_source_type.list_users(user_source, count=2))) == 2

    SearchHandler.update_search_data(data["table"])
    found = list(user_source_type.list_users(user_source, search="Member"))
    assert [u.username for u in found] == ["Member User"]


@pytest.mark.django_db
def test_list_users_unconfigured(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.table = None

    assert list(user_source.get_type().list_users(user_source)) == []
    with pytest.raises(UserNotFound):
        user_source.get_type().get_user(user_source, email="admin@example.com")


@pytest.mark.django_db
def test_users_are_not_readable_without_permissions(data_fixture):
    data = setup_user_source(data_fixture)
    stranger = data_fixture.create_user()
    integration = data["integration"]
    integration.authorized_subject_id = stranger.id
    integration.save()
    user_source = refresh(data["user_source"])

    assert list(user_source.get_type().list_users(user_source)) == []
    with pytest.raises(UserNotFound):
        user_source.get_type().get_user(user_source, email="admin@example.com")


@pytest.mark.django_db
def test_authenticate(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    user = user_source_type.authenticate(
        user_source, email="MEMBER@example.com", password="member-password"
    )
    assert user.username == "Member User"
    assert user.role == "Member"

    with pytest.raises(AuthenticationFailed) as exc:
        user_source_type.authenticate(
            user_source, email="member@example.com", password="wrong"
        )
    assert exc.value.get_codes() == "invalid_credentials"

    with pytest.raises(AuthenticationFailed):
        user_source_type.authenticate(
            user_source, email="unknown@example.com", password="member-password"
        )
    with pytest.raises(AuthenticationFailed):
        user_source_type.authenticate(
            user_source, email="member@example.com", password=""
        )


@pytest.mark.django_db
def test_authenticate_without_a_stored_password(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    model = data["table"].get_model()
    model.objects.update(**{f"field_{data['password_field'].id}": None})

    with pytest.raises(AuthenticationFailed):
        user_source.get_type().authenticate(
            user_source, email="admin@example.com", password="admin-password"
        )


@pytest.mark.django_db
def test_authenticate_requires_a_configured_password_provider(data_fixture):
    data = setup_user_source(data_fixture)
    user_source_type = data["user_source"].get_type()

    provider = data["provider"]
    provider.password_field = None
    provider.save()
    with pytest.raises(UserSourceImproperlyConfigured):
        user_source_type.authenticate(
            refresh(data["user_source"]), email="admin@example.com", password="x"
        )

    provider.delete()
    with pytest.raises(UserSourceImproperlyConfigured):
        user_source_type.authenticate(
            refresh(data["user_source"]), email="admin@example.com", password="x"
        )


@pytest.mark.django_db
def test_authenticate_unconfigured_user_source(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.table = None

    with pytest.raises(UserSourceImproperlyConfigured):
        user_source.get_type().authenticate(
            user_source, email="admin@example.com", password="admin-password"
        )


@pytest.mark.django_db
def test_create_user(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    user = user_source_type.create_user(
        user_source, "new@example.com", "New User", role="Member"
    )

    assert user.email == "new@example.com"
    assert user.username == "New User"
    assert user.role == "Member"
    assert user_source_type.get_user(user_source, email="new@example.com").id == user.id
    assert data["table"].get_model().objects.count() == 4


@pytest.mark.django_db
def test_create_user_without_a_role_field(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.role_field = None

    user = user_source.get_type().create_user(
        user_source, "new@example.com", "New User", role="Ignored"
    )

    assert user.role == f"__user_source_{user_source.id}"


@pytest.mark.django_db
def test_create_user_with_single_select_role(data_fixture):
    data = setup_user_source(data_fixture, role_type="single_select")
    user_source = refresh(data["user_source"])

    user = user_source.get_type().create_user(
        user_source, "new@example.com", "New User", role="Viewer"
    )

    assert user.role == "Viewer"


@pytest.mark.django_db
def test_create_user_fails_when_unconfigured(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.table = None

    with pytest.raises(UserSourceImproperlyConfigured):
        user_source.get_type().create_user(user_source, "new@example.com", "New")


@pytest.mark.django_db
def test_get_or_create_user(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    user, created = user_source_type.get_or_create_user(
        user_source, "admin@example.com", "Ignored"
    )
    assert created is False
    assert user.username == "Admin User"

    user, created = user_source_type.get_or_create_user(
        user_source, "fresh@example.com", "Fresh"
    )
    assert created is True
    assert user.username == "Fresh"
    assert data["table"].get_model().objects.count() == 4


@pytest.mark.django_db
def test_user_count_is_cached(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    assert (
        user_source_type.get_user_count(user_source, update_if_uncached=False).count
        is None
    )

    count = user_source_type.get_user_count(user_source)
    assert count.count == 3
    assert count.last_updated is not None
    assert cache.get(f"local_baserow_user_source_{user_source.id}_user_count")

    RowHandler().force_create_rows(
        data["user"],
        data["table"],
        [{f"field_{data['email_field'].id}": "late@example.com"}],
    )
    # The cached value is served until it's refreshed.
    assert user_source_type.get_user_count(user_source).count == 3
    assert user_source_type.get_user_count(user_source, force_recount=True).count == 4
    assert user_source_type.get_user_count(user_source).count == 4


@pytest.mark.django_db
def test_update_user_count_for_all_and_given_user_sources(data_fixture):
    first = setup_user_source(data_fixture)
    second = setup_user_source(data_fixture, rows=[["a@example.com", "A", "", "x"]])
    user_source_type = first["user_source"].get_type()

    user_source_type.update_user_count()
    assert (
        user_source_type.get_user_count(
            refresh(first["user_source"]), update_if_uncached=False
        ).count
        == 3
    )
    assert (
        user_source_type.get_user_count(
            refresh(second["user_source"]), update_if_uncached=False
        ).count
        == 1
    )

    result = user_source_type.update_user_count(
        type(first["user_source"]).objects.filter(id=second["user_source"].id)
    )
    assert result.count == 1


@pytest.mark.django_db
def test_user_count_of_an_unconfigured_user_source(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.table = None

    count = user_source.get_type().get_user_count(user_source)

    assert count.count is None
    assert count.last_updated is None


@pytest.mark.django_db
@override_settings(BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_CACHE_TTL_SECONDS=100)
def test_user_count_cache_uses_the_configured_ttl(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source.get_type().get_user_count(user_source)

    assert cache.ttl(f"local_baserow_user_source_{user_source.id}_user_count") <= 100


@pytest.mark.django_db
def test_prepare_values_validation(data_fixture):
    data = setup_user_source(data_fixture)
    user = data["user"]
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()

    def error(values, instance=None):
        with pytest.raises(RequestBodyValidationException) as exc:
            user_source_type.prepare_values(values, user, instance)
        return exc.value.detail["detail"]

    # Unknown table, and a table of another workspace answer the same.
    other_table = data_fixture.create_database_table()
    for table_id in (99999, other_table.id):
        detail = error({"table_id": table_id}, user_source)
        assert detail["table_id"][0]["code"] == "invalid_table"
        assert detail["table_id"][0]["detail"] == (
            f"The table with ID {table_id} doesn't exist"
        )

    # A table the user can read but that isn't in the workspace of the integration.
    foreign_database = data_fixture.create_database_application(user=user)
    foreign_table = data_fixture.create_database_table(
        user=user, database=foreign_database
    )
    detail = error({"table_id": foreign_table.id}, user_source)
    assert "is not related to the given workspace" in detail["table_id"][0]["detail"]

    # Fields must be in the table.
    foreign_field = data_fixture.create_text_field(table=foreign_table)
    detail = error({"email_field_id": foreign_field.id}, user_source)
    assert detail["email_field_id"][0]["detail"] == (
        f"The field with ID {foreign_field.id} is not related to the given table."
    )
    detail = error({"email_field_id": 99999}, user_source)
    assert detail["email_field_id"][0]["code"] == "invalid_field"

    # And of the right type.
    number_field = data_fixture.create_number_field(table=data["table"])
    assert (
        "email"
        in error({"email_field_id": number_field.id}, user_source)["email_field_id"][0][
            "detail"
        ]
    )
    boolean_field = data_fixture.create_boolean_field(table=data["table"])
    assert (
        "name"
        in error({"name_field_id": boolean_field.id}, user_source)["name_field_id"][0][
            "detail"
        ]
    )
    assert (
        "role"
        in error({"role_field_id": number_field.id}, user_source)["role_field_id"][0][
            "detail"
        ]
    )

    # A field needs a table.
    detail = error({"email_field_id": data["email_field"].id}, None)
    assert detail["email_field_id"][0]["code"] == "missing_table"


@pytest.mark.django_db
def test_prepare_values_accepts_the_allowed_field_types(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    table = data["table"]
    user_source_type = user_source.get_type()
    email_field = data_fixture.create_email_field(table=table)
    long_text_field = data_fixture.create_long_text_field(table=table)
    number_field = data_fixture.create_number_field(table=table)
    select_field = data_fixture.create_single_select_field(table=table)

    values = user_source_type.prepare_values(
        {
            "email_field_id": email_field.id,
            "name_field_id": number_field.id,
            "role_field_id": select_field.id,
        },
        data["user"],
        user_source,
    )
    assert values["email_field"].id == email_field.id
    assert values["name_field"].id == number_field.id
    assert values["role_field"].id == select_field.id

    values = user_source_type.prepare_values(
        {"email_field_id": long_text_field.id}, data["user"], user_source
    )
    assert values["email_field"].id == long_text_field.id


@pytest.mark.django_db
def test_changing_the_table_resets_the_fields_of_the_previous_table(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    new_table, new_fields, _ = data_fixture.build_table(
        user=data["user"],
        database=data["database"],
        columns=[("Mail", "text"), ("Name", "text")],
        rows=[],
    )

    values = user_source.get_type().prepare_values(
        {"table_id": new_table.id}, data["user"], user_source
    )
    assert values["table"].id == new_table.id
    assert values["email_field"] is None
    assert values["name_field"] is None
    assert values["role_field"] is None

    # New fields can be set in the same update.
    values = user_source.get_type().prepare_values(
        {"table_id": new_table.id, "email_field_id": new_fields[0].id},
        data["user"],
        user_source,
    )
    assert values["email_field"].id == new_fields[0].id
    assert values["name_field"] is None


@pytest.mark.django_db
def test_setting_the_same_table_keeps_the_fields(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])

    values = user_source.get_type().prepare_values(
        {"table_id": data["table"].id}, data["user"], user_source
    )

    assert "email_field" not in values


@pytest.mark.django_db
def test_clearing_values(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])

    values = user_source.get_type().prepare_values(
        {"table_id": None, "email_field_id": None, "role_field_id": None},
        data["user"],
        user_source,
    )

    assert values["table"] is None
    assert values["email_field"] is None
    assert values["role_field"] is None


@pytest.mark.django_db
def test_export_and_import_remap_the_references(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    user_source_type = user_source.get_type()
    new_application = data_fixture.create_builder_application(user=data["user"])
    new_table = data_fixture.create_database_table()
    new_email, new_name, new_role = (
        data_fixture.create_text_field(table=new_table) for _ in range(3)
    )

    exported = user_source_type.export_serialized(user_source)
    assert exported["table_id"] == data["table"].id
    assert exported["email_field_id"] == data["email_field"].id
    assert exported["name_field_id"] == data["name_field"].id
    assert exported["role_field_id"] == data["role_field"].id
    assert [p["type"] for p in exported["auth_providers"]] == ["local_baserow_password"]
    assert exported["auth_providers"][0]["password_field_id"] == (
        data["password_field"].id
    )

    new_password = data_fixture.create_text_field(table=new_table)
    id_mapping = {
        "database_tables": {data["table"].id: new_table.id},
        "database_fields": {
            data["email_field"].id: new_email.id,
            data["name_field"].id: new_name.id,
            data["role_field"].id: new_role.id,
            data["password_field"].id: new_password.id,
        },
        "integrations": {},
    }
    imported = user_source_type.import_serialized(new_application, exported, id_mapping)

    assert imported.id != user_source.id
    assert imported.uid != user_source.uid
    assert imported.table_id == new_table.id
    assert imported.email_field_id == new_email.id
    assert imported.name_field_id == new_name.id
    assert imported.role_field_id == new_role.id
    provider = imported.auth_providers.get().specific
    assert provider.password_field_id == new_password.id


@pytest.mark.django_db
def test_import_drops_references_outside_of_the_import(data_fixture):
    data = setup_user_source(data_fixture)
    user_source = refresh(data["user_source"])
    new_application = data_fixture.create_builder_application(user=data["user"])

    exported = user_source.get_type().export_serialized(user_source)
    imported = user_source.get_type().import_serialized(
        new_application,
        exported,
        {"database_tables": {}, "database_fields": {}, "integrations": {}},
    )

    assert imported.table_id is None
    assert imported.email_field_id is None
    assert imported.auth_providers.get().specific.password_field_id is None
