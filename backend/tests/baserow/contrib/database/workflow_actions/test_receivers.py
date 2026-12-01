from unittest.mock import call, patch

import pytest

from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.workflow_actions.models import (
    CoreHTTPRequestWorkflowAction,
    LocalBaserowCreateRowWorkflowAction,
    OpenUrlWorkflowAction,
)
from baserow.contrib.database.workflow_actions.telemetry import (
    DURATION_BUCKETS_MS,
    button_field_dispatch_duration,
    record_button_field_dispatched,
    record_workflow_action_dispatched,
    workflow_action_dispatch_duration,
)
from baserow.contrib.database.workflow_actions.types import DispatchOutcome
from baserow.core.services.types import DispatchResult


def _button_with_three_actions(data_fixture, user):
    database = data_fixture.create_database_application(user=user)
    table = TableHandler().create_table_and_fields(
        user=user, database=database, name="People", fields=[("Name", "text", {})]
    )
    button_field = data_fixture.create_button_field(table=table, label="Go")
    row = table.get_model().objects.create()
    create_row = data_fixture.create_database_workflow_action(
        LocalBaserowCreateRowWorkflowAction, field=button_field
    )
    service = create_row.service.specific
    service.table = table
    service.save()
    http = data_fixture.create_database_workflow_action(
        CoreHTTPRequestWorkflowAction, field=button_field
    )
    open_url = data_fixture.create_database_workflow_action(
        OpenUrlWorkflowAction, field=button_field
    )
    return table, button_field, row, [create_row, http, open_url]


TELEMETRY = "baserow.contrib.database.workflow_actions.telemetry"


@patch(f"{TELEMETRY}.button_field_dispatch_duration")
@patch(f"{TELEMETRY}.button_field_dispatch_counter")
def test_a_click_adds_to_the_click_metrics(counter, duration):
    record_button_field_dispatched(
        sender=None,
        user=None,
        field=None,
        row_id=1,
        workflow_actions=[],
        outcome=DispatchOutcome.THROTTLED,
        failed_position=None,
        duration_ms=4.5,
    )

    counter.add.assert_called_once_with(1, {"outcome": "throttled"})
    duration.record.assert_called_once_with(4.5, {"outcome": "throttled"})


class _FakeType:
    type = "http_request"


class _FakeAction:
    def get_type(self):
        return _FakeType()


@patch(f"{TELEMETRY}.workflow_action_dispatch_duration")
@patch(f"{TELEMETRY}.workflow_action_dispatch_counter")
def test_an_action_adds_to_the_action_metrics(counter, duration):
    record_workflow_action_dispatched(
        sender=None,
        workflow_action=_FakeAction(),
        dispatch_context=None,
        position=1,
        succeeded=True,
        result=DispatchResult(),
        duration_ms=10.0,
    )
    record_workflow_action_dispatched(
        sender=None,
        workflow_action=_FakeAction(),
        dispatch_context=None,
        position=2,
        succeeded=True,
        result=DispatchResult(data={"status_code": 504, "body": "", "headers": {}}),
        duration_ms=30.0,
    )
    record_workflow_action_dispatched(
        sender=None,
        workflow_action=_FakeAction(),
        dispatch_context=None,
        position=3,
        succeeded=False,
        result=None,
        duration_ms=20.0,
    )

    assert counter.add.call_args_list == [
        call(1, {"action_type": "http_request", "result": "ok"}),
        call(1, {"action_type": "http_request", "result": "error_status"}),
        call(1, {"action_type": "http_request", "result": "failed"}),
    ]
    assert duration.record.call_args_list == [
        call(10.0, {"action_type": "http_request", "result": "ok"}),
        call(30.0, {"action_type": "http_request", "result": "error_status"}),
        call(20.0, {"action_type": "http_request", "result": "failed"}),
    ]


@pytest.mark.django_db
@patch("baserow.contrib.database.workflow_actions.receivers.capture_user_event")
@patch(f"{TELEMETRY}.workflow_action_dispatch_counter")
@patch(f"{TELEMETRY}.button_field_dispatch_counter")
def test_the_metric_receivers_are_connected(
    click_counter, action_counter, mock_capture, data_fixture
):
    from baserow.contrib.database.workflow_actions.signals import (
        button_field_dispatched,
        workflow_action_dispatched,
    )

    button_field = data_fixture.create_button_field()
    button_field_dispatched.send(
        None,
        user=None,
        field=button_field,
        row_id=1,
        workflow_actions=[],
        outcome=DispatchOutcome.COMPLETED,
        failed_position=None,
        error_status_count=0,
        duration_ms=1.0,
    )
    workflow_action_dispatched.send(
        None,
        workflow_action=_FakeAction(),
        dispatch_context=None,
        position=1,
        succeeded=True,
        result=DispatchResult(),
        duration_ms=1.0,
    )

    click_counter.add.assert_called_once()
    action_counter.add.assert_called_once()


def test_both_duration_histograms_reach_past_the_slowest_action():
    # An HTTP action's timeout goes up to 120s and its watchdog allows twice
    # that, so the SDK's default 10s ceiling would put every slow endpoint in
    # the same bucket as a timeout.
    for histogram in (
        button_field_dispatch_duration,
        workflow_action_dispatch_duration,
    ):
        boundaries = histogram._explicit_bucket_boundaries_advisory
        assert boundaries == DURATION_BUCKETS_MS
        assert boundaries[-1] >= 120_000 * 2
