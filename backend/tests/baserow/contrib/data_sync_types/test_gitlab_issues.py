from datetime import datetime, timezone
from decimal import Decimal

from django.test.utils import override_settings

import pytest
import requests
import responses
from responses import matchers

from baserow.contrib.data_sync_types.models import GitLabIssuesDataSync
from baserow.contrib.database.data_sync.exceptions import (
    DataSyncCredentialRequired,
    SyncError,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.core.registries import ImportExportConfig

URL = "https://gitlab.com/api/v4/projects/123/issues"

ISSUE = {
    "id": 1001,
    "iid": 1,
    "project_id": 123,
    "title": "Title",
    "description": "Description",
    "state": "closed",
    "created_at": "2024-01-01T10:00:00.000Z",
    "updated_at": "2024-01-02T10:00:00.000Z",
    "closed_at": "2024-01-03T10:00:00.000Z",
    "closed_by": {"name": "Closer"},
    "labels": ["bug", "ui"],
    "assignees": [{"name": "A"}, {"name": "B"}],
    "author": {"name": "Author"},
    "upvotes": 3,
    "downvotes": 1,
    "due_date": "2024-02-01",
    "milestone": {"title": "M1"},
    "web_url": "https://gitlab.com/g/p/-/issues/1",
}


def _create(data_fixture, properties, **kwargs):
    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="GitLab",
        type_name="gitlab_issues",
        synced_properties=properties,
        gitlab_url=kwargs.get("gitlab_url", "https://gitlab.com"),
        gitlab_project_id="123",
        gitlab_access_token="token",
    )
    return user, handler, data_sync


def _page(page, body, total_pages=None):
    responses.add(
        responses.GET,
        URL,
        json=body,
        headers={"X-TOTAL-PAGES": str(total_pages)} if total_pages else {},
        match=[
            matchers.query_param_matcher({"page": page, "per_page": 50, "state": "all"})
        ],
    )


@pytest.mark.django_db
@responses.activate
def test_gitlab_issues_sync(data_fixture):
    _page(1, [ISSUE], total_pages=2)
    _page(
        2,
        [{**ISSUE, "id": 1002, "iid": 2, "closed_by": None, "upvotes": None}],
        total_pages=2,
    )
    _page(3, [])

    data_sync_type = data_sync_type_registry.get("gitlab_issues")
    properties = data_sync_type.get_properties(None)
    assert [p.key for p in properties][:3] == ["id", "iid", "project_id"]
    assert properties[0].unique_primary
    assert len(properties) == 18

    user, handler, data_sync = _create(data_fixture, [p.key for p in properties])
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None
    assert responses.calls[0].request.headers["PRIVATE-TOKEN"] == "token"

    fields = {
        p.key: p.field
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    rows = list(data_sync.table.get_model().objects.all().order_by("id"))
    assert len(rows) == 2

    def value(row, key):
        return getattr(row, f"field_{fields[key].id}")

    assert value(rows[0], "id") == Decimal("1001")
    assert value(rows[0], "iid") == Decimal("1")
    assert value(rows[0], "closed_by") == "Closer"
    assert value(rows[0], "labels") == "bug, ui"
    assert value(rows[0], "assignees") == "A, B"
    assert value(rows[0], "author") == "Author"
    assert value(rows[0], "upvotes") == Decimal("3")
    assert value(rows[0], "due_date") == datetime(2024, 2, 1, tzinfo=timezone.utc)
    assert value(rows[0], "milestone") == "M1"
    assert value(rows[0], "url") == "https://gitlab.com/g/p/-/issues/1"
    assert value(rows[1], "closed_by") == ""
    assert value(rows[1], "upvotes") is None


@pytest.mark.django_db
@responses.activate
def test_gitlab_issues_errors():
    data_sync_type = data_sync_type_registry.get("gitlab_issues")
    instance = GitLabIssuesDataSync(
        gitlab_url="https://gitlab.com",
        gitlab_project_id="123",
        gitlab_access_token="t",
    )

    responses.add(responses.GET, URL, status=401, json={"message": "401 Unauthorized"})
    with pytest.raises(SyncError, match="401 Unauthorized"):
        data_sync_type.get_all_rows(instance)

    responses.replace(responses.GET, URL, status=500, body="nope")
    with pytest.raises(
        SyncError, match="The request to GitLab did not return an OK response."
    ):
        data_sync_type.get_all_rows(instance)

    responses.replace(responses.GET, URL, body=requests.ConnectionError("down"))
    with pytest.raises(SyncError, match="Error fetching GitLab Issues: down"):
        data_sync_type.get_all_rows(instance)


@pytest.mark.django_db
@override_settings(BASEROW_DATA_SYNC_ALLOW_PRIVATE_ADDRESS=False)
def test_gitlab_issues_private_address_blocked():
    data_sync_type = data_sync_type_registry.get("gitlab_issues")
    instance = GitLabIssuesDataSync(
        gitlab_url="http://localhost",
        gitlab_project_id="123",
        gitlab_access_token="t",
    )
    with pytest.raises(SyncError, match="The provided GitLab URL is not allowed"):
        data_sync_type.get_all_rows(instance)


@pytest.mark.django_db
def test_gitlab_token_secret_handling(data_fixture):
    user, handler, data_sync = _create(data_fixture, ["id"])
    data_sync_type = data_sync_type_registry.get("gitlab_issues")
    assert "gitlab_access_token" not in data_sync_type.serializer_field_names

    exported = data_sync_type.export_serialized(
        data_sync.specific, ImportExportConfig(include_permission_data=False)
    )
    assert exported["gitlab_access_token"] is None

    # Changing the URL or the project requires the token to be provided again.
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id"],
            gitlab_url="https://other.example.com",
        )
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id"],
            gitlab_project_id="2",
        )

    # Syncing more properties requires the token to be provided again too.
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["id", "title"],
        )
