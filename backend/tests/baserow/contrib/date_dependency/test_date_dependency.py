from datetime import date, timedelta
from unittest.mock import patch

from django.shortcuts import reverse
from django.test.utils import override_settings

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_409_CONFLICT,
)

from baserow.contrib.database.field_rules.exceptions import FieldRuleAlreadyExistsError
from baserow.contrib.database.field_rules.handlers import FieldRuleHandler
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.date_dependency.models import DateDependency
from baserow.contrib.date_dependency.recalculate import recalculate_table
from baserow.contrib.date_dependency.tasks import date_dependency_recalculate_rows
from baserow.core.registries import ImportExportConfig

DAY = timedelta(days=1)


class Setup:
    def __init__(self, data_fixture, with_link=True, **rule_kwargs):
        self.user, self.token = data_fixture.create_user_and_token()
        self.table = data_fixture.create_database_table(user=self.user)
        self.start = data_fixture.create_date_field(
            table=self.table, name="Start", primary=True
        )
        self.end = data_fixture.create_date_field(table=self.table, name="End")
        self.duration = data_fixture.create_duration_field(
            table=self.table, name="Duration", duration_format="d h"
        )
        self.link = None
        if with_link:
            self.link = FieldHandler().create_field(
                self.user,
                self.table,
                "link_row",
                name="Parents",
                link_row_table=self.table,
                has_related_field=False,
            )
        self.rule = FieldRuleHandler(self.table, self.user).create_rule(
            "date_dependency",
            {
                "start_date_field_id": self.start.id,
                "end_date_field_id": self.end.id,
                "duration_field_id": self.duration.id,
                "dependency_linkrow_field_id": self.link.id if self.link else None,
                **rule_kwargs,
            },
        )
        self.handler = RowHandler()

    def key(self, name):
        return getattr(self, name).db_column

    def create(self, start=None, end=None, days=None, parents=None):
        values = {}
        if start is not None:
            values[self.key("start")] = date(2026, 3, start)
        if end is not None:
            values[self.key("end")] = date(2026, 3, end)
        if days is not None:
            values[self.key("duration")] = DAY * days
        if parents is not None:
            values[self.key("link")] = parents
        return self.handler.create_row(self.user, self.table, values)

    def update(self, row, **values):
        converted = {}
        for name, value in values.items():
            if name in ("start", "end"):
                value = date(2026, 3, value) if isinstance(value, int) else value
            elif name == "duration":
                value = DAY * value if isinstance(value, int) else value
            converted[self.key(name)] = value
        self.handler.update_rows(self.user, self.table, [{"id": row.id, **converted}])
        return self.get(row.id)

    def get(self, row_id):
        return self.table.get_model().objects.get(id=row_id)

    def dates(self, row_or_id):
        row = row_or_id if hasattr(row_or_id, "id") else self.get(row_or_id)
        row = self.get(row.id)
        return (
            getattr(row, self.key("start")),
            getattr(row, self.key("end")),
            getattr(row, self.key("duration")),
        )


def march(day):
    return date(2026, 3, day)


@pytest.mark.django_db
def test_create_rows_derives_values(data_fixture):
    s = Setup(data_fixture)
    row = s.create(start=1, days=3)
    assert s.dates(row) == (march(1), march(3), DAY * 3)
    row = s.create(start=1, end=5)
    assert s.dates(row) == (march(1), march(5), DAY * 5)
    row = s.create(end=10, days=2)
    assert s.dates(row) == (march(9), march(10), DAY * 2)
    # nothing to derive from a single value
    row = s.create(start=4)
    assert s.dates(row) == (march(4), None, None)
    assert getattr(s.get(row.id), "field_rules_are_valid") is False


@pytest.mark.django_db
def test_row_validity_flag(data_fixture):
    s = Setup(data_fixture)
    row = s.create(start=1, end=3)
    assert s.get(row.id).field_rules_are_valid is True
    # three explicit but inconsistent values are accepted, but flagged invalid
    row = s.create(start=1, end=3, days=7)
    assert s.dates(row) == (march(1), march(3), DAY * 7)
    assert s.get(row.id).field_rules_are_valid is False


