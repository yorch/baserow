"""
MCP tools to delete and copy automations and workflows, test a workflow and read
its run history.
"""

from baserow.contrib.automation.tools import automations, workflows
from baserow.core.mcp.groups import (
    GROUP_AUTOMATION_DELETE,
    GROUP_AUTOMATION_EDIT,
    GROUP_AUTOMATION_READ,
)
from baserow.core.mcp.registries import DomainFunctionMCPTool, mcp_tool_registry


class DeleteAutomationMcpTool(DomainFunctionMCPTool):
    type = "delete_automation"
    group = GROUP_AUTOMATION_DELETE
    title = "Delete an automation"
    destructive = True
    function = automations.delete_automation


class DeleteWorkflowMcpTool(DomainFunctionMCPTool):
    type = "delete_workflow"
    group = GROUP_AUTOMATION_DELETE
    title = "Delete a workflow"
    destructive = True
    function = workflows.delete_workflow


class DuplicateWorkflowMcpTool(DomainFunctionMCPTool):
    type = "duplicate_workflow"
    group = GROUP_AUTOMATION_EDIT
    title = "Duplicate a workflow"
    function = workflows.duplicate_workflow


class TestWorkflowMcpTool(DomainFunctionMCPTool):
    # Not a pytest class.
    __test__ = False

    type = "test_workflow"
    group = GROUP_AUTOMATION_EDIT
    title = "Test a workflow"
    destructive = True
    # A test run runs the nodes for real: they can send email and Slack messages,
    # call an AI model or write rows.
    open_world = True
    function = workflows.test_workflow


class ListWorkflowHistoryMcpTool(DomainFunctionMCPTool):
    type = "list_workflow_history"
    group = GROUP_AUTOMATION_READ
    title = "List the runs of a workflow"
    read_only = True
    function = workflows.list_workflow_history


EXTRA_TOOLS = [
    DeleteAutomationMcpTool,
    DeleteWorkflowMcpTool,
    DuplicateWorkflowMcpTool,
    TestWorkflowMcpTool,
    ListWorkflowHistoryMcpTool,
]


def register_extra_tools() -> None:
    for tool_class in EXTRA_TOOLS:
        mcp_tool_registry.register(tool_class())
