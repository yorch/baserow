from datetime import datetime, timezone

import pytest
import requests
import responses
from responses import matchers

from baserow.contrib.data_sync_types.models import JiraIssuesDataSync
from baserow.contrib.database.data_sync.exceptions import (
    DataSyncCredentialRequired,
    SyncError,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry

BASE = "https://example.atlassian.net"


def _instance(**kwargs):
    values = {
        "jira_url": BASE,
        "jira_project_key": "",
        "jira_authentication": "API_TOKEN",
        "jira_username": "me@example.com",
        "jira_api_token": "token",
    }
    values.update(kwargs)
    return JiraIssuesDataSync(**values)


def _issue(issue_id, key, **fields):
    return {
        "id": str(issue_id),
        "key": key,
        "fields": {
            "summary": f"Summary {key}",
            "description": "h1. Title\n\n* item",
            "assignee": {"displayName": "Alice"},
            "reporter": {"displayName": "Bob"},
            "labels": ["a", "b"],
            "created": "2024-01-01T10:00:00.000+0000",
            "updated": "2024-01-02T10:00:00.000+0000",
            "resolutiondate": None,
            "duedate": "2024-02-01",
            "status": {"name": "Done"},
            "project": {"name": "Project"},
            **fields,
        },
    }


def _server_info(deployment=None, version=None):
    body = {}
    if deployment:
        body["deploymentType"] = deployment
    if version:
        body["versionNumbers"] = version
    responses.add(responses.GET, f"{BASE}/rest/api/2/serverInfo", json=body)


@pytest.mark.django_db
@responses.activate
def test_jira_cloud_sync(data_fixture):
    _server_info("Cloud")
    responses.add(
        responses.POST, f"{BASE}/rest/api/2/search/approximate-count", json={"count": 2}
    )
    responses.add(
        responses.GET,
        f"{BASE}/rest/api/2/search/jql",
        json={
            "issues": [_issue(1, "P-1")],
            "nextPageToken": "abc",
            "isLast": False,
        },
        match=[matchers.query_param_matcher({}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        f"{BASE}/rest/api/2/search/jql",
        json={"issues": [_issue(2, "P-2")], "isLast": True},
        match=[
            matchers.query_param_matcher({"nextPageToken": "abc"}, strict_match=False)
        ],
    )

    data_sync_type = data_sync_type_registry.get("jira_issues")
    keys = [p.key for p in data_sync_type.get_properties(None)]
    assert keys[0] == "jira_id"
    assert len(keys) == 13

    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Jira",
        type_name="jira_issues",
        synced_properties=keys,
        jira_url=BASE,
        jira_api_token="token",
        jira_username="me@example.com",
        jira_project_key="P",
    )
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    jql_calls = [c for c in responses.calls if "search/jql" in c.request.url]
    assert (
        "project%3DP" in jql_calls[0].request.url
        or "project=P" in jql_calls[0].request.url
    )
    assert jql_calls[0].request.headers["Authorization"].startswith("Basic ")

    fields = {
        p.key: p.field
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    rows = list(data_sync.table.get_model().objects.all().order_by("id"))
    assert len(rows) == 2

    def value(row, key):
        return getattr(row, f"field_{fields[key].id}")

    assert value(rows[0], "jira_id") == "1"
    assert value(rows[0], "summary") == "Summary P-1"
    assert "# Title" in value(rows[0], "description")
    assert value(rows[0], "assignee") == "Alice"
    assert value(rows[0], "reporter") == "Bob"
    assert value(rows[0], "labels") == "a, b"
    assert value(rows[0], "created") == datetime(2024, 1, 1, 10, tzinfo=timezone.utc)
    assert value(rows[0], "resolved") is None
    assert value(rows[0], "due") == datetime(2024, 2, 1, tzinfo=timezone.utc)
    assert value(rows[0], "status") == "Done"
    assert value(rows[0], "project") == "Project"
    assert value(rows[0], "url") == f"{BASE}/browse/P-1"


@pytest.mark.django_db
@responses.activate
def test_jira_server_detection_and_paging():
    # Version >= 1000 and no deployment type means Cloud, otherwise Server.
    data_sync_type = data_sync_type_registry.get("jira_issues")
    _server_info(version=[8, 5, 0])
    assert data_sync_type._is_cloud(_instance()) is False
    responses.reset()
    _server_info(version=[1001, 0, 0])
    assert data_sync_type._is_cloud(_instance()) is True
    responses.reset()
    responses.add(responses.GET, f"{BASE}/rest/api/2/serverInfo", status=500)
    assert data_sync_type._is_cloud(_instance()) is False

    responses.reset()
    _server_info("Server")
    responses.add(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        json={
            "startAt": 0,
            "maxResults": 1,
            "total": 2,
            "issues": [_issue(1, "P-1")],
        },
        match=[matchers.query_param_matcher({"startAt": 0}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        json={
            "startAt": 1,
            "maxResults": 1,
            "total": 2,
            "issues": [_issue(2, "P-2")],
        },
        match=[matchers.query_param_matcher({"startAt": 1}, strict_match=False)],
    )
    rows = data_sync_type.get_all_rows(
        _instance(jira_authentication="PERSONAL_ACCESS_TOKEN")
    )
    assert [r["jira_id"] for r in rows] == ["1", "2"]
    search_calls = [c for c in responses.calls if "/search" in c.request.url]
    assert search_calls[0].request.headers["Authorization"] == "Bearer token"
    assert "created+IS+NOT+EMPTY" in search_calls[0].request.url
    # Only the needed Jira fields are requested.
    assert "summary" in search_calls[0].request.url


@pytest.mark.django_db
@responses.activate
def test_jira_errors():
    data_sync_type = data_sync_type_registry.get("jira_issues")
    _server_info("Server")

    responses.add(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        json={"issues": [], "total": 0, "maxResults": 100},
    )
    with pytest.raises(SyncError, match="No issues found"):
        data_sync_type.get_all_rows(_instance())

    responses.replace(responses.GET, f"{BASE}/rest/api/2/search", json=["invalid"])
    with pytest.raises(
        SyncError, match="The request to Jira did not return a valid response."
    ):
        data_sync_type.get_all_rows(_instance())

    responses.replace(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        status=400,
        json={"errorMessages": ["The JQL is invalid"], "errors": {}},
    )
    with pytest.raises(SyncError, match="The JQL is invalid"):
        data_sync_type.get_all_rows(_instance())

    responses.replace(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        body=requests.ConnectionError("down"),
    )
    with pytest.raises(SyncError, match="Error connecting to Jira"):
        data_sync_type.get_all_rows(_instance())

    responses.replace(
        responses.GET,
        f"{BASE}/rest/api/2/search",
        json={"issues": [{"fields": {}}], "total": 1, "maxResults": 100},
    )
    with pytest.raises(SyncError, match="The `id` and `key` are not found"):
        data_sync_type.get_all_rows(_instance())


@pytest.mark.django_db
def test_jira_private_address_blocked(settings):
    settings.BASEROW_DATA_SYNC_ALLOW_PRIVATE_ADDRESS = False
    data_sync_type = data_sync_type_registry.get("jira_issues")
    with pytest.raises(SyncError, match="The provided Jira URL is not allowed"):
        data_sync_type.get_all_rows(_instance(jira_url="http://localhost"))


@pytest.mark.django_db
def test_jira_secret_configuration():
    data_sync_type = data_sync_type_registry.get("jira_issues")
    assert "jira_api_token" not in data_sync_type.serializer_field_names
    assert data_sync_type.sensitive_fields == ["jira_api_token"]
    assert data_sync_type.secret_field_dependencies == {
        "jira_api_token": [
            "jira_url",
            "jira_project_key",
            "jira_authentication",
            "jira_username",
        ]
    }
    assert data_sync_type.extending_sync_requires_secrets is True


@pytest.mark.django_db
def test_jira_changing_source_or_extending_needs_token(data_fixture):
    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Jira",
        type_name="jira_issues",
        synced_properties=["jira_id", "summary"],
        jira_url=BASE,
        jira_project_key="P",
        jira_authentication="API_TOKEN",
        jira_username="me@example.com",
        jira_api_token="token",
    )

    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["jira_id", "summary"],
            jira_project_key="OTHER",
        )
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=["jira_id", "summary", "status"],
        )
