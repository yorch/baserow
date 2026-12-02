from typing import Any, Dict, Tuple

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.db.models import Q

from baserow.contrib.database.api.rows.serializers import (
    RowSerializer,
    get_row_serializer_class,
)
from baserow.contrib.database.api.views.serializers import ViewSerializer
from baserow.contrib.database.views.handler import ViewSubscriptionHandler
from baserow.contrib.database.views.models import GridView
from baserow.contrib.database.views.registries import view_type_registry
from baserow.contrib.database.views.signals import rows_entered_view
from baserow.contrib.database.webhooks.models import TableWebhook, TableWebhookEvent
from baserow.contrib.database.webhooks.registries import WebhookEventType


class RowsEnterViewEventType(WebhookEventType):
    """
    Called when rows newly match the filters of a view the webhook subscribed to.
    A webhook that listens to all events does not receive it, the event type must be
    selected explicitly together with the views to watch.
    """

    type = "view.rows_entered"
    signal = rows_entered_view
    should_trigger_when_all_event_types_selected = False

    def get_table_object(self, model, **kwargs):
        return model.baserow_table

    def get_filters_for_webhooks_to_call(self, view, **kwargs) -> Q:
        q = super().get_filters_for_webhooks_to_call(view=view, **kwargs)
        return q & Q(events__event_type=self.type, events__views=view)

    def get_payload(self, event_id, webhook, view, row_ids, **kwargs) -> Dict[str, Any]:
        payload = super().get_payload(event_id, webhook, **kwargs)
        payload["view"] = view_type_registry.get_serializer(
            view, ViewSerializer, context={"user": AnonymousUser()}
        ).data
        payload["row_ids"] = list(row_ids)
        payload["total_count"] = len(row_ids)
        return payload

    def get_test_call_payload(self, table, model, event_id, webhook):
        view = GridView(id=0, name="View", table=table, order=1)
        payload = self.get_payload(
            event_id=event_id,
            webhook=webhook,
            view=view,
            row_ids=[0],
            model=model,
            table=table,
        )
        row = model(id=0, order=0)
        payload.pop("row_ids")
        payload["rows"] = [self._serialize_rows(webhook, model, [row])[0]]
        payload["fields"] = self._get_field_names(webhook, model)
        return payload

    def _get_field_names(self, webhook, model) -> list[str]:
        names = ["id", "order"]
        for field_object in model.get_field_objects():
            if webhook.use_user_field_names:
                names.append(field_object["field"].name)
            else:
                names.append(field_object["name"])
        return names

    def _serialize_rows(self, webhook, model, rows):
        serializer_class = get_row_serializer_class(
            model,
            RowSerializer,
            is_response=True,
            user_field_names=webhook.use_user_field_names,
        )
        return serializer_class(rows, many=True).data

    def _paginate_payload(
        self, webhook: TableWebhook, event_id: str, payload: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], Dict[str, Any] | None]:
        row_ids = payload.pop("row_ids", None)
        if row_ids is None:  # Already serialized, e.g. a test call.
            return payload, None

        batch_size = settings.BASEROW_WEBHOOK_ROWS_ENTER_VIEW_BATCH_SIZE
        current_ids = row_ids[:batch_size]
        if len(current_ids) < payload["total_count"]:
            payload["offset"] = (payload.get("batch_id", 1) - 1) * batch_size
            payload["batch_size"] = len(current_ids)

        remaining = None
        if len(row_ids) > batch_size:
            remaining = payload.copy()
            remaining["row_ids"] = row_ids[batch_size:]

        model = webhook.table.get_model()
        rows = model.objects_and_trash.filter(id__in=current_ids).enhance_by_fields()
        payload["rows"] = self._serialize_rows(webhook, model, rows)
        payload["fields"] = self._get_field_names(webhook, model)
        return payload, remaining

    def after_update(self, webhook_event: TableWebhookEvent):
        subscribed = set(
            ViewSubscriptionHandler.get_subscribed_views(webhook_event).values_list(
                "id", flat=True
            )
        )
        selected_views = list(webhook_event.views.all())
        selected = {view.id for view in selected_views}

        new_views = [view for view in selected_views if view.id not in subscribed]
        if new_views:
            ViewSubscriptionHandler.subscribe_to_views(webhook_event, new_views)

        removed = subscribed - selected
        if removed:
            removed_views = list(
                ViewSubscriptionHandler.get_subscribed_views(webhook_event).filter(
                    id__in=removed
                )
            )
            ViewSubscriptionHandler.unsubscribe_from_views(webhook_event, removed_views)
