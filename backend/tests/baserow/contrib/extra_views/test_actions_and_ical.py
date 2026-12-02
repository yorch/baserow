from datetime import datetime, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from django.shortcuts import reverse

import pytest
from icalendar import Calendar
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

from baserow.contrib.database.action.scopes import ViewActionScopeType
from baserow.contrib.database.views.actions import UpdateViewActionType
from baserow.contrib.extra_views.actions import RotateCalendarIcalSlugActionType
from baserow.contrib.extra_views.exceptions import CalendarViewHasNoDateField
from baserow.contrib.extra_views.ical_utils import (
    build_calendar,
    description_maker,
    make_dtstamp,
)
from baserow.contrib.extra_views.models import CalendarViewFieldOptions
from baserow.core.action.handler import ActionHandler
from baserow.core.action.registries import action_type_registry
from baserow.test_utils.helpers import assert_undo_redo_actions_are_valid


def _auth(token):
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


def _feed_url(slug):
    return reverse("api:database:views:calendar:ical_feed", kwargs={"ical_slug": slug})


def _setup(data_fixture, extra, include_time=True, force_tz=None, **kwargs):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, primary=True, name="Name")
    note = data_fixture.create_text_field(table=table, name="Note")
    secret = data_fixture.create_text_field(table=table, name="Secret")
    date = data_fixture.create_date_field(
        table=table, date_include_time=include_time, date_force_timezone=force_tz
    )
    view = extra.create_calendar_view(
        table=table,
        date_field=date,
        ical_public=True,
        ical_slug="feedslug",
        create_options=False,
        **kwargs,
    )
    for order, field in enumerate([note, text]):
        CalendarViewFieldOptions.objects.create(
            calendar_view=view, field=field, hidden=False, order=order
        )
    CalendarViewFieldOptions.objects.create(
        calendar_view=view, field=secret, hidden=True
    )
    model = table.get_model()
    return user, token, table, text, note, secret, date, view, model


@pytest.mark.django_db
def test_ical_feed_content(api_client, data_fixture, extra, settings):
    settings.PUBLIC_WEB_FRONTEND_URL = "https://baserow.example"
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra
    )
    row = model.objects.create(
        **{
            f"field_{text.id}": "Meeting",
            f"field_{note.id}": "Room 1",
            f"field_{secret.id}": "classified",
            f"field_{date.id}": datetime(2023, 1, 1, 10, tzinfo=timezone.utc),
        }
    )
    model.objects.create(**{f"field_{text.id}": "no date"})

    url = _feed_url("feedslug")
    assert url.endswith("/calendar/feedslug.ics")
    response = api_client.get(url)
    assert response.status_code == HTTP_200_OK
    assert response["Content-Type"].startswith("text/calendar")
    assert response["Cache-Control"] == "max-age=1800"

    calendar = Calendar.from_ical(response.content)
    assert str(calendar["prodid"]) == "-//Baserow//Calendar//EN"
    assert str(calendar["version"]) == "2.0"
    assert str(calendar["x-wr-calname"]) == view.name
    events = [c for c in calendar.walk() if c.name == "VEVENT"]
    assert len(events) == 1
    event = events[0]
    # Visible fields in field options order, hidden ones are never included.
    assert str(event["summary"]) == "Room 1 - Meeting"
    assert "classified" not in str(event["description"])
    expected_url = (
        f"https://baserow.example/database/{table.database_id}/table/{table.id}"
        f"/{view.id}/row/{row.id}"
    )
    assert str(event["uid"]) == expected_url
    assert str(event["location"]) == expected_url
    assert event["dtstart"].dt == datetime(2023, 1, 1, 10, tzinfo=timezone.utc)


