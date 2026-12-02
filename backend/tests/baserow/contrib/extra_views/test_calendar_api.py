from datetime import datetime, timezone

from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)


def _auth(token):
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


def _setup(data_fixture, extra, include_time=True, force_tz=None, **view_kwargs):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, primary=True)
    date = data_fixture.create_date_field(
        table=table,
        date_include_time=include_time,
        date_force_timezone=force_tz,
    )
    view = extra.create_calendar_view(table=table, date_field=date, **view_kwargs)
    model = table.get_model()

    def make(name, value):
        return model.objects.create(
            **{f"field_{text.id}": name, f"field_{date.id}": value}
        )

    return user, token, table, text, date, view, make


def _url(view, **params):
    url = reverse("api:database:views:calendar:list", kwargs={"view_id": view.id})
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{url}?{query}"


@pytest.mark.django_db
def test_calendar_list_rows_by_day(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    make("a", datetime(2023, 1, 1, 10, tzinfo=timezone.utc))
    make("b", datetime(2023, 1, 1, 12, tzinfo=timezone.utc))
    make("c", datetime(2023, 1, 3, 23, 30, tzinfo=timezone.utc))
    make("never", None)
    make("outside", datetime(2023, 3, 1, tzinfo=timezone.utc))

    response = api_client.get(
        _url(
            view,
            from_timestamp="2023-01-01T00:00:00Z",
            to_timestamp="2023-01-05T00:00:00Z",
        ),
        **_auth(token),
    )
    assert response.status_code == HTTP_200_OK
    rows = response.json()["rows"]
    assert rows["2023-01-01"]["count"] == 2
    assert [r[f"field_{text.id}"] for r in rows["2023-01-01"]["results"]] == ["a", "b"]
    assert rows["2023-01-02"] == {"count": 0, "results": []}
    assert rows["2023-01-03"]["count"] == 1
    assert "2023-03-01" not in rows


@pytest.mark.django_db
def test_calendar_limit_offset_per_day(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    for i in range(3):
        make(f"d1-{i}", datetime(2023, 1, 1, 8 + i, tzinfo=timezone.utc))
    make("d2", datetime(2023, 1, 2, 8, tzinfo=timezone.utc))
    response = api_client.get(
        _url(
            view,
            from_timestamp="2023-01-01T00:00:00Z",
            to_timestamp="2023-01-03T00:00:00Z",
            limit=2,
            offset=1,
        ),
        **_auth(token),
    )
    rows = response.json()["rows"]
    assert rows["2023-01-01"]["count"] == 3
    assert [r[f"field_{text.id}"] for r in rows["2023-01-01"]["results"]] == [
        "d1-1",
        "d1-2",
    ]
    assert rows["2023-01-02"]["count"] == 1
    assert rows["2023-01-02"]["results"] == []


@pytest.mark.django_db
def test_calendar_user_timezone_and_forced_timezone(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    make("late", datetime(2023, 1, 1, 23, 30, tzinfo=timezone.utc))
    params = dict(
        from_timestamp="2022-12-31T00:00:00Z", to_timestamp="2023-01-03T00:00:00Z"
    )
    rows = api_client.get(_url(view, **params), **_auth(token)).json()["rows"]
    assert rows["2023-01-01"]["count"] == 1

    rows = api_client.get(
        _url(view, user_timezone="Europe/Amsterdam", **params), **_auth(token)
    ).json()["rows"]
    assert rows["2023-01-01"]["count"] == 0
    assert rows["2023-01-02"]["count"] == 1

    # A forced timezone wins over the user timezone.
    forced = data_fixture.create_date_field(
        table=table, date_include_time=True, date_force_timezone="Asia/Tokyo"
    )
    view.date_field = forced
    view.save()
    model = table.get_model()
    model.objects.create(
        **{f"field_{forced.id}": datetime(2023, 1, 1, 20, tzinfo=timezone.utc)}
    )
    rows = api_client.get(
        _url(view, user_timezone="America/New_York", **params), **_auth(token)
    ).json()["rows"]
    assert rows["2023-01-02"]["count"] == 1
    assert rows["2023-01-01"]["count"] == 0


@pytest.mark.django_db
def test_calendar_date_only_field_includes_to_day(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(
        data_fixture, extra, include_time=False
    )
    make("jan1", datetime(2023, 1, 1, tzinfo=timezone.utc))
    make("jan2", datetime(2023, 1, 2, tzinfo=timezone.utc))
    rows = api_client.get(
        _url(
            view,
            from_timestamp="2023-01-01T00:00:00Z",
            to_timestamp="2023-01-01T00:00:00Z",
            user_timezone="Pacific/Auckland",
        ),
        **_auth(token),
    ).json()["rows"]
    assert list(rows.keys()) == ["2023-01-01"]
    assert rows["2023-01-01"]["count"] == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {},
        {
            "from_timestamp": "2023-01-05T00:00:00Z",
            "to_timestamp": "2023-01-01T00:00:00Z",
        },
        {
            "from_timestamp": "2023-01-01T00:00:00Z",
            "to_timestamp": "2023-04-01T00:00:00Z",
        },
        {
            "from_timestamp": "2023-01-01T00:00:00Z",
            "to_timestamp": "2023-01-02T00:00:00Z",
            "limit": 101,
        },
        {
            "from_timestamp": "2023-01-01T00:00:00Z",
            "to_timestamp": "2023-01-02T00:00:00Z",
            "limit": 0,
        },
        {
            "from_timestamp": "2023-01-01T00:00:00Z",
            "to_timestamp": "2023-01-02T00:00:00Z",
            "offset": -1,
        },
        {
            "from_timestamp": "2023-01-01T00:00:00Z",
            "to_timestamp": "2023-01-02T00:00:00Z",
            "user_timezone": "Not/AZone",
        },
    ],
)
def test_calendar_invalid_params(api_client, data_fixture, extra, params):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    response = api_client.get(_url(view, **params), **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_QUERY_PARAMETER_VALIDATION"


@pytest.mark.django_db
def test_calendar_errors(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    params = dict(
        from_timestamp="2023-01-01T00:00:00Z", to_timestamp="2023-01-02T00:00:00Z"
    )
    response = api_client.get(
        reverse("api:database:views:calendar:list", kwargs={"view_id": 9999})
        + "?from_timestamp=2023-01-01T00:00:00Z&to_timestamp=2023-01-02T00:00:00Z",
        **_auth(token),
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_VIEW_DOES_NOT_EXIST"

    other = extra.create_calendar_view()
    response = api_client.get(_url(other, **params), **_auth(token))
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    no_date = extra.create_calendar_view(table=table)
    response = api_client.get(_url(no_date, **params), **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD"


@pytest.mark.django_db
def test_calendar_search_and_filters(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(data_fixture, extra)
    make("apple", datetime(2023, 1, 1, 10, tzinfo=timezone.utc))
    make("banana", datetime(2023, 1, 1, 11, tzinfo=timezone.utc))
    params = dict(
        from_timestamp="2023-01-01T00:00:00Z", to_timestamp="2023-01-02T00:00:00Z"
    )
    rows = api_client.get(_url(view, search="banana", **params), **_auth(token)).json()[
        "rows"
    ]
    assert rows["2023-01-01"]["count"] == 1
    rows = api_client.get(_url(view, search="", **params), **_auth(token)).json()[
        "rows"
    ]
    assert rows["2023-01-01"]["count"] == 2

    data_fixture.create_view_filter(
        view=view, field=text, type="contains", value="apple"
    )
    rows = api_client.get(_url(view, **params), **_auth(token)).json()["rows"]
    assert rows["2023-01-01"]["count"] == 1

    # Ad-hoc filters replace the view filters.
    rows = api_client.get(
        _url(view, **{f"filter__field_{text.id}__contains": "banana"}, **params),
        **_auth(token),
    ).json()["rows"]
    assert rows["2023-01-01"]["count"] == 1
    assert rows["2023-01-01"]["results"][0][f"field_{text.id}"] == "banana"

    response = api_client.get(
        _url(view, **{"filter__field_99999__contains": "x"}, **params), **_auth(token)
    )
    assert response.json()["error"] == "ERROR_FILTER_FIELD_NOT_FOUND"


@pytest.mark.django_db
def test_calendar_public(api_client, data_fixture, extra):
    user, token, table, text, date, view, make = _setup(
        data_fixture, extra, public=True
    )
    hidden = data_fixture.create_text_field(table=table, name="Secret")
    model = table.get_model()
    model.objects.create(
        **{
            f"field_{text.id}": "pub",
            f"field_{hidden.id}": "classified",
            f"field_{date.id}": datetime(2023, 1, 1, 10, tzinfo=timezone.utc),
        }
    )
    url = reverse("api:database:views:calendar:public_rows", kwargs={"slug": view.slug})
    q = "from_timestamp=2023-01-01T00:00:00Z&to_timestamp=2023-01-02T00:00:00Z"

    response = api_client.get(f"{url}?{q}&include=field_options")
    assert response.status_code == HTTP_200_OK
    body = response.json()
    row = body["rows"]["2023-01-01"]["results"][0]
    assert f"field_{hidden.id}" not in row
    assert f"field_{date.id}" in row
    assert str(hidden.id) not in body["field_options"]

    response = api_client.get(f"{url}?{q}&filter__field_{hidden.id}__contains=class")
    assert response.status_code == HTTP_400_BAD_REQUEST

    response = api_client.get(f"{url}?{q}&filter__field_{text.id}__contains=nope")
    assert response.json()["rows"]["2023-01-01"]["count"] == 0

    # Saved filters on hidden fields still apply.
    data_fixture.create_view_filter(
        view=view, field=hidden, type="contains", value="nope"
    )
    response = api_client.get(f"{url}?{q}")
    assert response.json()["rows"]["2023-01-01"]["count"] == 0


@pytest.mark.django_db
def test_calendar_public_without_date_field(api_client, data_fixture, extra):
    view = extra.create_calendar_view(public=True)
    url = reverse("api:database:views:calendar:public_rows", kwargs={"slug": view.slug})
    q = "from_timestamp=2023-01-01T00:00:00Z&to_timestamp=2023-01-02T00:00:00Z"
    response = api_client.get(f"{url}?{q}")
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD"