@pytest.mark.django_db
def test_update_rows_derives_values(data_fixture):
    s = Setup(data_fixture)
    row = s.create(start=1, end=5)
    s.update(row, start=3)
    assert s.dates(row) == (march(3), march(7), DAY * 5)
    s.update(row, end=10)
    assert s.dates(row) == (march(3), march(10), DAY * 8)
    s.update(row, duration=2)
    assert s.dates(row) == (march(3), march(4), DAY * 2)
    # a duration below a day is coerced to zero and flagged
    s.update(row, duration=timedelta(hours=3))
    assert s.dates(row) == (march(3), march(4), timedelta(0))
    assert s.get(row.id).field_rules_are_valid is False
    s.update(row, start=None)
    assert s.dates(row)[0] is None


@pytest.mark.django_db
def test_update_rows_end_before_start_shifts_the_start(data_fixture):
    s = Setup(data_fixture)
    row = s.create(start=10, end=14)
    s.update(row, end=5)
    assert s.dates(row) == (march(1), march(5), DAY * 5)


@pytest.mark.django_db
def test_inactive_rule_is_ignored(data_fixture):
    s = Setup(data_fixture)
    FieldRuleHandler(s.table, s.user).disable_rule(s.rule)
    row = s.create(start=1, days=3)
    assert s.dates(row) == (march(1), None, DAY * 3)


@pytest.mark.django_db
def test_successors_are_rescheduled(data_fixture):
    s = Setup(data_fixture)
    first = s.create(start=1, end=3)
    second = s.create(start=4, end=5, parents=[first.id])
    third = s.create(start=6, end=8, parents=[second.id])

    s.update(first, end=7)
    assert s.dates(first) == (march(1), march(7), DAY * 7)
    assert s.dates(second) == (march(8), march(9), DAY * 2)
    assert s.dates(third) == (march(10), march(12), DAY * 3)


@pytest.mark.django_db
def test_predecessors_are_rescheduled(data_fixture):
    s = Setup(data_fixture)
    first = s.create(start=10, end=12)
    second = s.create(start=13, end=14, parents=[first.id])

    s.update(second, start=11, end=12)
    assert s.dates(second) == (march(11), march(12), DAY * 2)
    assert s.dates(first) == (march(8), march(10), DAY * 3)


@pytest.mark.django_db
def test_setting_the_parents_reschedules_the_parent(data_fixture):
    s = Setup(data_fixture)
    parent = s.create(start=10, end=12)
    child = s.create(start=8, end=9)
    s.update(child, **{"link": [parent.id]})
    assert s.dates(child) == (march(8), march(9), DAY * 2)
    assert s.dates(parent) == (march(5), march(7), DAY * 3)


@pytest.mark.django_db
def test_bulk_update_never_changes_a_row_twice(data_fixture):
    s = Setup(data_fixture)
    first = s.create(start=1, end=3)
    second = s.create(start=4, end=5, parents=[first.id])
    third = s.create(start=1, end=2)

    s.handler.update_rows(
        s.user,
        s.table,
        [
            {"id": first.id, s.key("end"): march(7)},
            {"id": second.id, s.key("start"): march(20)},
            {"id": third.id, s.key("end"): march(4)},
        ],
    )
    # the second row is part of the request, its own value wins
    assert s.dates(second) == (march(20), march(21), DAY * 2)
    assert s.dates(first)[1] == march(7)
    assert s.dates(third) == (march(1), march(4), DAY * 4)


@pytest.mark.django_db
def test_trashed_rows_are_not_part_of_the_graph(data_fixture):
    s = Setup(data_fixture)
    first = s.create(start=1, end=3)
    second = s.create(start=4, end=5, parents=[first.id])
    s.table.get_model().objects.filter(id=second.id).update(trashed=True)
    s.update(first, end=9)
    assert s.dates(first)[1] == march(9)


