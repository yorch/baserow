"""
Date dependency tools, shared by the MCP server. A date dependency is the field rule
of a table that keeps the start and end dates of its rows in line with their duration
and the rows they depend on. The tools run the same permission checks and rule
actions as the field rules endpoints.
"""

from typing import Annotated, Any

from django.db import transaction

from pydantic import Field

from baserow.contrib.database.api.field_rules.serializers import (
    ResponseFieldRuleSerializer,
)
from baserow.contrib.database.field_rules.actions import (
    CreateFieldRuleActionType,
    DeleteFieldRuleActionType,
    UpdateFieldRuleActionType,
)
from baserow.contrib.database.field_rules.handlers import FieldRuleHandler
from baserow.contrib.database.field_rules.operations import (
    ReadFieldRuleOperationType,
    SetFieldRuleOperationType,
)
from baserow.contrib.database.field_rules.registries import field_rules_type_registry
from baserow.contrib.database.tools.tables import get_table
from baserow.core.action.registries import action_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain

from .constants import DATE_DEPENDENCY_RULE_TYPE

TableId = Annotated[int, Field(ge=1, description="The id of the table.")]
FieldId = Annotated[int, Field(ge=1)]


def _get_rule(handler: FieldRuleHandler):
    for rule in handler.get_rules():
        if rule.get_type().type == DATE_DEPENDENCY_RULE_TYPE:
            return rule
    return None


def _serialize(table, rule) -> dict[str, Any]:
    serializer = rule.get_type().get_serializer(
        rule,
        context={"table": table},
        request=False,
        base_class=ResponseFieldRuleSerializer,
    )
    return plain(serializer.data)


@tool_execution
def get_date_dependency(ctx: ToolContext, table_id: TableId) -> dict[str, Any]:
    """
    Get the date dependency of a table, or none when it has none. It reschedules the
    rows of the table: when a row's end date moves, the rows that depend on it move
    along. It names the start date, end date, duration and optional predecessors
    link row fields, and whether the rule is valid.
    """

    table = get_table(ctx, table_id, ReadFieldRuleOperationType.type)
    rule = _get_rule(FieldRuleHandler(table, ctx.user))
    return {"date_dependency": _serialize(table, rule) if rule else None}


def _validated_data(
    ctx: ToolContext, table, rule_type, values: dict[str, Any], rule=None
) -> dict[str, Any]:
    serializer_class = rule_type.get_serializer_class(request_serializer=rule is None)
    serializer = serializer_class(
        data=values, context={"table": table, "user": ctx.user}
    )
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


@tool_execution
def create_date_dependency(
    ctx: ToolContext,
    table_id: TableId,
    start_date_field_id: Annotated[
        FieldId,
        Field(description="A date field without time, where a row starts."),
    ],
    end_date_field_id: Annotated[
        FieldId,
        Field(description="Another date field without time, where a row ends."),
    ],
    duration_field_id: Annotated[
        FieldId,
        Field(description="A duration field in the 'd h' format."),
    ],
    dependency_linkrow_field_id: Annotated[
        int | None,
        Field(
            ge=1,
            description="A link row field to the same table with the predecessors of "
            "a row.",
        ),
    ] = None,
) -> dict[str, Any]:
    """
    Create the date dependency of a table, which can have only one. The rows are
    rescheduled in the background. Fails when the fields have the wrong type or when
    there is a date dependency already.
    """

    table = get_table(ctx, table_id, SetFieldRuleOperationType.type)
    rule_type = field_rules_type_registry.get(DATE_DEPENDENCY_RULE_TYPE)
    values = {
        "type": DATE_DEPENDENCY_RULE_TYPE,
        "is_active": True,
        "start_date_field_id": start_date_field_id,
        "end_date_field_id": end_date_field_id,
        "duration_field_id": duration_field_id,
        "dependency_linkrow_field_id": dependency_linkrow_field_id,
    }
    with transaction.atomic():
        data = _validated_data(ctx, table, rule_type, values)
        rule = action_type_registry.get_by_type(CreateFieldRuleActionType).do(
            ctx.user,
            table=table,
            rule_type=DATE_DEPENDENCY_RULE_TYPE,
            in_rule_data=data,
        )
    return {"date_dependency": _serialize(table, rule)}


@tool_execution
def update_date_dependency(
    ctx: ToolContext,
    table_id: TableId,
    start_date_field_id: FieldId | None = None,
    end_date_field_id: FieldId | None = None,
    duration_field_id: FieldId | None = None,
    dependency_linkrow_field_id: Annotated[
        int | None,
        Field(ge=1, description="The new predecessors link row field."),
    ] = None,
) -> dict[str, Any]:
    """
    Change the date dependency of a table. Fields that are not given keep their
    value. The rows are rescheduled in the background.
    """

    table = get_table(ctx, table_id, SetFieldRuleOperationType.type)
    rule = _get_rule(FieldRuleHandler(table, ctx.user))
    if rule is None:
        raise ToolInputError("The table has no date dependency to update.")
    given = {
        "start_date_field_id": start_date_field_id,
        "end_date_field_id": end_date_field_id,
        "duration_field_id": duration_field_id,
        "dependency_linkrow_field_id": dependency_linkrow_field_id,
    }
    given = {key: value for key, value in given.items() if value is not None}
    if not given:
        raise ToolInputError("Give at least one value to change.")
    values = {
        "start_date_field_id": rule.start_date_field_id,
        "end_date_field_id": rule.end_date_field_id,
        "duration_field_id": rule.duration_field_id,
        "dependency_linkrow_field_id": rule.dependency_linkrow_field_id,
        "is_active": True,
        **given,
        "type": DATE_DEPENDENCY_RULE_TYPE,
    }
    with transaction.atomic():
        data = _validated_data(ctx, table, rule.get_type(), values, rule=rule)
        rule = action_type_registry.get_by_type(UpdateFieldRuleActionType).do(
            ctx.user, rule=rule, in_rule_data=data
        )
    return {"date_dependency": _serialize(table, rule)}


@tool_execution
def delete_date_dependency(ctx: ToolContext, table_id: TableId) -> dict[str, Any]:
    """
    Delete the date dependency of a table. The dates of the rows stay as they are.
    """

    table = get_table(ctx, table_id, SetFieldRuleOperationType.type)
    rule = _get_rule(FieldRuleHandler(table, ctx.user))
    if rule is None:
        raise ToolInputError("The table has no date dependency to delete.")
    with transaction.atomic():
        action_type_registry.get_by_type(DeleteFieldRuleActionType).do(
            ctx.user, rule=rule
        )
    return {"deleted": True, "table_id": table_id}
