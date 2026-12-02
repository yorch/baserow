from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)


def _setup(data_fixture, extra, **view_kwargs):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    text_field = data_fixture.create_text_field(table=table, primary=True)
    select = data_fixture.create_single_select_field(table=table)
    opt_a = data_fixture.create_select_option(field=select, value="A")
    opt_b = data_fixture.create_select_option(field=select, value="B")
    view = extra.create_kanban_view(
        table=table, single_select_field=select, **view_kwargs
    )
    model = table.get_model()
    rows = []
    for i, option in enumerate([opt_a, opt_a, opt_b, None, None, None]):
        rows.append(
            model.objects.create(
                **{
                    f"field_{text_field.id}": f"row{i}",
                    f"field_{select.id}": option,
                }
            )
        )
    return user, token, table, text_field, select, opt_a, opt_b, view, rows


def _auth(token):
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


@pytest.mark.django_db
def test_kanban_list_rows_grouped(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_200_OK
    data = response.json()["rows"]
    assert set(data.keys()) == {"null", str(a.id), str(b.id)}
    assert data[str(a.id)]["count"] == 2
    assert [r[f"field_{text.id}"] for r in data[str(a.id)]["results"]] == [
        "row0",
        "row1",
    ]
    assert data[str(b.id)]["count"] == 1
    assert data["null"]["count"] == 3
    assert "field_options" not in response.json()


@pytest.mark.django_db
def test_kanban_errors(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    other_view = extra.create_kanban_view()
    no_select = extra.create_kanban_view(table=table)

    url = reverse("api:database:views:kanban:list", kwargs={"view_id": 9999})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_KANBAN_DOES_NOT_EXIST"

    url = reverse("api:database:views:kanban:list", kwargs={"view_id": other_view.id})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    url = reverse("api:database:views:kanban:list", kwargs={"view_id": no_select.id})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD"


@pytest.mark.django_db
def test_kanban_select_option_limit_offset(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})

    response = api_client.get(f"{url}?select_option={a.id},1,1", **_auth(token))
    data = response.json()["rows"]
    assert list(data.keys()) == [str(a.id)]
    assert data[str(a.id)]["count"] == 2
    assert [r[f"field_{text.id}"] for r in data[str(a.id)]["results"]] == ["row1"]

    response = api_client.get(
        f"{url}?select_option=null,2&select_option={b.id}", **_auth(token)
    )
    data = response.json()["rows"]
    assert set(data.keys()) == {"null", str(b.id)}
    assert data["null"]["count"] == 3
    assert len(data["null"]["results"]) == 2

    # Options of other fields are ignored.
    response = api_client.get(f"{url}?select_option=99999", **_auth(token))
    assert response.json()["rows"] == {}

    # Top level limit applies to every stack.
    response = api_client.get(f"{url}?limit=1", **_auth(token))
    data = response.json()["rows"]
    assert all(len(v["results"]) <= 1 for v in data.values())
    assert data[str(a.id)]["count"] == 2

    # Invalid top level values fall back to the defaults.
    response = api_client.get(f"{url}?limit=abc&offset=-3", **_auth(token))
    assert response.status_code == HTTP_200_OK
    assert len(response.json()["rows"][str(a.id)]["results"]) == 2


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["abc", "1,2,3,4", "1,-2", "1,2,x", "-1"])
def test_kanban_invalid_select_option(api_client, data_fixture, extra, value):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})
    response = api_client.get(f"{url}?select_option={value}", **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_INVALID_SELECT_OPTION_PARAMETER"


@pytest.mark.django_db
def test_kanban_page_size_limit(api_client, data_fixture, extra, settings):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    settings.ROW_PAGE_SIZE_LIMIT = 5
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})
    response = api_client.get(f"{url}?limit=6", **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_PAGE_SIZE_LIMIT"
    response = api_client.get(f"{url}?select_option={a.id},6", **_auth(token))
    assert response.json()["error"] == "ERROR_PAGE_SIZE_LIMIT"
    # The default limit is capped by the page size limit.
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_200_OK


@pytest.mark.django_db
def test_kanban_filters_sorts_and_adhoc(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})

    data_fixture.create_view_sort(view=view, field=text, order="DESC")
    response = api_client.get(url, **_auth(token))
    data = response.json()["rows"]
    assert [r[f"field_{text.id}"] for r in data[str(a.id)]["results"]] == [
        "row1",
        "row0",
    ]

    data_fixture.create_view_filter(
        view=view, field=text, type="contains", value="row1"
    )
    response = api_client.get(url, **_auth(token))
    data = response.json()["rows"]
    assert data[str(a.id)]["count"] == 1
    # The stacks without matching rows are still returned.
    assert data[str(b.id)]["count"] == 0
    assert data["null"]["count"] == 0

    # Ad-hoc filters replace the view filters.
    response = api_client.get(
        f"{url}?filter__field_{text.id}__contains=row2", **_auth(token)
    )
    data = response.json()["rows"]
    assert data[str(b.id)]["count"] == 1
    assert data[str(a.id)]["count"] == 0