@pytest.mark.django_db
def test_ical_feed_date_only_forced_timezone_and_filters(
    api_client, data_fixture, extra
):
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra, include_time=False
    )
    model.objects.create(
        **{
            f"field_{text.id}": "a",
            f"field_{date.id}": datetime(2023, 1, 5, tzinfo=timezone.utc),
        }
    )
    model.objects.create(
        **{
            f"field_{text.id}": "b",
            f"field_{date.id}": datetime(2023, 1, 6, tzinfo=timezone.utc),
        }
    )
    data_fixture.create_view_filter(view=view, field=text, type="equal", value="a")
    url = _feed_url("feedslug")
    calendar = Calendar.from_ical(api_client.get(url).content)
    events = [c for c in calendar.walk() if c.name == "VEVENT"]
    assert len(events) == 1
    assert str(events[0]["summary"]) == "a"
    assert events[0]["dtstart"].dt.isoformat() == "2023-01-05"

    tz_date = data_fixture.create_date_field(
        table=table, date_include_time=True, date_force_timezone="Europe/Amsterdam"
    )
    view.date_field = tz_date
    view.filters_disabled = True
    view.save()
    model = table.get_model()
    model.objects.create(
        **{f"field_{tz_date.id}": datetime(2023, 1, 1, 10, tzinfo=timezone.utc)}
    )
    calendar = Calendar.from_ical(api_client.get(url).content)
    assert str(calendar["x-wr-timezone"]) == "Europe/Amsterdam"
    event = [c for c in calendar.walk() if c.name == "VEVENT"][0]
    assert event["dtstart"].dt.hour == 11


@pytest.mark.django_db
def test_ical_feed_limit_setting(api_client, data_fixture, extra, settings):
    settings.BASEROW_ICAL_VIEW_MAX_EVENTS = 2
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra
    )
    for i in range(4):
        model.objects.create(
            **{f"field_{date.id}": datetime(2023, 1, i + 1, tzinfo=timezone.utc)}
        )
    url = _feed_url("feedslug")
    calendar = Calendar.from_ical(api_client.get(url).content)
    assert len([c for c in calendar.walk() if c.name == "VEVENT"]) == 2
    settings.BASEROW_ICAL_VIEW_MAX_EVENTS = None
    calendar = Calendar.from_ical(api_client.get(url).content)
    assert len([c for c in calendar.walk() if c.name == "VEVENT"]) == 4


@pytest.mark.django_db
def test_ical_feed_not_found_and_missing_date(api_client, data_fixture, extra):
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra
    )
    response = api_client.get(_feed_url("nope"))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_VIEW_DOES_NOT_EXIST"

    url = _feed_url("feedslug")
    view.ical_public = False
    view.save()
    assert api_client.get(url).status_code == HTTP_404_NOT_FOUND
    view.ical_public = True
    view.date_field = None
    view.save()
    response = api_client.get(url)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD"


@pytest.mark.django_db
def test_ical_feed_independent_of_public_flag(api_client, data_fixture, extra):
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra
    )
    assert view.public is False
    assert api_client.get(_feed_url("feedslug")).status_code == HTTP_200_OK


def test_make_dtstamp_and_description_maker():
    stamp = make_dtstamp(
        datetime(2023, 1, 1, 10, tzinfo=timezone.utc), ZoneInfo("Asia/Tokyo")
    )
    assert stamp.hour == 19
    naive = make_dtstamp(datetime(2023, 1, 1, 10), ZoneInfo("UTC"))
    assert naive.tzinfo is not None

    class Row:
        a = "x"
        b = ""
        c = "z"

    class FieldType:
        def get_human_readable_value(self, value, field_object):
            return value

    objs = [{"name": n, "type": FieldType()} for n in ("a", "b", "c")]
    assert description_maker(Row(), objs)() == "x - z"


@pytest.mark.django_db
def test_build_calendar_without_date_field(data_fixture, extra):
    view = extra.create_calendar_view()
    with pytest.raises(CalendarViewHasNoDateField):
        build_calendar(view.table.get_model().objects.all(), view)


