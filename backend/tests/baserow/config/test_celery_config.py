from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction

import pytest
from celery import signals

from baserow.config.celery import app, recover_from_open_db_transaction


@pytest.mark.django_db
def test_celery_task_time_limits_are_configured():
    """
    Verify that Celery task time limits are correctly configured.

    Using the wrong names (e.g. without 'TASK_') causes the settings to be
    silently ignored.
    """

    # Both values would be None if the settings were not configured correctly
    assert app.conf.task_soft_time_limit > 0
    assert app.conf.task_time_limit > app.conf.task_soft_time_limit


class FakeTask:
    name = "baserow.example.leaky_task"

    def __init__(self, is_eager=False):
        self.request = SimpleNamespace(
            is_eager=is_eager, delivery_info={"routing_key": "export"}
        )


def _send_task_postrun(task):
    signals.task_postrun.send(sender=task, task_id="task-1", task=task, state="SUCCESS")


def _leak_atomic_block():
    """
    Enter an atomic block and never exit it, like a task that loses track of its
    transaction.
    """

    transaction.atomic().__enter__()


@pytest.mark.django_db(transaction=True)
@patch("baserow.core.telemetry.celery.task_open_transaction_counter")
def test_task_left_in_open_transaction_does_not_break_next_task(
    mock_counter, data_fixture
):
    _leak_atomic_block()
    data_fixture.create_user(email="uncommitted@example.com")

    _send_task_postrun(FakeTask())

    # The next task can use the database, and the leaked transaction was rolled
    # back instead of committed.
    assert not get_user_model().objects.filter(email="uncommitted@example.com").exists()
    assert not connection.in_atomic_block
    assert not connection.closed_in_transaction

    mock_counter.add.assert_called_once_with(
        1, {"task_name": "baserow.example.leaky_task", "queue": "export"}
    )


@pytest.mark.django_db(transaction=True)
@patch("baserow.core.telemetry.celery.task_open_transaction_counter")
def test_task_left_with_autocommit_off_is_reported(mock_counter):
    connection.set_autocommit(False)
    with connection.cursor() as cursor:
        cursor.execute("CREATE TABLE uncommitted_table (id integer)")

    _send_task_postrun(FakeTask())

    assert "uncommitted_table" not in connection.introspection.table_names()
    assert connection.get_autocommit()
    mock_counter.add.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_task_connection_closed_in_open_transaction_is_recovered():
    _leak_atomic_block()
    # Another receiver, such as Celery's Django fixup, may already have closed the
    # connection, leaving it flagged as closed in a transaction.
    connection.close()
    assert connection.closed_in_transaction

    _send_task_postrun(FakeTask())

    assert get_user_model().objects.count() == 0


@pytest.mark.django_db(transaction=True)
@patch("baserow.core.telemetry.celery.task_open_transaction_counter")
def test_task_without_open_transaction_is_not_reported(mock_counter):
    with transaction.atomic():
        pass
    # A closed connection keeps the autocommit flag of its last session until it
    # reconnects, which doesn't mean a transaction is open.
    connection.set_autocommit(False)
    connection.close()

    recover_from_open_db_transaction(sender=FakeTask(is_eager=False))

    mock_counter.add.assert_not_called()


@pytest.mark.django_db
@patch("baserow.core.telemetry.celery.task_open_transaction_counter")
def test_eager_task_keeps_callers_transaction(mock_counter):
    # Eager tasks run inside the caller's transaction, like the test's own.
    assert connection.in_atomic_block

    recover_from_open_db_transaction(sender=FakeTask(is_eager=True))

    assert connection.in_atomic_block
    mock_counter.add.assert_not_called()
