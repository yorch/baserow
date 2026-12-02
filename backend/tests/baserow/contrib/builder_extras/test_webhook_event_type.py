from unittest.mock import patch

from django.db import transaction

import pytest

from baserow.contrib.builder_extras.webhook_event_types import RowsEnterViewEventType
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.views.handler import ViewSubscriptionHandler
from baserow.contrib.database.webhooks.handler import WebhookHandler
from baserow.contrib.database.webhooks.registries import webhook_event_type_registry

EVENT = RowsEnterViewEventType.type


def create_webhook(data_fixture, user, table, view, include_all_events=False, **kwargs):
    handler = WebhookHandler()
    return handler.create_table_webhook(
        user=user,
        table=table,
        url="http://localhost/hook",
        include_all_events=include_all_events,
        events=[] if include_all_events else [EVENT],
        event_config=[{"event_type": EVENT, "views": [view.id]}],
        headers={},
        **kwargs,
    )


@pytest.fixture
def setup(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table, name="Name")
    view = data_fixture.create_grid_view(table=table)
    data_fixture.create_view_filter(view=view, field=field, type="equal", value="yes")
    return user, table, field, view


def test_registered():
    event_type = webhook_event_type_registry.get(EVENT)
    assert event_type.should_trigger_when_all_event_types_selected is False


@pytest.mark.django_db(transaction=True)
def test_fires_only_for_selected_view_and_not_for_all_events(data_fixture, setup):
    user, table, field, view = setup
    other_view = data_fixture.create_grid_view(table=table)
    data_fixture.create_view_filter(
        view=other_view, field=field, type="equal", value="yes"
    )
    webhook = create_webhook(data_fixture, user, table, view)
    all_events_webhook = WebhookHandler().create_table_webhook(
        user=user,
        table=table,
        url="http://localhost/all",
        include_all_events=True,
        events=[],
        headers={},
    )

    # The subscription is created for the selected view only.
    subscribed = ViewSubscriptionHandler.get_subscribed_views(webhook.events.get())
    assert [v.id for v in subscribed] == [view.id]

    with patch(
        "baserow.contrib.database.webhooks.registries.call_webhook.delay"
    ) as delay:
        with transaction.atomic():
            RowHandler().create_rows(user, table, [{field.db_column: "yes"}])
        # The all events webhook only gets the rows.created event.
        calls = {c.kwargs["webhook_id"]: c.kwargs for c in delay.call_args_list}
        assert calls[all_events_webhook.id]["event_type"] == "rows.created"
        entered = [c for c in delay.call_args_list if c.kwargs["event_type"] == EVENT]
        assert len(entered) == 1
        kwargs = entered[0].kwargs
        assert kwargs["webhook_id"] == webhook.id
        payload = kwargs["payload"]
        assert payload["view"]["id"] == view.id
        assert payload["total_count"] == 1
        assert len(payload["row_ids"]) == 1


@pytest.mark.django_db(transaction=True)
def test_existing_rows_do_not_fire_on_subscription(data_fixture, setup):
    user, table, field, view = setup
    with transaction.atomic():
        RowHandler().create_rows(user, table, [{field.db_column: "yes"}])
    with patch(
        "baserow.contrib.database.webhooks.registries.call_webhook.delay"
    ) as delay:
        create_webhook(data_fixture, user, table, view)
        assert not [c for c in delay.call_args_list if c.kwargs["event_type"] == EVENT]


@pytest.mark.django_db(transaction=True)
def test_after_update_unsubscribes_removed_views(data_fixture, setup):
    user, table, field, view = setup
    webhook = create_webhook(data_fixture, user, table, view)
    event = webhook.events.get()
    assert ViewSubscriptionHandler.get_subscribed_views(event).count() == 1

    WebhookHandler().update_table_webhook(
        user,
        webhook,
        events=[EVENT],
        event_config=[{"event_type": EVENT, "views": []}],
    )
    assert ViewSubscriptionHandler.get_subscribed_views(event).count() == 0


@pytest.mark.django_db
def test_paginate_payload_serialises_rows_and_batches(data_fixture, setup, settings):
    user, table, field, view = setup
    settings.BASEROW_WEBHOOK_ROWS_ENTER_VIEW_BATCH_SIZE = 2
    with transaction.atomic():
        rows = (
            RowHandler()
            .create_rows(user, table, [{field.db_column: "yes"} for _ in range(3)])
            .created_rows
        )
    webhook = create_webhook(data_fixture, user, table, view)
    event_type = webhook_event_type_registry.get(EVENT)

    payload = event_type.get_payload(
        "event",
        webhook,
        view=view,
        row_ids=[r.id for r in rows],
        model=table.get_model(),
    )
    first, remaining = event_type.paginate_payload(webhook, "event", payload)
    assert [r["id"] for r in first["rows"]] == [rows[0].id, rows[1].id]
    assert first["offset"] == 0
    assert first["batch_size"] == 2
    assert first["batch_id"] == 1
    assert first["fields"][:2] == ["id", "order"]
    assert remaining["row_ids"] == [rows[2].id]
    assert remaining["batch_id"] == 2

    second, remaining = event_type.paginate_payload(webhook, "event", remaining)
    assert [r["id"] for r in second["rows"]] == [rows[2].id]
    assert second["offset"] == 2
    assert remaining is None


@pytest.mark.django_db
def test_test_call_payload(data_fixture, setup):
    user, table, field, view = setup
    webhook = create_webhook(data_fixture, user, table, view, use_user_field_names=True)
    event_type = webhook_event_type_registry.get(EVENT)
    payload = event_type.get_test_call_payload(
        table, table.get_model(), "event", webhook
    )
    assert payload["event_type"] == EVENT
    assert payload["view"]["id"] == 0
    assert payload["total_count"] == 1
    assert [r["id"] for r in payload["rows"]] == [0]
    assert "Name" in payload["fields"]
    assert "row_ids" not in payload