@pytest.mark.django_db
def test_cycles_are_tolerated(data_fixture):
    s = Setup(data_fixture)
    first = s.create(start=1, end=3)
    second = s.create(start=4, end=5, parents=[first.id])
    s.update(first, **{"link": [second.id]})
    s.update(first, end=9)
    assert s.dates(first)[1] == march(9)


@pytest.mark.django_db
def test_rule_without_a_link_row_field(data_fixture):
    s = Setup(data_fixture, with_link=False)
    row = s.create(start=1, end=3)
    s.update(row, end=6)
    assert s.dates(row) == (march(1), march(6), DAY * 6)


@pytest.mark.django_db
def test_only_one_rule_per_table(data_fixture):
    s = Setup(data_fixture)
    with pytest.raises(FieldRuleAlreadyExistsError):
        FieldRuleHandler(s.table, s.user).create_rule(
            "date_dependency",
            {
                "start_date_field_id": s.start.id,
                "end_date_field_id": s.end.id,
                "duration_field_id": s.duration.id,
            },
        )


@pytest.mark.django_db
def test_rule_becomes_invalid_when_a_field_changes(data_fixture):
    s = Setup(data_fixture)
    FieldHandler().update_field(
        s.user, s.duration, new_type_name="duration", duration_format="h:mm"
    )
    s.rule.refresh_from_db()
    assert s.rule.is_valid is False
    assert "Duration format must be 'd h'" in s.rule.error_text

    FieldHandler().update_field(
        s.user, s.duration, new_type_name="duration", duration_format="d h"
    )
    s.rule.refresh_from_db()
    assert s.rule.is_valid is True

    FieldHandler().update_field(s.user, s.start, new_type_name="text")
    s.rule.refresh_from_db()
    assert s.rule.is_valid is False
    assert "Start date: Invalid field type" in s.rule.error_text


@pytest.mark.django_db
def test_deleting_a_field_removes_the_rule(data_fixture):
    s = Setup(data_fixture)
    from django.db import connection

    from baserow.contrib.database.fields.models import Field

    # The foreign keys are nullable, so Django doesn't order the deletes. Production
    # runs with deferred constraints, only the test fixtures make them immediate.
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    Field.objects.get(id=s.end.id).specific.delete()
    assert not DateDependency.objects.filter(id=s.rule.id).exists()


@pytest.mark.django_db
def test_validate_rows(data_fixture):
    s = Setup(data_fixture, with_link=False)
    good = s.create(start=1, end=3)
    bad = s.create(start=1, end=3, days=9)
    empty = s.create()
    model = s.table.get_model()
    model.objects.update(field_rules_are_valid=True)
    FieldRuleHandler(s.table, s.user).validate_rows_for_rule(s.rule)
    flags = {r.id: r.field_rules_are_valid for r in model.objects.all()}
    assert flags == {good.id: True, bad.id: False, empty.id: False}


@pytest.mark.django_db
def test_recalculate_table_fills_the_duration(data_fixture):
    s = Setup(data_fixture, with_link=False)
    model = s.table.get_model()
    # Written straight to the database so that the rule isn't applied.
    rows = model.objects.bulk_create(
        [
            model(**{s.key("start"): march(1), s.key("end"): march(3)}),
            model(
                **{
                    s.key("start"): march(1),
                    s.key("end"): march(3),
                    s.key("duration"): DAY * 9,
                }
            ),
            model(**{s.key("start"): march(5), s.key("end"): march(1)}),
            model(
                **{
                    s.key("start"): march(1),
                    s.key("end"): march(2),
                    s.key("duration"): DAY * 2,
                }
            ),
            model(**{s.key("start"): march(1)}),
        ]
    )
    ids = [r.id for r in rows]
    assert recalculate_table(s.rule) == 2
    values = {
        r.id: (getattr(r, s.key("duration")), r.field_rules_are_valid)
        for r in model.objects.filter(id__in=ids)
    }
    assert values[ids[0]] == (DAY * 3, True)
    assert values[ids[1]] == (DAY * 3, True)
    # the end is before the start: the duration is kept and the row is invalid
    assert values[ids[2]] == (None, False)
    assert values[ids[3]] == (DAY * 2, True)
    assert values[ids[4]] == (None, False)
    # the dates never move
    assert getattr(model.objects.get(id=ids[1]), s.key("end")) == march(3)