@pytest.mark.django_db
def test_rotate_ical_slug_endpoint(api_client, data_fixture, extra):
    user, token, table, text, note, secret, date, view, model = _setup(
        data_fixture, extra
    )
    url = reverse(
        "api:database:views:calendar:rotate_ical_slug", kwargs={"view_id": view.id}
    )
    response = api_client.post(url, **_auth(token))
    assert response.status_code == HTTP_200_OK
    view.refresh_from_db()
    assert view.ical_slug != "feedslug"
    body = response.json()
    assert body["type"] == "calendar"
    assert body["ical_feed_url"].endswith(f"{view.ical_slug}.ics")
    assert urlparse(body["ical_feed_url"]).path.startswith(
        "/api/database/views/calendar/"
    )

    assert api_client.get(_feed_url("feedslug")).status_code == HTTP_404_NOT_FOUND
    assert api_client.get(_feed_url(view.ical_slug)).status_code == HTTP_200_OK

    other_user, other_token = data_fixture.create_user_and_token()
    response = api_client.post(url, **_auth(other_token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    response = api_client.post(
        reverse(
            "api:database:views:calendar:rotate_ical_slug", kwargs={"view_id": 99999}
        ),
        **_auth(token),
    )
    assert response.status_code == HTTP_404_NOT_FOUND


@pytest.mark.django_db
@pytest.mark.undo_redo
def test_undo_redo_rotate_ical_slug(data_fixture, extra):
    session_id = "session-id"
    user = data_fixture.create_user(session_id=session_id)
    table = data_fixture.create_database_table(user=user)
    view = extra.create_calendar_view(
        table=table, ical_public=True, ical_slug="original"
    )
    action_type_registry.get_by_type(RotateCalendarIcalSlugActionType).do(user, view)
    view.refresh_from_db()
    new_slug = view.ical_slug
    assert new_slug != "original"

    scope = [ViewActionScopeType.value(view.id)]
    done = ActionHandler.undo(user, scope, session_id)
    assert_undo_redo_actions_are_valid(done, [RotateCalendarIcalSlugActionType])
    view.refresh_from_db()
    assert view.ical_slug == "original"

    done = ActionHandler.redo(user, scope, session_id)
    assert_undo_redo_actions_are_valid(done, [RotateCalendarIcalSlugActionType])
    view.refresh_from_db()
    assert view.ical_slug == new_slug


@pytest.mark.django_db
@pytest.mark.undo_redo
def test_undo_redo_update_kanban_and_timeline(data_fixture, extra):
    session_id = "session-id"
    user = data_fixture.create_user(session_id=session_id)
    table = data_fixture.create_database_table(user=user)
    select = data_fixture.create_single_select_field(table=table)
    start = data_fixture.create_date_field(table=table)
    end = data_fixture.create_date_field(table=table)
    kanban = extra.create_kanban_view(table=table)
    timeline = extra.create_timeline_view(table=table)

    update = action_type_registry.get_by_type(UpdateViewActionType)
    update.do(user, kanban, single_select_field=select.id)
    update.do(
        user,
        timeline,
        start_date_field=start.id,
        end_date_field=end.id,
        timescale="day",
    )
    kanban.refresh_from_db()
    timeline.refresh_from_db()
    assert kanban.single_select_field_id == select.id
    assert timeline.timescale == "day"

    ActionHandler.undo(user, [ViewActionScopeType.value(timeline.id)], session_id)
    ActionHandler.undo(user, [ViewActionScopeType.value(kanban.id)], session_id)
    kanban.refresh_from_db()
    timeline.refresh_from_db()
    assert kanban.single_select_field_id is None
    assert timeline.timescale == "month"
    assert timeline.start_date_field_id is None

    ActionHandler.redo(user, [ViewActionScopeType.value(timeline.id)], session_id)
    ActionHandler.redo(user, [ViewActionScopeType.value(kanban.id)], session_id)
    kanban.refresh_from_db()
    timeline.refresh_from_db()
    assert kanban.single_select_field_id == select.id
    assert timeline.start_date_field_id == start.id
    assert timeline.timescale == "day"
