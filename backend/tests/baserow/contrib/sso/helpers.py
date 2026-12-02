from django.contrib.auth.hashers import make_password

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.sso.models import (
    LocalBaserowPasswordAppAuthProvider,
    LocalBaserowUserSource,
)

USER_ROWS = [
    ["admin@example.com", "Admin User", "Admin", "admin-password"],
    ["Member@Example.com", "Member User", "Member", "member-password"],
    ["other@example.com", "Other User", "", "other-password"],
]


def setup_user_source(data_fixture, rows=None, role_type="text", with_provider=True):
    """
    Creates a builder with a Local Baserow user source that reads a users table of
    the same workspace, and optionally the password provider that goes with it.
    """

    user, token = data_fixture.create_user_and_token()
    builder = data_fixture.create_builder_application(user=user)
    database = data_fixture.create_database_application(workspace=builder.workspace)
    integration = data_fixture.create_local_baserow_integration(
        user=user, application=builder
    )
    role_column = (
        ("Role", "single_select") if role_type == "single_select" else ("Role", "text")
    )
    table, fields, _ = data_fixture.build_table(
        user=user,
        database=database,
        columns=[
            ("Email", "text"),
            ("Name", "text"),
            role_column,
            ("Password", "password"),
        ],
        rows=[],
    )
    email_field, name_field, role_field, password_field = fields
    if role_type == "single_select":
        options = {
            name: data_fixture.create_select_option(field=role_field, value=name)
            for name in ("Admin", "Member", "Viewer")
        }
    for email, name, role, password in USER_ROWS if rows is None else rows:
        role_value = role
        if role_type == "single_select":
            role_value = options[role].id if role else None
        row = (
            RowHandler()
            .force_create_rows(
                user,
                table,
                [
                    {
                        f"field_{email_field.id}": email,
                        f"field_{name_field.id}": name,
                        f"field_{role_field.id}": role_value,
                    }
                ],
            )
            .created_rows[0]
        )
        # Store the hash directly, the way the password field does.
        table.get_model().objects.filter(id=row.id).update(
            **{f"field_{password_field.id}": make_password(password)}
        )

    user_source = data_fixture.create_user_source(
        LocalBaserowUserSource,
        user=user,
        application=builder,
        integration=integration,
        table=table,
        email_field=email_field,
        name_field=name_field,
        role_field=role_field,
    )
    provider = None
    if with_provider:
        provider = LocalBaserowPasswordAppAuthProvider.objects.create(
            user_source=user_source, password_field=password_field
        )

    return {
        "user": user,
        "token": token,
        "builder": builder,
        "database": database,
        "integration": integration,
        "table": table,
        "email_field": email_field,
        "name_field": name_field,
        "role_field": role_field,
        "password_field": password_field,
        "user_source": user_source,
        "provider": provider,
    }