@pytest.mark.django_db
def test_recalculate_task_noop_for_inactive_or_missing_rule(data_fixture):
    s = Setup(data_fixture, with_link=False)
    with patch("baserow.contrib.date_dependency.recalculate.recalculate_table") as mock:
        date_dependency_recalculate_rows(0, s.table.id)
        mock.assert_not_called()
        date_dependency_recalculate_rows(s.rule.id, s.table.id)
        mock.assert_called_once()
    FieldRuleHandler(s.table, s.user).disable_rule(s.rule)
    s.rule.refresh_from_db()
    assert recalculate_table(s.rule) == 0


@pytest.mark.django_db
def test_recalculate_sends_rows_updated_or_table_updated(data_fixture):
    s = Setup(data_fixture, with_link=False)
    model = s.table.get_model()
    model.objects.bulk_create(
        [model(**{s.key("start"): march(1), s.key("end"): march(3)})]
    )
    with (
        patch("baserow.contrib.date_dependency.recalculate.rows_updated") as rows,
        patch("baserow.contrib.date_dependency.recalculate.table_updated") as table,
    ):
        assert recalculate_table(s.rule) == 1
        rows.send.assert_called_once()
        table.send.assert_not_called()

    model.objects.bulk_create(
        [model(**{s.key("start"): march(1), s.key("end"): march(3)})]
    )
    with (
        override_settings(FIELD_RULE_ROWS_LIMIT=0),
        patch("baserow.contrib.date_dependency.recalculate.rows_updated") as rows,
        patch("baserow.contrib.date_dependency.recalculate.table_updated") as table,
    ):
        assert recalculate_table(s.rule) == 1
        rows.send.assert_not_called()
        table.send.assert_called_once()
        assert table.send.call_args.kwargs["force_table_refresh"] is True


