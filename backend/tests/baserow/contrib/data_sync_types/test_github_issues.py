from datetime import datetime, timezone
from decimal import Decimal

import pytest
import responses
from responses import matchers

from baserow.contrib.data_sync_types.models import GitHubIssuesDataSync
from baserow.contrib.database.data_sync.exceptions import (
    DataSyncCredentialRequired,
    SyncError,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.contrib.database.fields.models import DateField, LongTextField, URLField
from baserow.core.registries import ImportExportConfig, application_type_registry

URL = "https://api.github.com/repos/baserow/baserow/issues"

ISSUE = {
    "number": 1,
    "title": "First",
    "body": "The body",
    "user": {"login": "alice"},
    "assignee": {"login": "bob"},
    "assignees": [{"login": "bob"}, {"login": "carol"}],
    "labels": [{"name": "bug"}, {"name": "ui"}],
    "state": "closed",
    "created_at": "2024-01-01T10:00:00Z",
    "updated_at": "2024-01-02T10:00:00Z",
    "closed_at": "2024-01-03T10:00:00Z",
    "closed_by": {"login": "alice"},
    "milestone": {"title": "v1"},
}
PULL_REQUEST = {**ISSUE, "number": 2, "pull_request": {"url": "https://x"}}


def _create(data_fixture, properties):
    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="GitHub",
        type_name="github_issues",
        synced_properties=properties,
        github_issues_owner="baserow",
        github_issues_repo="baserow",
        github_issues_api_token="secret",
    )
    return user, handler, data_sync


def _add_pages(pages, link=None):
    for index, page in enumerate(pages, start=1):
        headers = {"Link": link} if link and index == 1 else {}
        responses.add(
            responses.GET,
            URL,
            json=page,
            headers=headers,
            match=[
                matchers.query_param_matcher(
                    {"page": index, "per_page": 50, "state": "all"}
                )
            ],
        )
    responses.add(
        responses.GET,
        URL,
        json=[],
        match=[
            matchers.query_param_matcher(
                {"page": len(pages) + 1, "per_page": 50, "state": "all"}
            )
        ],
    )


@pytest.mark.django_db
def test_github_changing_source_or_extending_needs_token(data_fixture):
    user, handler, data_sync = _create(data_fixture, ["id"])

    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id"],
            github_issues_owner="other",
        )
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id"],
            github_issues_repo="other",
        )
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id", "title"],
        )

    updated = handler.update_data_sync_table(
        user=user,
        data_sync=data_sync,
        synced_properties=["id", "title"],
        github_issues_api_token="new-token",
    )
    assert updated.github_issues_api_token == "new-token"


@pytest.mark.django_db
@responses.activate
def test_github_issues_properties_and_sync(data_fixture):
    _add_pages(
        [[ISSUE, PULL_REQUEST], [{**ISSUE, "number": 3, "body": None}]],
        link='<https://api.github.com/x?page=2>; rel="next", '
        '<https://api.github.com/x?page=2>; rel="last"',
    )
    data_sync_type = data_sync_type_registry.get("github_issues")
    properties = data_sync_type.get_properties(None)
    keys = [p.key for p in properties]
    assert keys[0] == "id"
    assert properties[0].unique_primary
    assert all(p.immutable_properties for p in properties)
    assert len(keys) == 14

    user, handler, data_sync = _create(data_fixture, keys)
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    # The authorization headers are sent.
    request = responses.calls[0].request
    assert request.headers["Authorization"] == "Bearer secret"
    assert request.headers["X-GitHub-Api-Version"] == "2022-11-28"

    fields = {
        p.key: p.field
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    assert isinstance(fields["body"].specific, LongTextField)
    assert fields["body"].specific.long_text_enable_rich_text is True
    assert isinstance(fields["created_at"].specific, DateField)
    assert isinstance(fields["url"].specific, URLField)

    model = data_sync.table.get_model()
    rows = list(model.objects.all().order_by("id"))
    # The pull request is left out.
    assert len(rows) == 2

    def value(row, key):
        return getattr(row, f"field_{fields[key].id}")

    assert value(rows[0], "id") == Decimal("1")
    assert value(rows[0], "title") == "First"
    assert value(rows[0], "body") == "The body"
    assert value(rows[0], "user") == "alice"
    assert value(rows[0], "assignee") == "bob"
    assert value(rows[0], "assignees") == "bob, carol"
    assert value(rows[0], "labels") == "bug, ui"
    assert value(rows[0], "created_at") == datetime(
        2024, 1, 1, 10, 0, tzinfo=timezone.utc
    )
    assert value(rows[0], "closed_by") == "alice"
    assert value(rows[0], "milestone") == "v1"
    assert value(rows[0], "url") == "https://github.com/baserow/baserow/issues/1"
    assert value(rows[1], "body") == ""
    assert value(rows[1], "closed_by") == "alice"


@pytest.mark.django_db
@responses.activate
def test_github_issues_error_messages(data_fixture):
    user, handler, data_sync = _create(data_fixture, ["id"])
    data_sync_type = data_sync_type_registry.get("github_issues")
    instance = GitHubIssuesDataSync(
        github_issues_owner="baserow",
        github_issues_repo="baserow",
        github_issues_api_token="t",
    )

    responses.add(responses.GET, URL, status=401, json={"message": "Bad credentials"})
    with pytest.raises(SyncError, match="Bad credentials"):
        data_sync_type.get_all_rows(instance)

    responses.replace(responses.GET, URL, status=500, body="oops")
    with pytest.raises(
        SyncError, match="The request to GitHub did not return an OK response."
    ):
        data_sync_type.get_all_rows(instance)

    import requests

    responses.replace(responses.GET, URL, body=requests.ConnectionError("boom"))
    with pytest.raises(SyncError, match="Error fetching GitHub Issues: boom"):
        data_sync_type.get_all_rows(instance)


@pytest.mark.django_db
def test_github_issues_token_is_not_exposed_or_exported(data_fixture):
    user, handler, data_sync = _create(data_fixture, ["id"])
    data_sync_type = data_sync_type_registry.get("github_issues")
    assert "github_issues_api_token" not in data_sync_type.serializer_field_names
    assert data_sync_type.sensitive_fields == ["github_issues_api_token"]

    exported = data_sync_type.export_serialized(
        data_sync.specific, ImportExportConfig(include_permission_data=False)
    )
    assert exported["github_issues_api_token"] is None
    assert exported["github_issues_owner"] == "baserow"

    template_export = data_sync_type.export_serialized(
        data_sync.specific,
        ImportExportConfig(
            include_permission_data=False,
            exclude_sensitive_data=False,
            is_user_template=True,
        ),
    )
    assert template_export["github_issues_owner"] == ""
    assert template_export["github_issues_api_token"] == ""


@pytest.mark.django_db
def test_github_issues_registered():
    assert application_type_registry is not None
    assert (
        data_sync_type_registry.get("github_issues").model_class is GitHubIssuesDataSync
    )
