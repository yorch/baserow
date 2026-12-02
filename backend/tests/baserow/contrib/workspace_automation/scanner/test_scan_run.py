from datetime import timedelta

from django.db import transaction
from django.utils import timezone

import pytest
from freezegun import freeze_time

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.search.handler import SearchHandler
from baserow.contrib.workspace_automation.models import DataScan, DataScanResult
from baserow.contrib.workspace_automation.scanner.exceptions import (
    DataScanAlreadyRunning,
    DataScanInvalid,
)
from baserow.contrib.workspace_automation.scanner.handler import DataScanHandler
from baserow.core.notifications.models import Notification

IBAN = "NL91ABNA0417164300"


def make_table(data_fixture, user, workspace, rows, name="Customers", database=None):
    database = database or data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    table = data_fixture.create_database_table(database=database, name=name)
    text = data_fixture.create_text_field(table=table, name="Notes", primary=True)
    created = RowHandler().create_rows(
        user, table, [{f"field_{text.id}": value} for value in rows]
    )
    return table, text, created.created_rows


def index(table):
    SearchHandler.create_workspace_search_table_if_not_exists(
        table.database.workspace_id
    )
    SearchHandler.initialize_missing_search_data(table)
    SearchHandler.process_search_data_updates(table)
    SearchHandler.update_search_data(table)


def create_scan(user=None, **kwargs):
    values = dict(name="Scan", scan_type="pattern", pattern="\\N\\LDDAAAADDDDDDDDDD")
    values.update(kwargs)
    return DataScanHandler().create_scan(user, **values)


