from django.shortcuts import reverse
from django.test.utils import override_settings

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.row_comments.handler import RowCommentHandler

from .helpers import doc, setup


def auth(data_fixture, user):
    token = data_fixture.generate_token(user)
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


def list_url(table, row):
    return reverse(
        "api:row_comments:list", kwargs={"table_id": table.id, "row_id": row.id}
    )


def comment_url(table, comment_id):
    return reverse(
        "api:row_comments:comment",
        kwargs={"table_id": table.id, "comment_id": comment_id},
    )


@pytest.mark.django_db
def test_create_and_list_comments(api_client, data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    headers = auth(data_fixture, author)

    response = api_client.post(
        list_url(table, row), {"message": doc("Hi")}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["message"] == doc("Hi")
    assert body["user_id"] == author.id
    assert body["user_type"] == "human"
    assert body["first_name"] == "Author"
    assert body["edited"] is False and body["trashed"] is False
    assert body["table_id"] == table.id and body["row_id"] == row.id

    api_client.post(
        list_url(table, row), {"message": doc("Second")}, format="json", **headers
    )
    response = api_client.get(list_url(table, row), **auth(data_fixture, member))
    assert response.status_code == HTTP_200_OK
    assert response.json()["count"] == 2
    assert response.json()["results"][0]["message"] == doc("Second")


@pytest.mark.django_db
def test_create_comment_errors(api_client, data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    headers = auth(data_fixture, author)

    response = api_client.post(
        list_url(table, row), {"message": {"type": "x"}}, format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.post(list_url(table, row), {}, format="json", **headers)
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    bad_mention = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "mention", "attrs": {"id": "a", "label": "b"}}],
            }
        ],
    }
    response = api_client.post(
        list_url(table, row), {"message": bad_mention}, format="json", **headers
    )
    assert response.json()["error"] == "ERROR_INVALID_COMMENT_MENTION"

    missing_row = reverse(
        "api:row_comments:list", kwargs={"table_id": table.id, "row_id": 9999}
    )
    response = api_client.post(
        missing_row, {"message": doc()}, format="json", **headers
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_ROW_DOES_NOT_EXIST"

    stranger = data_fixture.create_user()
    response = api_client.get(list_url(table, row), **auth(data_fixture, stranger))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    response = api_client.get(list_url(table, row))
    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_update_and_delete_comment(api_client, data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc("a"))

    response = api_client.patch(
        comment_url(table, comment.id),
        {"message": doc("b")},
        format="json",
        **auth(data_fixture, member),
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_COMMENT_AUTHOR"

    headers = auth(data_fixture, author)
    response = api_client.patch(
        comment_url(table, comment.id), {"message": doc("b")}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["message"] == doc("b")
    assert response.json()["edited"] is True

    # The legacy key still works.
    response = api_client.patch(
        comment_url(table, comment.id), {"comment": doc("c")}, format="json", **headers
    )
    assert response.json()["message"] == doc("c")

    response = api_client.patch(
        comment_url(table, comment.id), {}, format="json", **headers
    )
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.delete(
        comment_url(table, comment.id), **auth(data_fixture, member)
    )
    assert response.json()["error"] == "ERROR_USER_NOT_COMMENT_AUTHOR"

    response = api_client.delete(comment_url(table, comment.id), **headers)
    assert response.status_code == HTTP_200_OK
    assert response.json()["trashed"] is True
    assert response.json()["message"] is None

    response = api_client.get(list_url(table, row), **headers)
    assert response.json()["results"][0]["trashed"] is True
    assert response.json()["results"][0]["message"] is None

    response = api_client.delete(comment_url(table, comment.id), **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_ROW_COMMENT_DOES_NOT_EXIST"


@pytest.mark.django_db
@override_settings(ROW_COMMENT_PAGE_SIZE_LIMIT=2)
def test_list_pagination_styles(api_client, data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    ids = [
        RowCommentHandler.create_comment(author, table.id, row.id, doc(str(i))).id
        for i in range(3)
    ]
    headers = auth(data_fixture, author)

    response = api_client.get(f"{list_url(table, row)}?limit=1&offset=1", **headers)
    assert [c["id"] for c in response.json()["results"]] == [ids[1]]
    assert response.json()["count"] == 3

    response = api_client.get(f"{list_url(table, row)}?page=2&size=2", **headers)
    assert [c["id"] for c in response.json()["results"]] == [ids[0]]

    response = api_client.get(f"{list_url(table, row)}?size=3", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_PAGE_SIZE_LIMIT"


@pytest.mark.django_db
def test_notification_mode_endpoint_and_row_metadata(api_client, data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    headers = auth(data_fixture, member)
    view = data_fixture.create_grid_view(table=table)
    url = reverse(
        "api:row_comments:notification_mode",
        kwargs={"table_id": table.id, "row_id": row.id},
    )

    response = api_client.put(url, {"mode": "bad"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    response = api_client.put(url, {"mode": "all"}, format="json", **headers)
    assert response.status_code == HTTP_204_NO_CONTENT

    RowCommentHandler.create_comment(author, table.id, row.id, doc())
    response = api_client.get(
        reverse("api:database:views:grid:list", kwargs={"view_id": view.id})
        + "?include=row_metadata",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    metadata = response.json()["row_metadata"][str(row.id)]
    assert metadata["row_comment_count"] == 1
    assert metadata["row_comments_notification_mode"] == "all"

    # The author was subscribed by their comment, the default mode is not listed.
    api_client.put(url, {"mode": "mentions"}, format="json", **headers)
    response = api_client.get(
        reverse("api:database:views:grid:list", kwargs={"view_id": view.id})
        + "?include=row_metadata",
        **headers,
    )
    assert (
        "row_comments_notification_mode"
        not in response.json()["row_metadata"][str(row.id)]
    )


@pytest.mark.django_db
def test_view_parameter_must_exist(api_client, data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    response = api_client.get(
        f"{list_url(table, row)}?view=99999", **auth(data_fixture, author)
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_VIEW_DOES_NOT_EXIST"

    view = data_fixture.create_grid_view(table=table)
    response = api_client.get(
        f"{list_url(table, row)}?view={view.id}", **auth(data_fixture, author)
    )
    assert response.status_code == HTTP_200_OK