@pytest.mark.django_db(transaction=True)
def test_recalculation_is_scheduled_on_commit(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    start = data_fixture.create_date_field(table=table)
    end = data_fixture.create_date_field(table=table)
    duration = data_fixture.create_duration_field(table=table, duration_format="d h")
    with patch(
        "baserow.contrib.date_dependency.tasks.date_dependency_recalculate_rows.delay"
    ) as delay:
        rule = FieldRuleHandler(table, user).create_rule(
            "date_dependency",
            {
                "start_date_field_id": start.id,
                "end_date_field_id": end.id,
                "duration_field_id": duration.id,
            },
        )
        delay.assert_called_once_with(rule.id, table.id)


@pytest.mark.django_db
def test_export_import_round_trip(data_fixture):
    s = Setup(data_fixture)
    DateDependency.objects.filter(id=s.rule.id).update(
        dependency_buffer=timedelta(days=2, hours=3),
        dependency_buffer_type="flexible",
    )
    database = s.table.database
    config = ImportExportConfig(include_permission_data=False)
    exported = database.get_type().export_serialized(
        database, config, files_zip=None, storage=None
    )
    rule_export = exported["tables"][0]["field_rules"][0]
    assert rule_export["dependency_buffer"] == (2 * 86400 + 3 * 3600)
    assert rule_export["start_date_field_id"] == s.start.id

    workspace = data_fixture.create_workspace(user=s.user)
    imported = database.get_type().import_serialized(
        workspace, exported, config, {}, files_zip=None, storage=None
    )
    new_table = imported.table_set.get()
    new_rule = DateDependency.objects.get(table=new_table)
    assert new_rule.dependency_buffer == timedelta(days=2, hours=3)
    assert new_rule.dependency_buffer_type == "flexible"
    new_fields = {f.name: f.id for f in new_table.field_set.all()}
    assert new_rule.start_date_field_id == new_fields["Start"]
    assert new_rule.end_date_field_id == new_fields["End"]
    assert new_rule.duration_field_id == new_fields["Duration"]
    assert new_rule.dependency_linkrow_field_id == new_fields["Parents"]
    assert new_rule.start_date_field_id != s.start.id


@pytest.mark.django_db
def test_export_skips_invalid_rules(data_fixture):
    s = Setup(data_fixture)
    DateDependency.objects.filter(id=s.rule.id).update(is_valid=False)
    rule = DateDependency.objects.get(id=s.rule.id)
    assert FieldRuleHandler(s.table).export_rule(rule) is None


# ------------------------------------------------------------------------ API


def url(table):
    return reverse("api:database:field_rules:list", kwargs={"table_id": table.id})


def api_setup(data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    start = data_fixture.create_date_field(table=table, name="Start", primary=True)
    end = data_fixture.create_date_field(table=table, name="End")
    duration = data_fixture.create_duration_field(
        table=table, name="Duration", duration_format="d h"
    )
    link = FieldHandler().create_field(
        user,
        table,
        "link_row",
        name="Parents",
        link_row_table=table,
        has_related_field=False,
    )
    return user, token, table, start, end, duration, link


def payload(start, end, duration, link=None, **extra):
    data = {
        "type": "date_dependency",
        "is_active": True,
        "start_date_field_id": start.id,
        "end_date_field_id": end.id,
        "duration_field_id": duration.id,
    }
    if link is not None:
        data["dependency_linkrow_field_id"] = link.id
    return {**data, **extra}


@pytest.mark.django_db
def test_api_create_get_update_delete(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    response = api_client.post(
        url(table), payload(start, end, duration, link), format="json", **auth
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["type"] == "date_dependency"
    assert body["is_valid"] is True
    assert body["is_active"] is True
    assert body["start_date_field_id"] == start.id
    assert body["dependency_linkrow_field_id"] == link.id
    assert "dependency_buffer" not in body
    rule = DateDependency.objects.get(id=body["id"])
    assert rule.dependency_buffer_type == "fixed"
    assert rule.dependency_connection_type == "end-to-start"
    assert rule.dependency_linkrow_role == "predecessors"
    assert rule.dependency_buffer == timedelta(0)
    assert rule.include_weekends is True

    response = api_client.get(url(table), **auth)
    assert response.status_code == HTTP_200_OK
    assert [r["id"] for r in response.json()] == [rule.id]

    item = reverse(
        "api:database:field_rules:item",
        kwargs={"table_id": table.id, "rule_id": rule.id},
    )
    response = api_client.put(
        item,
        payload(start, end, duration, None),
        format="json",
        **auth,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["dependency_linkrow_field_id"] is None
    rule.refresh_from_db()
    assert rule.dependency_linkrow_field_id is None

    response = api_client.put(
        item,
        {"type": "date_dependency", "is_active": False, "start_date_field_id": 99999},
        format="json",
        **auth,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    rule.refresh_from_db()
    assert rule.is_active is False
    assert rule.start_date_field_id == start.id

    response = api_client.delete(item, **auth)
    assert response.status_code == 204
    assert not DateDependency.objects.filter(id=rule.id).exists()


@pytest.mark.django_db
def test_api_one_rule_per_table(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}
    body = payload(start, end, duration)
    assert api_client.post(url(table), body, format="json", **auth).status_code == 200
    response = api_client.post(url(table), body, format="json", **auth)
    assert response.status_code == HTTP_409_CONFLICT
    assert response.json()["error"] == "ERROR_RULE_ALREADY_EXISTS"


@pytest.mark.django_db
def test_api_create_inactive_ignores_other_values(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    response = api_client.post(
        url(table),
        {"type": "date_dependency", "is_active": False, "start_date_field_id": 1},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["is_active"] is False
    assert response.json()["start_date_field_id"] is None


def error_for(response, key):
    assert response.status_code == HTTP_400_BAD_REQUEST, response.json()
    body = response.json()
    assert body["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    return list(body["detail"][key])


@pytest.mark.django_db
def test_api_field_validation(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}
    other = data_fixture.create_database_table(user=user, database=table.database)
    other_date = data_fixture.create_date_field(table=other)
    date_time = data_fixture.create_date_field(table=table, date_include_time=True)
    other_duration = data_fixture.create_duration_field(
        table=table, duration_format="h:mm"
    )
    text = data_fixture.create_text_field(table=table)
    other_link = FieldHandler().create_field(
        user, table, "link_row", name="Other", link_row_table=other
    )

    def post(**overrides):
        return api_client.post(
            url(table),
            {**payload(start, end, duration), **overrides},
            format="json",
            **auth,
        )

    missing = api_client.post(
        url(table), {"type": "date_dependency"}, format="json", **auth
    )
    assert error_for(missing, "start_date_field_id") == ["This field is required"]
    assert error_for(missing, "duration_field_id") == ["This field is required"]

    assert error_for(post(start_date_field_id=999999), "start_date_field_id") == [
        "Field doesn't exist"
    ]
    assert error_for(post(end_date_field_id=other_date.id), "end_date_field_id") == [
        "Field belongs to another table"
    ]
    assert error_for(post(start_date_field_id=text.id), "start_date_field_id") == [
        "Invalid field type"
    ]
    assert error_for(post(duration_field_id=start.id), "duration_field_id") == [
        "Invalid field type"
    ]
    assert error_for(post(start_date_field_id=date_time.id), "start_date_field_id") == [
        "Date field must not include time"
    ]
    assert error_for(
        post(duration_field_id=other_duration.id), "duration_field_id"
    ) == ["Duration format must be 'd h'"]
    assert error_for(
        post(dependency_linkrow_field_id=other_link.id), "dependency_linkrow_field_id"
    ) == ["Link row field should be self referencing"]
    assert error_for(post(end_date_field_id=start.id), "end_date_field_id") == [
        "Start and end date fields must be different"
    ]
    assert DateDependency.objects.count() == 0


@pytest.mark.django_db
def test_api_read_only_field(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    created_on = FieldHandler().create_field(
        user, table, "created_on", name="Created", date_include_time=False
    )
    response = api_client.post(
        url(table),
        payload(start, created_on, duration),
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert error_for(response, "end_date_field_id") == ["Invalid field type"]


@pytest.mark.django_db
def test_api_row_update_cascades(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    auth = {"HTTP_AUTHORIZATION": f"JWT {token}"}
    assert (
        api_client.post(
            url(table), payload(start, end, duration, link), format="json", **auth
        ).status_code
        == 200
    )
    model = table.get_model()
    first = model.objects.create(
        **{
            start.db_column: date(2026, 3, 1),
            end.db_column: date(2026, 3, 3),
            duration.db_column: DAY * 3,
        }
    )
    second = model.objects.create(
        **{
            start.db_column: date(2026, 3, 4),
            end.db_column: date(2026, 3, 5),
            duration.db_column: DAY * 2,
        }
    )
    getattr(second, link.db_column).add(first.id)

    response = api_client.patch(
        reverse(
            "api:database:rows:item",
            kwargs={"table_id": table.id, "row_id": first.id},
        ),
        {end.db_column: "2026-03-09"},
        format="json",
        **auth,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    second.refresh_from_db()
    assert getattr(second, start.db_column) == date(2026, 3, 10)
    assert getattr(second, end.db_column) == date(2026, 3, 11)


@pytest.mark.django_db
def test_api_requires_permission(api_client, data_fixture):
    user, token, table, start, end, duration, link = api_setup(data_fixture)
    outsider, outsider_token = data_fixture.create_user_and_token()
    response = api_client.post(
        url(table),
        payload(start, end, duration),
        format="json",
        HTTP_AUTHORIZATION=f"JWT {outsider_token}",
    )
    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"
