from django.shortcuts import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.registries import view_type_registry
from baserow.contrib.extra_views.models import (
    CalendarView,
    KanbanView,
    TimelineView,
)
from baserow.core.registries import ImportExportConfig


def _auth(token):
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


def _create(api_client, token, table, **data):
    url = reverse("api:database:views:list", kwargs={"table_id": table.id})
    return api_client.post(url, data, format="json", **_auth(token))


@pytest.mark.django_db
def test_view_types_registered():
    for name in ("kanban", "calendar", "timeline"):
        view_type = view_type_registry.get(name)
        assert view_type.can_decorate and view_type.can_share
        assert view_type.has_public_info


@pytest.mark.django_db
def test_create_kanban_view_via_api(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    other_table = data_fixture.create_database_table(user=user)
    for i in range(5):
        data_fixture.create_text_field(table=table, primary=i == 0)
    select = data_fixture.create_single_select_field(table=table)
    other_select = data_fixture.create_single_select_field(table=other_table)
    file_field = data_fixture.create_file_field(table=table)
    other_file = data_fixture.create_file_field(table=other_table)

    response = _create(api_client, token, table, name="K", type="kanban")
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["type"] == "kanban"
    assert body["single_select_field"] is None
    assert body["card_cover_image_field"] is None

    # The first three fields (primary first) are visible on creation.
    view = KanbanView.objects.get(pk=body["id"])
    visible = view.get_field_options().filter(hidden=False)
    assert visible.count() == 3
    assert visible.filter(field__primary=True).exists()

    response = _create(
        api_client,
        token,
        table,
        name="K2",
        type="kanban",
        single_select_field=select.id,
        card_cover_image_field=file_field.id,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["single_select_field"] == select.id
    assert response.json()["card_cover_image_field"] == file_field.id

    response = _create(
        api_client,
        token,
        table,
        name="K3",
        type="kanban",
        single_select_field=other_select.id,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert (
        response.json()["error"]
        == "ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE"
    )

    response = _create(
        api_client,
        token,
        table,
        name="K4",
        type="kanban",
        card_cover_image_field=other_file.id,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_FIELD_NOT_IN_TABLE"

    # A text field cannot be provided as single select field.
    text = data_fixture.create_text_field(table=table)
    response = _create(
        api_client, token, table, name="K5", type="kanban", single_select_field=text.id
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_create_calendar_view_and_ical_flags(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, primary=True)
    date = data_fixture.create_date_field(table=table)
    text = data_fixture.create_text_field(table=table)
    other_date = data_fixture.create_date_field()

    response = _create(api_client, token, table, name="C", type="calendar")
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["date_field"] is None
    assert body["ical_feed_url"] is None
    assert not body["ical_public"]
    assert "ical_slug" not in body
    assert (
        CalendarView.objects.get(pk=body["id"])
        .get_field_options()
        .filter(hidden=False)
        .count()
        == 1
    )

    response = _create(
        api_client, token, table, name="C", type="calendar", date_field=text.id
    )
    assert response.json()["error"] == "ERROR_INCOMPATIBLE_FIELD"
    response = _create(
        api_client, token, table, name="C", type="calendar", date_field=other_date.id
    )
    assert response.json()["error"] == "ERROR_FIELD_NOT_IN_TABLE"

    # Formula fields returning dates are accepted.
    formula = data_fixture.create_formula_field(
        table=table, formula="today()", formula_type="date"
    )
    response = _create(
        api_client, token, table, name="C", type="calendar", date_field=formula.id
    )
    assert response.status_code == HTTP_200_OK

    response = _create(
        api_client,
        token,
        table,
        name="C",
        type="calendar",
        date_field=date.id,
        ical_public=True,
    )
    body = response.json()
    assert body["ical_public"] is True
    assert body["ical_feed_url"].endswith(".ics")
    view = CalendarView.objects.get(pk=body["id"])
    slug = view.ical_slug
    assert slug in body["ical_feed_url"]

    # Disabling keeps the slug, re-enabling reuses it.
    url = reverse("api:database:views:item", kwargs={"view_id": view.id})
    response = api_client.patch(
        url, {"ical_public": False}, format="json", **_auth(token)
    )
    assert response.json()["ical_public"] is False
    view.refresh_from_db()
    assert view.ical_slug == slug
    response = api_client.patch(
        url, {"ical_public": True}, format="json", **_auth(token)
    )
    assert response.json()["ical_feed_url"].endswith(f"{slug}.ics")


@pytest.mark.django_db
def test_create_and_update_timeline_view(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, primary=True)
    start = data_fixture.create_date_field(table=table)
    end = data_fixture.create_date_field(table=table)
    end_time = data_fixture.create_date_field(table=table, date_include_time=True)
    start_tz = data_fixture.create_date_field(
        table=table, date_include_time=True, date_force_timezone="Europe/Amsterdam"
    )
    end_tz = data_fixture.create_date_field(
        table=table, date_include_time=True, date_force_timezone="Asia/Tokyo"
    )
    text = data_fixture.create_text_field(table=table)
    other_date = data_fixture.create_date_field()

    response = _create(api_client, token, table, name="T", type="timeline")
    assert response.status_code == HTTP_200_OK
    assert response.json()["timescale"] == "month"
    assert response.json()["start_date_field"] is None

    response = _create(
        api_client,
        token,
        table,
        name="T",
        type="timeline",
        start_date_field=start.id,
        end_date_field=end.id,
        timescale="week",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["timescale"] == "week"

    error = "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS"
    for s, e in [(start, end_time), (start_tz, end_tz)]:
        response = _create(
            api_client,
            token,
            table,
            name="T",
            type="timeline",
            start_date_field=s.id,
            end_date_field=e.id,
        )
        assert response.status_code == HTTP_400_BAD_REQUEST
        assert response.json()["error"] == error

    # The same timezone with time is compatible.
    response = _create(
        api_client,
        token,
        table,
        name="T",
        type="timeline",
        start_date_field=start_tz.id,
        end_date_field=start_tz.id,
    )
    assert response.status_code == HTTP_200_OK

    response = _create(
        api_client, token, table, name="T", type="timeline", start_date_field=text.id
    )
    assert response.json()["error"] == "ERROR_INCOMPATIBLE_FIELD"
    response = _create(
        api_client,
        token,
        table,
        name="T",
        type="timeline",
        end_date_field=other_date.id,
    )
    assert response.json()["error"] == "ERROR_FIELD_NOT_IN_TABLE"
    response = _create(
        api_client, token, table, name="T", type="timeline", timescale="x"
    )
    assert response.status_code == HTTP_400_BAD_REQUEST

    # Only one provided date field is not validated against the other.
    view_id = _create(api_client, token, table, name="T", type="timeline").json()["id"]
    url = reverse("api:database:views:item", kwargs={"view_id": view_id})
    response = api_client.patch(
        url, {"start_date_field": start.id}, format="json", **_auth(token)
    )
    assert response.status_code == HTTP_200_OK


@pytest.mark.django_db
def test_field_options_endpoint_and_helpers(api_client, data_fixture, extra):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, primary=True)
    other = data_fixture.create_text_field(table=table)
    date = data_fixture.create_date_field(table=table)
    view = extra.create_calendar_view(
        table=table, date_field=date, create_options=False
    )

    url = reverse("api:database:views:field_options", kwargs={"view_id": view.id})
    response = api_client.patch(
        url,
        {"field_options": {text.id: {"hidden": False, "order": 2}}},
        format="json",
        **_auth(token),
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["field_options"][str(text.id)] == {
        "hidden": False,
        "order": 2,
    }

    view_type = view_type_registry.get("calendar")
    view = CalendarView.objects.get(pk=view.pk)
    visible_ids = [
        o.field_id for o in view_type.get_visible_field_options_in_order(view)
    ]
    # The date field is always visible even though it is hidden by default.
    assert set(visible_ids) == {text.id, date.id}
    assert visible_ids[0] == text.id

    view = CalendarView.objects.prefetch_related("calendarviewfieldoptions_set").get(
        pk=view.pk
    )
    assert view_type.get_hidden_fields(view) == {other.id}
    assert view_type.get_hidden_fields(view, [other.id, text.id]) == {other.id}

    fresh = extra.create_calendar_view(table=table, create_options=False)
    assert view_type.get_hidden_fields(fresh) == {text.id, other.id, date.id}


@pytest.mark.django_db
def test_after_field_delete_and_trash_clear_references(data_fixture, extra):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    select = data_fixture.create_single_select_field(table=table)
    file_field = data_fixture.create_file_field(table=table)
    start = data_fixture.create_date_field(table=table)
    end = data_fixture.create_date_field(table=table)
    kanban = extra.create_kanban_view(
        table=table, single_select_field=select, card_cover_image_field=file_field
    )
    calendar = extra.create_calendar_view(table=table, date_field=start)
    timeline = extra.create_timeline_view(
        table=table, start_date_field=start, end_date_field=end
    )

    FieldHandler().delete_field(user, file_field)
    kanban.refresh_from_db()
    assert kanban.card_cover_image_field_id is None
    assert kanban.single_select_field_id == select.id

    FieldHandler().delete_field(user, select)
    kanban.refresh_from_db()
    assert kanban.single_select_field_id is None

    FieldHandler().delete_field(user, end)
    timeline.refresh_from_db()
    assert timeline.end_date_field_id is None
    assert timeline.start_date_field_id == start.id

    FieldHandler().delete_field(user, start)
    calendar.refresh_from_db()
    timeline.refresh_from_db()
    assert calendar.date_field_id is None
    assert timeline.start_date_field_id is None


@pytest.mark.django_db
def test_field_trash_hides_field_options(data_fixture, extra):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    date = data_fixture.create_date_field(table=table)
    view = extra.create_calendar_view(table=table, date_field=date)
    from baserow.contrib.extra_views.models import CalendarViewFieldOptions

    assert CalendarViewFieldOptions.objects.filter(calendar_view=view).count() == 1
    FieldHandler().delete_field(user, date)
    assert CalendarViewFieldOptions.objects.filter(calendar_view=view).count() == 0
    assert (
        CalendarViewFieldOptions.objects_and_trash.filter(calendar_view=view).count()
        == 1
    )
    option = CalendarViewFieldOptions.objects_and_trash.get(calendar_view=view)
    assert option.get_parent() == view


@pytest.mark.django_db
def test_export_import_round_trip(data_fixture, extra):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    select = data_fixture.create_single_select_field(table=table)
    file_field = data_fixture.create_file_field(table=table)
    start = data_fixture.create_date_field(table=table)
    end = data_fixture.create_date_field(table=table)
    kanban = extra.create_kanban_view(
        table=table, single_select_field=select, card_cover_image_field=file_field
    )
    calendar = extra.create_calendar_view(
        table=table,
        date_field=start,
        ical_public=True,
        ical_slug="secretslug",
    )
    timeline = extra.create_timeline_view(
        table=table, start_date_field=start, end_date_field=end, timescale="year"
    )
    config = ImportExportConfig(include_permission_data=False)

    for view in (kanban, calendar, timeline):
        view_type = view_type_registry.get_by_model(view)
        serialized = view_type.export_serialized(view, config, {})
        assert serialized["type"] == view_type.type
        assert len(serialized["field_options"]) == 4
        if view_type.type == "calendar":
            assert "ical_slug" not in serialized and "ical_public" not in serialized

    # Duplicating the table remaps all the ids.
    from baserow.contrib.database.table.handler import TableHandler

    duplicated = TableHandler().duplicate_table(user, table)
    new_fields = {f.name: f for f in duplicated.field_set.all()}
    new_kanban = KanbanView.objects.get(table=duplicated)
    assert new_kanban.single_select_field_id in {
        f.id for f in duplicated.field_set.all()
    }
    assert new_kanban.single_select_field_id != select.id
    assert new_kanban.card_cover_image_field_id != file_field.id
    new_calendar = CalendarView.objects.get(table=duplicated)
    assert new_calendar.date_field.table_id == duplicated.id
    assert new_calendar.ical_slug is None
    assert not new_calendar.ical_public
    new_timeline = TimelineView.objects.get(table=duplicated)
    assert new_timeline.start_date_field.table_id == duplicated.id
    assert new_timeline.end_date_field.table_id == duplicated.id
    assert new_timeline.timescale == "year"
    assert new_timeline.get_field_options().count() == len(new_fields)


@pytest.mark.django_db
def test_duplicate_views(data_fixture, extra):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    file_field = data_fixture.create_file_field(table=table)
    date = data_fixture.create_date_field(table=table)
    kanban = extra.create_kanban_view(table=table, card_cover_image_field=file_field)
    calendar = extra.create_calendar_view(table=table, date_field=date)
    handler = ViewHandler()
    dup = handler.duplicate_view(user, kanban).specific
    assert dup.id != kanban.id
    assert dup.card_cover_image_field_id == file_field.id
    dup = handler.duplicate_view(user, calendar).specific
    assert dup.date_field_id == date.id
    assert dup.ical_slug is None
