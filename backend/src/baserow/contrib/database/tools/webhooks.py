"""
Table webhook tools shared by the clients that act for a user. They mirror the REST
endpoints and their permission checks. The values of custom headers can hold secrets,
so they are never returned: only the header names.
"""

from typing import Annotated, Any, Literal

from django.db import transaction

from pydantic import Field

from baserow.contrib.database.table.models import Table
from baserow.contrib.database.tools.tables import get_table
from baserow.contrib.database.webhooks.actions import (
    CreateWebhookActionType,
    DeleteWebhookActionType,
    UpdateWebhookActionType,
)
from baserow.contrib.database.webhooks.exceptions import (
    TableWebhookDoesNotExist,
    TableWebhookMaxAllowedCountExceeded,
)
from baserow.contrib.database.webhooks.handler import WebhookHandler
from baserow.contrib.database.webhooks.models import TableWebhook
from baserow.contrib.database.webhooks.operations import (
    CreateWebhookOperationType,
    ReadWebhookOperationType,
)
from baserow.contrib.database.webhooks.registries import webhook_event_type_registry
from baserow.core.action.registries import action_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain, translate_errors

TableId = Annotated[int, Field(ge=1, description="The id of the table.")]
WebhookId = Annotated[int, Field(ge=1, description="The id of the webhook.")]
HttpMethod = Literal["POST", "GET", "PUT", "PATCH", "DELETE"]
Url = Annotated[str, Field(min_length=1, max_length=2000)]

WEBHOOK_ERRORS = {
    TableWebhookDoesNotExist: "The webhook doesn't exist.",
    TableWebhookMaxAllowedCountExceeded: "The table has too many webhooks.",
}


def _serialize_webhook(webhook: TableWebhook) -> dict[str, Any]:
    events = list(webhook.events.all())
    return {
        "id": webhook.id,
        "table_id": webhook.table_id,
        "name": webhook.name,
        "url": webhook.url,
        "request_method": webhook.request_method,
        "active": webhook.active,
        "use_user_field_names": webhook.use_user_field_names,
        "include_all_events": webhook.include_all_events,
        "events": [event.event_type for event in events],
        "header_names": sorted(h.name for h in webhook.headers.all()),
        "failed_triggers": webhook.failed_triggers,
        "created_on": webhook.created_on,
    }


def _get_webhook(ctx: ToolContext, webhook_id: int, **kwargs) -> TableWebhook:
    webhook = WebhookHandler().get_table_webhook(
        ctx.user,
        webhook_id,
        base_queryset=TableWebhook.objects.filter(
            table__database__workspace=ctx.workspace
        ).select_for_update(of=("self",))
        if kwargs.get("lock")
        else TableWebhook.objects.filter(table__database__workspace=ctx.workspace),
    )
    return webhook


def _check_events(events: list[str] | None) -> None:
    valid = webhook_event_type_registry.get_types()
    unknown = sorted(set(events or []) - set(valid))
    if unknown:
        raise ToolInputError(
            f"Unknown events: {', '.join(unknown)}. Valid events: {', '.join(valid)}."
        )


@tool_execution
def list_webhooks(ctx: ToolContext, table_id: TableId) -> list[dict[str, Any]]:
    """List the webhooks of a table. Header values are never returned."""

    table = get_table(ctx, table_id, ReadWebhookOperationType.type)
    webhooks = WebhookHandler().get_all_table_webhooks(ctx.user, table)
    return plain(
        [_serialize_webhook(w) for w in webhooks.prefetch_related("events", "headers")]
    )


@tool_execution
def create_webhook(
    ctx: ToolContext,
    table_id: TableId,
    name: Annotated[str, Field(min_length=1, max_length=255)],
    url: Url,
    request_method: HttpMethod = "POST",
    include_all_events: bool = True,
    events: Annotated[
        list[str] | None,
        Field(description="The event types, used when include_all_events is false."),
    ] = None,
    headers: Annotated[
        dict[str, str] | None,
        Field(description="Extra headers to send. They can't be read back."),
    ] = None,
    use_user_field_names: bool = True,
) -> dict[str, Any]:
    """Create a webhook that calls a URL when something changes in a table."""

    table: Table = get_table(ctx, table_id, CreateWebhookOperationType.type)
    with translate_errors(WEBHOOK_ERRORS):
        _check_events(events)
        with transaction.atomic():
            webhook = action_type_registry.get_by_type(CreateWebhookActionType).do(
                ctx.user,
                table,
                name=name,
                url=url,
                request_method=request_method,
                include_all_events=include_all_events,
                events=events,
                headers=headers or {},
                use_user_field_names=use_user_field_names,
            )
    return plain(_serialize_webhook(webhook))


@tool_execution
def update_webhook(
    ctx: ToolContext,
    webhook_id: WebhookId,
    name: Annotated[str | None, Field(min_length=1, max_length=255)] = None,
    url: Annotated[str | None, Field(min_length=1, max_length=2000)] = None,
    request_method: HttpMethod | None = None,
    active: bool | None = None,
    include_all_events: bool | None = None,
    events: list[str] | None = None,
    headers: Annotated[
        dict[str, str] | None,
        Field(description="Replaces all extra headers. They can't be read back."),
    ] = None,
    use_user_field_names: bool | None = None,
) -> dict[str, Any]:
    """Change a webhook. Only the values you pass change."""

    values = {
        key: value
        for key, value in {
            "name": name,
            "url": url,
            "request_method": request_method,
            "active": active,
            "include_all_events": include_all_events,
            "events": events,
            "headers": headers,
            "use_user_field_names": use_user_field_names,
        }.items()
        if value is not None
    }
    with translate_errors(WEBHOOK_ERRORS):
        _check_events(events)
        with transaction.atomic():
            webhook = _get_webhook(ctx, webhook_id, lock=True)
            webhook = action_type_registry.get_by_type(UpdateWebhookActionType).do(
                ctx.user, webhook, **values
            )
    return plain(_serialize_webhook(webhook))


@tool_execution
def delete_webhook(ctx: ToolContext, webhook_id: WebhookId) -> dict[str, Any]:
    """Permanently delete a webhook."""

    with translate_errors(WEBHOOK_ERRORS):
        with transaction.atomic():
            webhook = _get_webhook(ctx, webhook_id, lock=True)
            action_type_registry.get_by_type(DeleteWebhookActionType).do(
                ctx.user, webhook
            )
    return {"deleted": True, "webhook_id": webhook_id}
