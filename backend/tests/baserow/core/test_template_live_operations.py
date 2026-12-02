from django.contrib.auth.models import AnonymousUser

from baserow.contrib.builder.data_sources.operations import (
    DispatchDataSourceOperationType,
)
from baserow.contrib.dashboard.data_sources.operations import (
    DispatchDashboardDataSourceOperationType,
)
from baserow.core.user_sources.operations import LoginUserSourceOperationType

LIVE_OPERATIONS = [
    DispatchDataSourceOperationType.type,
    DispatchDashboardDataSourceOperationType.type,
    LoginUserSourceOperationType.type,
]
ACTORS = ["anonymous", "signed_in", "author", "admin", "link_holder"]


def live_contexts(data_fixture, workspace):
    builder = data_fixture.create_builder_application(workspace=workspace)
    page = data_fixture.create_builder_page(builder=builder)
    dashboard = data_fixture.create_dashboard_application(workspace=workspace)
    return {
        DispatchDataSourceOperationType.type: (
            data_fixture.create_builder_local_baserow_list_rows_data_source(page=page)
        ),
        DispatchDashboardDataSourceOperationType.type: (
            data_fixture.create_dashboard_data_source(dashboard=dashboard)
        ),
        LoginUserSourceOperationType.type: (
            data_fixture.create_user_source_with_first_type(application=builder)
        ),
    }


def make_templates(data_fixture):
    author = data_fixture.create_user()
    official = data_fixture.create_template()

    public_root = data_fixture.create_user_template(user=author)
    public = data_fixture.create_user_template_revision(public_root)
    data_fixture.set_user_template_state(public_root, "public", revision=public)

    shared = data_fixture.set_user_template_state(
        data_fixture.create_user_template(user=author), "shared"
    )

    templates = {
        "official": (official.workspace, None),
        "user_public": (public.workspace, None),
        "user_private_link": (shared.workspace, shared.private_link_token),
    }
    return author, {
        name: (workspace, token, live_contexts(data_fixture, workspace))
        for name, (workspace, token) in templates.items()
    }


def make_actor(data_fixture, name, author):
    return {
        "anonymous": lambda: AnonymousUser(),
        "signed_in": lambda: data_fixture.create_user(),
        "author": lambda: author,
        "admin": lambda: data_fixture.create_user(is_staff=True),
        "link_holder": lambda: AnonymousUser(),
    }[name]()


def outcome(answer):
    return True if answer is True else type(answer).__name__