@pytest.fixture
def staff(data_fixture):
    return data_fixture.create_user(is_staff=True)


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_pattern_scan_finds_matches_and_keeps_first_identified(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    table, text, rows = make_table(
        data_fixture,
        staff,
        workspace,
        [f"Pay to {IBAN} please", "nothing here", "NL91ABNA041716430"],
    )
    index(table)
    scan = create_scan(staff)

    with freeze_time("2026-03-01 10:00:00"):
        assert DataScanHandler().run_scan(scan.id) == 1
    result = DataScanResult.objects.get()
    assert result.matched_value == IBAN
    assert result.row_id == rows[0].id
    assert result.field_id == text.id and result.table_id == table.id
    assert result.first_identified_on == result.last_identified_on
    first = result.first_identified_on

    scan.refresh_from_db()
    assert scan.is_running is False and scan.last_error is None
    assert scan.last_run_finished_at is not None

    # A second run doesn't duplicate the result and keeps when it was first found.
    RowHandler().create_rows(
        staff, table, [{f"field_{text.id}": f"other {IBAN.lower()}"}]
    )
    index(table)
    with freeze_time("2026-03-02 10:00:00"):
        assert DataScanHandler().run_scan(scan.id) == 1
    results = list(DataScanResult.objects.order_by("id"))
    assert len(results) == 2
    assert results[0].first_identified_on == first
    assert results[0].last_identified_on > first
    assert results[1].matched_value == IBAN.lower()


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_resolved_when_no_longer_matching(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    table, text, rows = make_table(data_fixture, staff, workspace, [IBAN])
    index(table)
    scan = create_scan(staff)
    DataScanHandler().run_scan(scan.id)
    assert DataScanResult.objects.count() == 1

    with transaction.atomic():
        RowHandler().update_rows(
            staff, table, [{"id": rows[0].id, f"field_{text.id}": "clean"}]
        )
    index(table)
    assert DataScanHandler().run_scan(scan.id) == 0
    assert DataScanResult.objects.count() == 0


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_pattern_with_punctuation_and_whole_words(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    table, _, rows = make_table(
        data_fixture,
        staff,
        workspace,
        ["ref AB-1234 ok", "ref xAB-1234 no", "AB-12345"],
    )
    index(table)
    scan = create_scan(staff, pattern="AA-DDDD")
    DataScanHandler().run_scan(scan.id)
    assert [r.row_id for r in DataScanResult.objects.all()] == [rows[0].id]
    assert DataScanResult.objects.get().matched_value == "AB-1234"

    DataScanHandler().update_scan(scan, whole_words=False)
    DataScanHandler().run_scan(scan.id)
    assert {r.row_id for r in DataScanResult.objects.all()} == {
        rows[0].id,
        rows[1].id,
        rows[2].id,
    }


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_list_of_values_whole_words_and_phrases(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    table, _, rows = make_table(
        data_fixture,
        staff,
        workspace,
        ["Patient John Doe admitted", "Johnny Doeson", "diabetes type 2", "nope"],
    )
    index(table)
    scan = create_scan(
        staff,
        scan_type="list_of_values",
        pattern=None,
        list_items=["john doe", "Diabetes"],
    )
    DataScanHandler().run_scan(scan.id)
    found = {r.row_id: r.matched_value for r in DataScanResult.objects.all()}
    assert found == {rows[0].id: "John Doe", rows[2].id: "diabetes"}

    DataScanHandler().update_scan(scan, whole_words=False, list_items=["doe"])
    DataScanHandler().run_scan(scan.id)
    found = {r.row_id: r.matched_value for r in DataScanResult.objects.all()}
    assert found == {rows[0].id: "Doe", rows[1].id: "Doe"}


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_list_table_scan_excludes_the_source_table(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    database = data_fixture.create_database_application(user=staff, workspace=workspace)
    source, source_field, _ = make_table(
        data_fixture, staff, workspace, ["secret-code", "ZX81", ""], "Source", database
    )
    other, _, rows = make_table(
        data_fixture, staff, workspace, ["has zx81 inside", "no"], "Other", database
    )
    index(source)
    index(other)

    scan = create_scan(
        staff,
        scan_type="list_table",
        pattern=None,
        source_table_id=source.id,
        source_field_id=source_field.id,
    )
    DataScanHandler().run_scan(scan.id)
    results = list(DataScanResult.objects.all())
    assert [(r.table_id, r.row_id, r.matched_value) for r in results] == [
        (other.id, rows[0].id, "zx81")
    ]

    # When the source disappears nothing is found anymore and the results go.
    source_field.delete()
    scan.refresh_from_db()
    assert scan.source_field_id is None
    DataScanHandler().run_scan(scan.id)
    assert DataScanResult.objects.count() == 0


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_trashed_content_is_excluded(data_fixture, staff):
    from baserow.contrib.database.fields.handler import FieldHandler
    from baserow.contrib.database.table.handler import TableHandler
    from baserow.core.trash.handler import TrashHandler

    workspace = data_fixture.create_workspace(user=staff)
    table, text, rows = make_table(data_fixture, staff, workspace, [IBAN, IBAN])
    extra = data_fixture.create_text_field(table=table, name="Extra")
    with transaction.atomic():
        RowHandler().update_rows(
            staff,
            table,
            [{"id": rows[0].id, f"field_{extra.id}": IBAN}],
        )
    table2, _, _ = make_table(
        data_fixture,
        staff,
        workspace,
        [IBAN],
        "Second",
        database=table.database,
    )
    index(table)
    index(table2)
    scan = create_scan(staff)
    DataScanHandler().run_scan(scan.id)
    assert DataScanResult.objects.count() == 4

    with transaction.atomic():
        RowHandler().delete_rows(staff, table, [rows[1].id])
        FieldHandler().delete_field(staff, extra)
        TableHandler().delete_table(staff, table2)
    DataScanHandler().run_scan(scan.id)
    assert [
        (r.table_id, r.row_id, r.field_id) for r in DataScanResult.objects.all()
    ] == [(table.id, rows[0].id, text.id)]

    with transaction.atomic():
        TrashHandler.trash(staff, workspace, table.database, table.database)
    DataScanHandler().run_scan(scan.id)
    assert DataScanResult.objects.count() == 0


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_workspace_selection_and_trashed_workspaces(data_fixture, staff):
    ws1 = data_fixture.create_workspace(user=staff)
    ws2 = data_fixture.create_workspace(user=staff)
    t1, _, _ = make_table(data_fixture, staff, ws1, [IBAN])
    t2, _, _ = make_table(data_fixture, staff, ws2, [IBAN])
    index(t1)
    index(t2)
    scan = create_scan(staff, scan_all_workspaces=False, workspace_ids=[ws2.id])
    DataScanHandler().run_scan(scan.id)
    assert {r.table_id for r in DataScanResult.objects.all()} == {t2.id}

    DataScanHandler().update_scan(scan, scan_all_workspaces=True)
    assert scan.workspaces.count() == 0
    ws2.trashed = True
    ws2.save()
    DataScanHandler().run_scan(scan.id)
    assert {r.table_id for r in DataScanResult.objects.all()} == {t1.id}


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_workspace_without_search_table_is_skipped(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    make_table(data_fixture, staff, workspace, [IBAN])
    scan = create_scan(staff)
    assert DataScanHandler().run_scan(scan.id) == 0
    assert DataScanResult.objects.count() == 0


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_notification_for_new_results_only(data_fixture, staff):
    inactive_staff = data_fixture.create_user(is_staff=True, is_active=False)
    regular = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=staff)
    table, _, _ = make_table(data_fixture, staff, workspace, [IBAN])
    index(table)
    scan = create_scan(staff, name="IBANs")

    DataScanHandler().run_scan(scan.id)
    notification = Notification.objects.get(type="data_scan_new_results")
    assert notification.data == {
        "scan_id": scan.id,
        "scan_name": "IBANs",
        "new_results_count": 1,
    }
    recipients = {user.id for user in notification.recipients.all()}
    assert recipients == {staff.id}
    assert inactive_staff.id not in recipients and regular.id not in recipients

    DataScanHandler().run_scan(scan.id)
    assert Notification.objects.filter(type="data_scan_new_results").count() == 1


@pytest.mark.workspace_search
@pytest.mark.django_db(transaction=True)
def test_failed_run_stores_the_traceback(data_fixture, staff, monkeypatch):
    workspace = data_fixture.create_workspace(user=staff)
    table, _, _ = make_table(data_fixture, staff, workspace, [IBAN])
    index(table)
    scan = create_scan(staff)

    def boom(self):
        raise RuntimeError("scan exploded")

    monkeypatch.setattr(
        "baserow.contrib.workspace_automation.scanner.engine.DataScanEngine.run", boom
    )
    DataScanHandler().run_scan(scan.id)
    scan.refresh_from_db()
    assert "scan exploded" in scan.last_error
    assert scan.is_running is False
    assert scan.last_run_finished_at is not None
    assert not Notification.objects.filter(type="data_scan_new_results").exists()


@pytest.mark.django_db
def test_update_deletes_results_that_cannot_belong_anymore(data_fixture, staff):
    workspace = data_fixture.create_workspace(user=staff)
    table, text, rows = make_table(data_fixture, staff, workspace, ["a", "b"])
    handler = DataScanHandler()
    now = timezone.now()

    def add_result(scan, row, value):
        return DataScanResult.objects.create(
            scan=scan,
            table=table,
            field=text,
            row_id=row.id,
            matched_value=value,
            first_identified_on=now,
            last_identified_on=now,
        )

    scan = create_scan(staff)
    add_result(scan, rows[0], "x")
    handler.update_scan(scan, name="Renamed", frequency="daily")
    assert scan.results.count() == 1
    handler.update_scan(scan, pattern="DDD")
    assert scan.results.count() == 0

    scan = create_scan(
        staff, scan_type="list_of_values", pattern=None, list_items=["Foo", "bar"]
    )
    add_result(scan, rows[0], "foo")
    add_result(scan, rows[1], "BAR")
    handler.update_scan(scan, list_items=["bar", "baz"])
    assert [r.matched_value for r in scan.results.all()] == ["BAR"]
    assert sorted(scan.list_items.values_list("value", flat=True)) == ["bar", "baz"]
    handler.update_scan(scan, scan_type="pattern", pattern="DD")
    assert scan.results.count() == 0
    assert scan.list_items.count() == 0


@pytest.mark.django_db
def test_running_scans_cannot_be_changed(data_fixture, staff):
    handler = DataScanHandler()
    scan = create_scan(staff)
    DataScan.objects.filter(id=scan.id).update(is_running=True)
    with pytest.raises(DataScanAlreadyRunning):
        handler.update_scan(scan, name="x")
    with pytest.raises(DataScanAlreadyRunning):
        handler.delete_scan(scan)
    with pytest.raises(DataScanAlreadyRunning):
        handler.trigger_scan(scan)


@pytest.mark.django_db
def test_validation(data_fixture, staff):
    handler = DataScanHandler()
    with pytest.raises(DataScanInvalid) as error:
        create_scan(staff, pattern=None)
    assert error.value.message == "Pattern is required for pattern scan type."
    with pytest.raises(DataScanInvalid):
        create_scan(staff, pattern="D" * 101)
    with pytest.raises(DataScanInvalid) as error:
        create_scan(staff, scan_type="list_of_values", list_items=[" "])
    assert error.value.message == (
        "List items are required for list of values scan type."
    )
    with pytest.raises(DataScanInvalid) as error:
        create_scan(staff, scan_type="list_table")
    assert error.value.message == (
        "Source table and field are required for list table scan type."
    )

    workspace = data_fixture.create_workspace(user=staff)
    table, text, _ = make_table(data_fixture, staff, workspace, ["a"])
    boolean = data_fixture.create_boolean_field(table=table)
    with pytest.raises(DataScanInvalid) as error:
        create_scan(
            staff,
            scan_type="list_table",
            source_table_id=table.id,
            source_field_id=boolean.id,
        )
    assert error.value.message == (
        "The specified source field type is not compatible with data scanning."
    )
    with pytest.raises(DataScanInvalid) as error:
        create_scan(
            staff,
            scan_type="list_table",
            source_table_id=table.id,
            source_field_id=99999,
        )
    assert error.value.message == "The specified source field does not exist."

    scan = create_scan(
        staff,
        scan_type="list_table",
        pattern="ignored",
        source_table_id=table.id,
        source_field_id=text.id,
    )
    assert scan.pattern is None
    structure = handler.get_workspace_structure(workspace)
    assert structure[0]["tables"][0]["fields"] == [
        {"id": text.id, "name": "Notes", "type": "text"}
    ]


@pytest.mark.django_db
def test_stale_scans_are_reset_and_due_scans_found(data_fixture, staff):
    handler = DataScanHandler()
    now = timezone.now()
    stale = create_scan(staff, name="stale")
    DataScan.objects.filter(id=stale.id).update(
        is_running=True, last_run_started_at=now - timedelta(hours=3)
    )
    fresh = create_scan(staff, name="fresh")
    DataScan.objects.filter(id=fresh.id).update(
        is_running=True, last_run_started_at=now - timedelta(minutes=30)
    )
    assert handler.reset_stale_scans(now) == 1
    stale.refresh_from_db()
    assert stale.is_running is False
    assert stale.last_error == "Scan timed out and was automatically reset"
    fresh.refresh_from_db()
    assert fresh.is_running is True

    DataScan.objects.all().delete()
    manual = create_scan(staff, name="manual")
    never = create_scan(staff, name="never", frequency="hourly")
    hourly_recent = create_scan(staff, name="hr", frequency="hourly")
    hourly_old = create_scan(staff, name="ho", frequency="hourly")
    daily = create_scan(staff, name="d", frequency="daily")
    weekly = create_scan(staff, name="w", frequency="weekly")
    for scan, delta in [
        (hourly_recent, timedelta(minutes=59)),
        (hourly_old, timedelta(minutes=61)),
        (daily, timedelta(hours=25)),
        (weekly, timedelta(days=6)),
    ]:
        DataScan.objects.filter(id=scan.id).update(last_run_started_at=now - delta)
    DataScan.objects.filter(id=manual.id).update(
        last_run_started_at=now - timedelta(days=30)
    )
    due = {scan.name for scan in handler.get_due_scans(now)}
    assert due == {"never", "ho", "d"}
    assert never.name in due


@pytest.mark.django_db
def test_check_task_resets_and_enqueues(data_fixture, staff, monkeypatch):
    from baserow.contrib.workspace_automation.scanner import tasks

    scan = create_scan(staff, frequency="hourly")
    queued = []
    monkeypatch.setattr(tasks.run_data_scan, "delay", lambda sid: queued.append(sid))
    tasks.check_data_scans_due()
    assert queued == [scan.id]
    scan.refresh_from_db()
    assert scan.is_running is True
    # It's running now, so it isn't started again.
    tasks.check_data_scans_due()
    assert queued == [scan.id]