@pytest.mark.django_db
def test_kanban_include_field_options_and_metadata(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})
    response = api_client.get(
        f"{url}?include=field_options,row_metadata", **_auth(token)
    )
    body = response.json()
    assert set(body["field_options"].keys()) == {str(text.id), str(select.id)}
    assert body["field_options"][str(text.id)]["hidden"] is False
    assert "row_metadata" in body


@pytest.mark.django_db
def test_kanban_bounded_queries(api_client, data_fixture, extra):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    for i in range(5):
        data_fixture.create_select_option(field=select, value=f"extra{i}")
    url = reverse("api:database:views:kanban:list", kwargs={"view_id": view.id})
    api_client.get(url, **_auth(token))
    with CaptureQueriesContext(connection) as small:
        api_client.get(url, **_auth(token))
    for i in range(10):
        data_fixture.create_select_option(field=select, value=f"more{i}")
    with CaptureQueriesContext(connection) as large:
        api_client.get(url, **_auth(token))
    assert len(large) == len(small)


@pytest.mark.django_db
def test_kanban_public(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(
        data_fixture, extra, public=True
    )
    hidden = data_fixture.create_text_field(table=table, name="Secret")
    url = reverse("api:database:views:kanban:public_rows", kwargs={"slug": view.slug})
    response = api_client.get(f"{url}?include=field_options")
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["rows"][str(a.id)]["count"] == 2
    first = body["rows"][str(a.id)]["results"][0]
    assert f"field_{hidden.id}" not in first
    assert f"field_{text.id}" in first
    assert str(hidden.id) not in body["field_options"]

    # Hidden fields cannot be filtered or sorted by publicly.
    response = api_client.get(f"{url}?filter__field_{hidden.id}__contains=x")
    assert response.status_code == HTTP_400_BAD_REQUEST
    response = api_client.get(f"{url}?order_by=field_{hidden.id}")
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_ORDER_BY_FIELD_NOT_FOUND"

    # Ad-hoc order replaces the view sorts.
    data_fixture.create_view_sort(view=view, field=text, order="ASC")
    response = api_client.get(f"{url}?order_by=-field_{text.id}")
    names = [
        r[f"field_{text.id}"] for r in response.json()["rows"][str(a.id)]["results"]
    ]
    assert names == ["row1", "row0"]
    response = api_client.get(url)
    names = [
        r[f"field_{text.id}"] for r in response.json()["rows"][str(a.id)]["results"]
    ]
    assert names == ["row0", "row1"]

    # Saved filters on hidden fields still apply.
    data_fixture.create_view_filter(view=view, field=hidden, type="equal", value="x")
    response = api_client.get(url)
    assert response.json()["rows"][str(a.id)]["count"] == 0


@pytest.mark.django_db
def test_kanban_public_not_public_and_password(api_client, data_fixture, extra):
    user, token, table, text, select, a, b, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:kanban:public_rows", kwargs={"slug": view.slug})
    response = api_client.get(url)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_KANBAN_DOES_NOT_EXIST"

    from baserow.contrib.database.views.handler import ViewHandler

    view.public = True
    view.save()
    ViewHandler().update_view(user, view, public_view_password="secret")
    response = api_client.get(url)
    assert response.status_code == HTTP_401_UNAUTHORIZED
    assert response.json()["error"] == "ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"
