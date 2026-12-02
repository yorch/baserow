from unittest.mock import patch

import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.semantic_search import tools
from baserow.contrib.semantic_search.handler import SemanticSearchHandler
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolFailedError, ToolInputError

EXPECTED = {
    "get_semantic_search_status": (True, False, "database_read"),
    "semantic_search_rows": (True, False, "database_read"),
    "set_semantic_search": (False, True, "database_edit"),
    "reindex_semantic_search": (False, False, "database_edit"),
}


@pytest.fixture
def setup(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="Notes", primary=True)
    number = data_fixture.create_number_field(table=table, name="Count")
    return (
        user,
        ToolContext(user=user, workspace=table.database.workspace),
        table,
        (
            text,
            number,
        ),
    )


@pytest.mark.django_db
def test_tools_are_registered_with_annotations(data_fixture):
    endpoint = data_fixture.create_mcp_endpoint(allowed_tools=list(EXPECTED))
    for name, (read_only, destructive, group) in EXPECTED.items():
        tool = mcp_tool_registry.get(name)
        assert tool.group == group
        listed = async_to_sync(tool.list)(endpoint)[0]
        assert listed.annotations.readOnlyHint is read_only
        assert listed.annotations.destructiveHint is destructive
        assert listed.annotations.openWorldHint is False


@pytest.mark.django_db
def test_status_lists_only_compatible_fields(setup):
    user, ctx, table, (text, number) = setup
    with patch.object(SemanticSearchHandler, "is_available", return_value=False):
        result = tools.get_semantic_search_status(ctx, table.id)
    assert result["available"] is False
    assert [f["field_id"] for f in result["fields"]] == [text.id]
    assert result["fields"][0]["enabled"] is False


@pytest.mark.django_db
def test_tools_fail_when_semantic_search_is_unavailable(setup):
    user, ctx, table, (text, number) = setup
    with patch.object(SemanticSearchHandler, "is_available", return_value=False):
        with pytest.raises(ToolFailedError):
            tools.set_semantic_search(ctx, text.id, True)
        with pytest.raises(ToolFailedError):
            tools.semantic_search_rows(ctx, table.id, "query")
        with pytest.raises(ToolFailedError):
            tools.reindex_semantic_search(ctx, text.id)


@pytest.mark.django_db
def test_set_semantic_search_only_for_text_fields(setup):
    user, ctx, table, (text, number) = setup
    with patch.object(SemanticSearchHandler, "is_available", return_value=True):
        with pytest.raises(ToolInputError):
            tools.set_semantic_search(ctx, number.id, True)


@pytest.mark.django_db
def test_search_requires_enabled_fields(setup):
    user, ctx, table, (text, number) = setup
    with patch.object(SemanticSearchHandler, "is_available", return_value=True):
        with pytest.raises(ToolInputError):
            tools.semantic_search_rows(ctx, table.id, "query")
        with pytest.raises(ToolInputError):
            tools.semantic_search_rows(ctx, table.id, "query", field_ids=[text.id])
        with pytest.raises(ToolInputError):
            tools.reindex_semantic_search(ctx, text.id)


@pytest.mark.django_db
def test_tools_check_the_workspace(data_fixture, setup):
    user, ctx, table, (text, number) = setup
    outsider = data_fixture.create_user()
    other = ToolContext(
        user=outsider, workspace=data_fixture.create_workspace(user=outsider)
    )
    with patch.object(SemanticSearchHandler, "is_available", return_value=True):
        with pytest.raises(Exception):
            tools.set_semantic_search(other, text.id, True)
        with pytest.raises(Exception):
            tools.semantic_search_rows(other, table.id, "query")
