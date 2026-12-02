"""Delete, duplicate, trash and run tools of the applications, and the MCP quotas."""

import json

from django.core.cache import cache
from django.db import transaction
from django.test.utils import override_settings

import pytest
from asgiref.sync import async_to_sync
from mcp.shared.memory import (
    create_connected_server_and_client_session as client_session,
)

from baserow.contrib.automation.workflows.models import AutomationWorkflow
from baserow.contrib.builder.data_sources.models import DataSource
from baserow.contrib.builder.pages.models import Page
from baserow.core.mcp import BaserowMCPServer, current_key
from baserow.core.mcp.ratelimit import check_rate_limit
from baserow.core.models import Application
from baserow.core.tools.domain import domain_errors
from baserow.core.tools.errors import ToolInputError
from baserow.core.trash.handler import TrashHandler
from baserow.throttling.types import RateLimit
from tests.baserow.core.mcp.test_mcp_streamable_http import INIT, _post


def _call(endpoint, name, arguments=None):
    async def inner():
        token = current_key.set(endpoint.key)
        try:
            async with client_session(BaserowMCPServer()._mcp_server) as client:
                return await client.call_tool(name, arguments or {})
        finally:
            current_key.reset(token)

    with transaction.atomic():
        return async_to_sync(inner)()


def _ok(endpoint, name, arguments=None):
    result = _call(endpoint, name, arguments)
    assert result.isError is False, result.content[0].text
    return json.loads(result.content[0].text)


@pytest.fixture
def endpoint(data_fixture):
    return data_fixture.create_mcp_endpoint(allowed_tools=None)


@pytest.mark.django_db
def test_delete_application_tools_trash_and_restore(data_fixture, endpoint):
    user, workspace = endpoint.user, endpoint.workspace
    apps = {
        ("delete_automation", "automation_id"): (
            data_fixture.create_automation_application(user=user, workspace=workspace)
        ),
        ("delete_dashboard", "dashboard_id"): (
            data_fixture.create_dashboard_application(user=user, workspace=workspace)
        ),
        ("delete_builder", "builder_id"): (
            data_fixture.create_builder_application(user=user, workspace=workspace)
        ),
    }
    for (tool, argument), app in apps.items():
        endpoint.allowed_tools = [tool, "list_trash", "restore_from_trash"]
        endpoint.save()
        result = _ok(endpoint, tool, {argument: app.id})
        assert next(iter(result)).startswith("deleted_")
        assert not Application.objects.filter(id=app.id).exists()

        trash = _ok(endpoint, "list_trash")
        entry = next(e for e in trash["results"] if e["trash_item_id"] == app.id)
        _ok(
            endpoint,
            "restore_from_trash",
            {
                "trash_item_type": entry["trash_item_type"],
                "trash_item_id": entry["trash_item_id"],
            },
        )
        assert Application.objects.filter(id=app.id).exists()


@pytest.mark.django_db
def test_restore_from_trash_refuses_another_workspace(data_fixture, endpoint):
    other_user = data_fixture.create_user()
    other = data_fixture.create_workspace(user=other_user)
    database = data_fixture.create_database_application(workspace=other)
    TrashHandler.trash(other_user, other, database, database)
    endpoint.allowed_tools = ["restore_from_trash"]
    endpoint.save()

    result = _call(
        endpoint,
        "restore_from_trash",
        {"trash_item_type": "application", "trash_item_id": database.id},
    )

    assert result.isError is True
    assert Application.objects_and_trash.get(id=database.id).trashed is True


@pytest.mark.django_db
def test_builder_page_and_data_source_deletes(data_fixture, endpoint):
    user, workspace = endpoint.user, endpoint.workspace
    builder = data_fixture.create_builder_application(user=user, workspace=workspace)
    page = data_fixture.create_builder_page(builder=builder)
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page
    )
    endpoint.allowed_tools = ["delete_data_source", "delete_page"]
    endpoint.save()

    _ok(endpoint, "delete_data_source", {"data_source_id": data_source.id})
    assert not DataSource.objects.filter(id=data_source.id).exists()
    _ok(endpoint, "delete_page", {"page_id": page.id})
    assert not Page.objects.filter(id=page.id).exists()


@pytest.mark.django_db
def test_workflow_delete_duplicate_and_history(data_fixture, endpoint):
    user, workspace = endpoint.user, endpoint.workspace
    automation = data_fixture.create_automation_application(
        user=user, workspace=workspace
    )
    workflow = data_fixture.create_automation_workflow(
        user=user, automation=automation, name="Flow"
    )
    endpoint.allowed_tools = [
        "duplicate_workflow",
        "delete_workflow",
        "list_workflow_history",
    ]
    endpoint.save()

    history = _ok(endpoint, "list_workflow_history", {"workflow_id": workflow.id})
    assert history["results"] == []

    duplicated = _ok(endpoint, "duplicate_workflow", {"workflow_id": workflow.id})
    copy_id = next(iter(duplicated.values()))["id"]
    assert copy_id != workflow.id
    assert AutomationWorkflow.objects.filter(id=copy_id).exists()

    _ok(endpoint, "delete_workflow", {"workflow_id": copy_id})
    assert not AutomationWorkflow.objects.filter(id=copy_id).exists()


def test_domain_errors_converts_baserow_exceptions_only():
    class BaserowDomainError(Exception):
        __module__ = "baserow.fake"

    with pytest.raises(ToolInputError, match="bad thing"):
        with domain_errors():
            raise BaserowDomainError("bad thing")
    with pytest.raises(KeyError):
        with domain_errors():
            raise KeyError("x")
    with pytest.raises(AttributeError):
        with domain_errors():
            raise AttributeError("x")


@override_settings(BASEROW_MCP_RATE_LIMITS=(RateLimit.from_string("2/m"),))
def test_check_rate_limit_counts_calls_per_endpoint_and_window():
    cache.clear()
    assert check_rate_limit(1, now=1000) is None
    assert check_rate_limit(1, now=1001) is None
    retry_after = check_rate_limit(1, now=1002)
    assert retry_after is not None and 0 < retry_after <= 60
    assert check_rate_limit(2, now=1002) is None
    assert check_rate_limit(1, now=1000 + 61) is None
    cache.clear()


@override_settings(BASEROW_MCP_RATE_LIMITS=())
def test_an_empty_rate_limit_setting_disables_the_limit():
    cache.clear()
    assert all(check_rate_limit(1, now=1000) is None for _ in range(50))


@pytest.mark.django_db(transaction=True)
@override_settings(BASEROW_MCP_RATE_LIMITS=(RateLimit.from_string("1/m"),))
def test_the_endpoint_answers_429_over_the_limit(data_fixture):
    cache.clear()
    endpoint = data_fixture.create_mcp_endpoint()

    assert _post(INIT, endpoint.key).status_code == 200
    response = _post(INIT, endpoint.key)

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert response.json()["error"] == "rate_limited"
    cache.clear()
