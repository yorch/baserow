import json
from unittest.mock import ANY, MagicMock, patch

from django.test.utils import override_settings
from django.urls import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_202_ACCEPTED,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.api.user_files.serializers import UserFileSerializer
from baserow.contrib.builder.data_sources.exceptions import DataSourceDoesNotExist
from baserow.contrib.builder.domains.handler import DomainHandler
from baserow.contrib.builder.elements.models import Element
from baserow.contrib.builder.pages.models import Page
from baserow.contrib.builder.preview import (
    BuilderPreviewGrantHandler,
    get_builder_preview_cookie_name,
)
from baserow.contrib.builder.workflow_actions.models import (
    EventTypes,
    SlackWriteMessageWorkflowAction,
)
from baserow.contrib.database.views.models import SORT_ORDER_ASC
from baserow.contrib.integrations.core.models import CoreHTTPDataSourceService
from baserow.core.exceptions import PermissionException
from baserow.core.formula import BaserowFormulaObject
from baserow.core.formula.field import BASEROW_FORMULA_VERSION_INITIAL
from baserow.core.formula.types import BASEROW_FORMULA_MODE_SIMPLE
from baserow.core.models import Workspace
from baserow.core.services.exceptions import (
    DoesNotExist,
    InvalidContextContentDispatchException,
    InvalidContextDispatchException,
    RuntimeDispatchException,
    ServiceImproperlyConfiguredDispatchException,
    UnexpectedDispatchException,
)
from baserow.core.user_sources.user_source_user import UserSourceUser


def authenticate_builder_preview(api_client, builder, user):
    token = BuilderPreviewGrantHandler().create_grant(builder, user)
    _, session_token = BuilderPreviewGrantHandler().exchange_token(token)
    api_client.cookies[get_builder_preview_cookie_name()] = session_token


@pytest.fixture
def data_source_element_roles_fixture(data_fixture):
    """
    A fixture to help test the DispatchDataSourcesView view using Elements
    and user roles.
    """

    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(builder=builder, published_to=builder_to)
    public_page = data_fixture.create_builder_page(builder=builder_to)

    table, fields, rows = data_fixture.build_table(
        user=user,
        database=data_fixture.create_database_application(workspace=builder.workspace),
        columns=[
            ("Name", "text"),
            ("Color", "text"),
        ],
        rows=[
            ["Apple", "Red"],
            ["Banana", "Yellow"],
            ["Cherry", "Purple"],
        ],
    )

    return {
        "page": public_page,
        "user": user,
        "table": table,
        "fields": fields,
        "rows": rows,
        "builder_to": builder_to,
    }


@pytest.fixture
def data_source_fixture(data_fixture):
    """A fixture to help test views that rely on a data source."""

    user, token = data_fixture.create_user_and_token()
    table, fields, rows = data_fixture.build_table(
        user=user,
        columns=[
            ("Name", "text"),
            ("Color", "text"),
        ],
        rows=[
            ["Apple", "Red"],
            ["Banana", "Yellow"],
            ["Cherry", "Purple"],
        ],
    )
    builder = data_fixture.create_builder_application(
        user=user, workspace=table.database.workspace
    )
    integration = data_fixture.create_local_baserow_integration(
        user=user, application=builder
    )
    page = data_fixture.create_builder_page(user=user, builder=builder)

    return {
        "user": user,
        "token": token,
        "page": page,
        "integration": integration,
        "table": table,
        "rows": rows,
        "fields": fields,
    }


@pytest.mark.django_db
def test_get_public_builder_by_domain_name(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    favicon_file = data_fixture.create_user_file(original_extension=".png")
    builder_to = data_fixture.create_builder_application(
        workspace=None,
        favicon_file=favicon_file,
    )
    page = data_fixture.create_builder_page(user=user, builder=builder_to)
    page2 = data_fixture.create_builder_page(user=user, builder=builder_to)

    domain = data_fixture.create_builder_custom_domain(
        domain_name="xyztest.getbaserow.io", published_to=builder_to
    )

    url = reverse(
        "api:builder:domains:get_builder_by_domain_name",
        kwargs={"domain_name": "xyztest.getbaserow.io"},
    )

    # Anonymous request
    response = api_client.get(
        url,
        format="json",
    )

    response_json = response.json()

    assert response.status_code == HTTP_200_OK
    assert response_json["theme"]["primary_color"] == "#5190efff"

    del response_json["theme"]  # We are not testing the theme response here.

    assert builder_to.page_set.filter(shared=True).count() == 1

    shared_page = builder_to.shared_page
    workspace = Workspace.objects.get()

    assert (
        response_json["favicon_file"]
        == UserFileSerializer(builder_to.favicon_file).data
    )
    assert response_json["login_page_id"] is None
    assert response_json["breakpoints"] == {"mobile": 640, "tablet": 1024}
    assert response_json["workspace"] == {
        "generative_ai_models_enabled": {},
        "id": workspace.id,
        "name": workspace.name,
    }
    assert response_json["pages"] == [
        {
            "id": shared_page.id,
            "name": "__shared__",
            "path": "__shared__",
            "path_params": [],
            "query_params": [],
            "shared": True,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
        {
            "id": page.id,
            "name": page.name,
            "path": page.path,
            "path_params": [],
            "query_params": [],
            "shared": False,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
        {
            "id": page2.id,
            "name": page2.name,
            "path": page2.path,
            "path_params": [],
            "query_params": [],
            "shared": False,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
    ]

    # Even if I'm authenticated I should be able to see it.
    response = api_client.get(
        url,
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK


@pytest.mark.django_db
def test_get_builder_missing_domain_name(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    page = data_fixture.create_builder_page(user=user)
    page2 = data_fixture.create_builder_page(builder=page.builder, user=user)

    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io", published_to=page.builder
    )

    url = reverse(
        "api:builder:domains:get_builder_by_domain_name",
        kwargs={"domain_name": "notexists.getbaserow.io"},
    )
    response = api_client.get(
        url,
        format="json",
    )

    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_BUILDER_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_get_non_public_builder(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    page = data_fixture.create_builder_page(user=user)
    data_fixture.create_builder_page(builder=page.builder, user=user)
    data_fixture.create_builder_custom_domain(
        domain_name="notpublic.getbaserow.io", builder=page.builder
    )

    url = reverse(
        "api:builder:domains:get_builder_by_domain_name",
        kwargs={"domain_name": "notpublic.getbaserow.io"},
    )
    response = api_client.get(
        url,
        format="json",
    )

    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_BUILDER_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_get_builder_preview_by_id(api_client, data_fixture):
    user, _token = data_fixture.create_user_and_token()
    favicon_file = data_fixture.create_user_file(original_extension=".png")
    page = data_fixture.create_builder_page(user=user)
    page.builder.favicon_file = favicon_file
    page.builder.save()
    page2 = data_fixture.create_builder_page(builder=page.builder, user=user)

    url = reverse(
        "api:builder:preview:current",
        kwargs={"builder_id": page.builder.id},
    )
    authenticate_builder_preview(api_client, page.builder, user)

    response = api_client.get(
        url,
        format="json",
    )

    response_json = response.json()

    assert response.status_code == HTTP_200_OK
    assert response_json["theme"]["primary_color"] == "#5190efff"

    del response_json["theme"]  # We are not testing the theme response here.

    assert page.builder.page_set.filter(shared=True).count() == 1

    shared_page = page.builder.shared_page

    assert (
        response_json["favicon_file"]
        == UserFileSerializer(page.builder.favicon_file).data
    )
    assert response_json["login_page_id"] is None
    assert response_json["workspace"] == {
        "generative_ai_models_enabled": {},
        "id": page.builder.workspace.id,
        "name": page.builder.workspace.name,
    }
    assert response_json["pages"] == [
        {
            "id": shared_page.id,
            "name": "__shared__",
            "path": "__shared__",
            "path_params": [],
            "query_params": [],
            "shared": True,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
        {
            "id": page.id,
            "name": page.name,
            "path": page.path,
            "path_params": [],
            "query_params": [],
            "shared": False,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
        {
            "id": page2.id,
            "name": page2.name,
            "path": page2.path,
            "path_params": [],
            "query_params": [],
            "shared": False,
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {},
        },
    ]


@pytest.mark.django_db
def test_get_public_builder_by_id_other_user(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    other_user, other_token = data_fixture.create_user_and_token()
    page = data_fixture.create_builder_page(user=user)
    page2 = data_fixture.create_builder_page(builder=page.builder, user=user)

    url = reverse(
        "api:builder:domains:get_builder_by_id",
        kwargs={"builder_id": page.builder.id},
    )

    response = api_client.get(
        url,
        format="json",
        HTTP_AUTHORIZATION=f"JWT {other_token}",
    )

    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db(transaction=True)
@patch("baserow.core.jobs.handler.run_async_job")
def test_publish_builder(mock_run_async_job, api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    builder_from = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(builder=builder_from, user=user)
    page2 = data_fixture.create_builder_page(builder=builder_from, user=user)

    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io", builder=builder_from
    )

    url = reverse(
        "api:builder:domains:publish",
        kwargs={"domain_id": domain.id},
    )
    response = api_client.post(
        url,
        {"domain_id": domain.id},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    response_json = response.json()

    assert response.status_code == HTTP_202_ACCEPTED

    mock_run_async_job.delay.assert_called_once()
    args = mock_run_async_job.delay.call_args
    assert args[0][0] == response_json["id"]


@pytest.mark.django_db(transaction=True)
@patch("baserow.core.jobs.handler.run_async_job")
def test_publish_builder_max_job_count_exceeded(
    mock_run_async_job, api_client, data_fixture
):
    user, token = data_fixture.create_user_and_token()
    builder = data_fixture.create_builder_application(user=user)
    data_fixture.create_builder_page(builder=builder, user=user)
    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io", builder=builder
    )
    url = reverse(
        "api:builder:domains:publish",
        kwargs={"domain_id": domain.id},
    )

    # Simulate publishing 2 builder apps. Since we're patching run_async_job,
    # the jobs will never complete.
    api_client.post(
        url, {"domain_id": domain.id}, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )
    api_client.post(
        url, {"domain_id": domain.id}, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )
    response = api_client.post(
        url,
        {"domain_id": domain.id},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_MAX_JOB_COUNT_EXCEEDED"


@pytest.mark.django_db
def test_get_elements_of_public_builder(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    element1 = data_fixture.create_builder_heading_element(page=page)
    element2 = data_fixture.create_builder_heading_element(page=page)
    element3 = data_fixture.create_builder_text_element(page=page)

    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=page.builder,
        builder=builder_from,
    )

    url = reverse(
        "api:builder:domains:list_elements",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )
    response_json = response.json()

    expected_item = {
        "id": element1.id,
        "page_id": page.id,
        "type": "heading",
        "css_classes": "",
        "visibility": "all",
        "visibility_condition": {"formula": "", "mode": "simple", "version": "0.1"},
        "styles": {},
        "style_border_top_color": "border",
        "style_border_top_size": 0,
        "style_padding_top": 10,
        "style_margin_top": 0,
        "style_border_bottom_color": "border",
        "style_border_bottom_size": 0,
        "style_padding_bottom": 10,
        "style_margin_bottom": 0,
        "style_border_left_color": "border",
        "style_border_left_size": 0,
        "style_padding_left": 20,
        "style_margin_left": 0,
        "style_border_right_color": "border",
        "style_border_right_size": 0,
        "style_padding_right": 20,
        "style_margin_right": 0,
        "style_background_radius": 0,
        "style_border_radius": 0,
        "style_background": "none",
        "style_background_color": "#ffffffff",
        "style_background_file": None,
        "style_background_mode": "fill",
        "style_width": "normal",
        "style_width_child": "normal",
        "role_type": "allow_all",
        "roles": [],
        "value": BaserowFormulaObject(
            version=BASEROW_FORMULA_VERSION_INITIAL,
            mode=BASEROW_FORMULA_MODE_SIMPLE,
            formula="",
        ),
        "level": 1,
    }

    assert response.status_code == HTTP_200_OK
    assert len(response_json) == 3
    # Test the structure of the first item to ensure the expected keys exist
    assert response_json[0] == expected_item


@pytest.mark.django_db
def test_get_elements_of_public_builder_with_deactivated(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    element1 = data_fixture.create_builder_heading_element(page=page)
    element2 = data_fixture.create_builder_heading_element(page=page)
    element3 = data_fixture.create_builder_text_element(page=page)

    element_type = element3.get_type()

    prev_is_deactivated = element_type.is_deactivated
    element_type.is_deactivated = lambda x: True

    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=page.builder,
        builder=builder_from,
    )

    url = reverse(
        "api:builder:domains:list_elements",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )
    response_json = response.json()

    element_type.is_deactivated = prev_is_deactivated

    assert response.status_code == HTTP_200_OK
    assert len(response_json) == 2


@pytest.mark.django_db
def test_get_elements_of_public_builder_permission_denied(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(builder=builder_from, user=user)
    element1 = data_fixture.create_builder_heading_element(page=page)

    url = reverse(
        "api:builder:domains:list_elements",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )

    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_get_data_source_of_public_builder(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    data_source1 = data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page
    )
    data_source2 = data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page
    )
    data_source3 = data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page
    )

    domain = data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=page.builder,
        builder=builder_from,
    )

    url = reverse(
        "api:builder:domains:list_data_sources",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )

    response_json = response.json()

    assert response.status_code == HTTP_200_OK
    assert len(response_json) == 3


@pytest.mark.django_db
def test_get_data_sources_without_an_integration_of_public_builder(
    api_client, data_fixture
):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    data_fixture.create_builder_custom_domain(
        published_to=page.builder, builder=builder_from
    )
    # A type which never has an integration.
    http_data_source = data_fixture.create_builder_data_source(
        page=page,
        service=data_fixture.create_service(
            CoreHTTPDataSourceService, url="'https://example.notexist'"
        ),
    )
    service = http_data_source.service
    service.headers.create(key="Authorization", value="'Bearer secret'")
    service.query_params.create(key="api_key", value="'secret'")
    service.sample_data = {"data": {"name": "secret"}}
    service.save()
    # A type which isn't set up until it has one.
    data_fixture.create_builder_data_source(
        page=page,
        service=data_fixture.create_local_baserow_get_row_service(integration=None),
    )

    response = api_client.get(
        reverse("api:builder:domains:list_data_sources", kwargs={"page_id": page.id}),
        format="json",
    )

    assert response.status_code == HTTP_200_OK
    assert [(item["id"], item["type"]) for item in response.json()] == [
        (http_data_source.id, "http_get")
    ]
    # A visitor never gets the request, which can hold the author's secrets.
    assert "secret" not in response.content.decode()
    assert not {"url", "headers", "query_params", "sample_data"} & set(
        response.json()[0]
    )


@pytest.mark.django_db
def test_get_data_source_of_public_builder_permission_denied(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(builder=builder_from, user=user)
    data_source1 = data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page
    )

    url = reverse(
        "api:builder:domains:list_data_sources",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )

    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_ask_public_builder_domain_exists(api_client, data_fixture):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=builder_to,
        builder=builder_from,
    )
    data_fixture.create_builder_custom_domain(
        domain_name="another-domain.com",
    )

    url = reverse("api:builder:domains:ask_exists")
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain="
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=nothing"
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=nothing.com"
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=test2.getbaserow.io"
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=another-domain.com"
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=test.getbaserow.io"
    response = api_client.get(url)
    assert response.status_code == 200


@pytest.mark.django_db
@override_settings(
    PUBLIC_BACKEND_HOSTNAME="backend.localhost",
    PUBLIC_WEB_FRONTEND_HOSTNAME="web-frontend.localhost",
    BUILDER_PREVIEW_HOSTNAME="preview.localhost",
    MEDIA_URL_HOSTNAME="media.localhost",
)
def test_ask_public_builder_domain_exists_with_public_backend_and_web_frontend_domains(
    api_client, data_fixture
):
    url = reverse("api:builder:domains:ask_exists") + "?domain=localhost"
    response = api_client.get(url)
    assert response.status_code == 404

    url = reverse("api:builder:domains:ask_exists") + "?domain=backend.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    url = reverse("api:builder:domains:ask_exists") + "?domain=web-frontend.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    url = reverse("api:builder:domains:ask_exists") + "?domain=preview.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    url = reverse("api:builder:domains:ask_exists") + "?domain=media.localhost"
    response = api_client.get(url)
    assert response.status_code == 200


@pytest.mark.django_db
@override_settings(
    PUBLIC_BACKEND_HOSTNAME="backend.localhost",
    PUBLIC_WEB_FRONTEND_HOSTNAME="web-frontend.localhost",
    EXTRA_PUBLIC_BACKEND_HOSTNAMES=["extra1.localhost", "extra2.localhost"],
    EXTRA_PUBLIC_WEB_FRONTEND_HOSTNAMES=["extra1.localhost", "extra2.localhost"],
)
def test_ask_public_builder_domain_exists_with_extra_public_urls(api_client):
    # Should reject unknown domain
    url = reverse("api:builder:domains:ask_exists") + "?domain=unknown.localhost"
    response = api_client.get(url)
    assert response.status_code == 404

    # Should accept main backend hostname
    url = reverse("api:builder:domains:ask_exists") + "?domain=backend.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    # Should accept main web-frontend hostname
    url = reverse("api:builder:domains:ask_exists") + "?domain=web-frontend.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    # Should accept first extra hostname
    url = reverse("api:builder:domains:ask_exists") + "?domain=extra1.localhost"
    response = api_client.get(url)
    assert response.status_code == 200

    # Should accept second extra hostname
    url = reverse("api:builder:domains:ask_exists") + "?domain=extra2.localhost"
    response = api_client.get(url)
    assert response.status_code == 200


@pytest.mark.django_db
@patch("baserow.contrib.builder.api.domains.public_views.BuilderDispatchContext")
@patch(
    "baserow.contrib.builder.api.domains.public_views.DataSourceService.dispatch_data_source"
)
@patch(
    "baserow.contrib.builder.api.domains.public_views.DataSourceHandler.get_data_source"
)
def test_public_dispatch_data_source_view(
    mock_get_data_source,
    mock_dispatch_data_source,
    mock_builder_dispatch_context,
    api_client,
):
    """
    Test the PublicDispatchDataSourceView endpoint.

    Ensure that the field_names are computed to secure the backend.
    """

    mock_data_source = MagicMock()
    mock_get_data_source.return_value = mock_data_source

    mock_response = {}
    mock_dispatch_data_source.return_value = mock_response

    mock_dispatch_context = MagicMock()
    mock_builder_dispatch_context.return_value = mock_dispatch_context

    mock_data_source_id = 100
    url = reverse(
        "api:builder:domains:public_dispatch",
        kwargs={"data_source_id": mock_data_source_id},
    )
    response = api_client.post(url)

    assert response.status_code == 200
    assert response.json() == mock_response
    mock_get_data_source.assert_called_once_with(str(mock_data_source_id))
    mock_builder_dispatch_context.assert_called_once_with(
        ANY,
        mock_data_source.page,
        only_expose_public_allowed_properties=True,
    )
    mock_dispatch_data_source.assert_called_once_with(
        ANY, mock_data_source, mock_dispatch_context
    )


@pytest.mark.django_db
@patch(
    "baserow.contrib.builder.api.domains.public_views.DataSourceService.dispatch_page_data_sources"
)
@patch("baserow.contrib.builder.api.domains.public_views.BuilderDispatchContext")
@patch("baserow.contrib.builder.api.domains.public_views.PageHandler.get_page")
def test_public_dispatch_data_sources_view(
    mock_get_page,
    mock_builder_dispatch_context,
    mock_dispatch_page_data_sources,
    api_client,
):
    """
    Test the PublicDispatchDataSourcesView endpoint.

    Ensure that the field_names are computed to secure the backend.
    """

    mock_page = MagicMock()
    mock_get_page.return_value = mock_page

    mock_dispatch_context = MagicMock()
    mock_builder_dispatch_context.return_value = mock_dispatch_context

    mock_service_contents = {"101": "mock_content"}
    mock_dispatch_page_data_sources.return_value = mock_service_contents

    mock_page_id = 100
    url = reverse(
        "api:builder:domains:public_dispatch_all", kwargs={"page_id": mock_page_id}
    )
    response = api_client.post(url)

    assert response.status_code == 200
    assert response.json() == mock_service_contents
    mock_get_page.assert_called_once_with(mock_page_id)
    mock_builder_dispatch_context.assert_called_once_with(
        ANY, mock_page, only_expose_public_allowed_properties=True
    )
    mock_dispatch_page_data_sources.assert_called_once_with(
        ANY, mock_page, mock_dispatch_context
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "expected_exception,error,detail",
    [
        (
            DataSourceDoesNotExist,
            "ERROR_DATA_SOURCE_DOES_NOT_EXIST",
            "The requested data_source does not exist.",
        ),
        (
            ServiceImproperlyConfiguredDispatchException,
            "ERROR_SERVICE_IMPROPERLY_CONFIGURED",
            "Exception content",
        ),
        (
            InvalidContextDispatchException,
            "ERROR_SERVICE_INVALID_DISPATCH_CONTEXT",
            "Exception content",
        ),
        (
            InvalidContextContentDispatchException,
            "ERROR_SERVICE_INVALID_DISPATCH_CONTEXT_CONTENT",
            "Exception content",
        ),
        (
            UnexpectedDispatchException,
            "ERROR_SERVICE_UNEXPECTED_DISPATCH_ERROR",
            "Exception content",
        ),
        # A transient failure is only retried by the automation runner; to the
        # builder it is the unexpected error it always was.
        (
            RuntimeDispatchException,
            "ERROR_SERVICE_UNEXPECTED_DISPATCH_ERROR",
            "Exception content",
        ),
        (
            DoesNotExist,
            "ERROR_DATA_SOURCE_DOES_NOT_EXIST",
            "The requested data does not exist.",
        ),
        (
            PermissionException,
            "PERMISSION_DENIED",
            "You don't have the required permission to execute this operation.",
        ),
    ],
)
@patch(
    "baserow.contrib.builder.api.domains.public_views.DataSourceService.dispatch_page_data_sources"
)
@patch("baserow.contrib.builder.api.domains.public_views.BuilderDispatchContext")
@patch("baserow.contrib.builder.api.domains.public_views.PageHandler.get_page")
def test_public_dispatch_data_sources_view_returns_error(
    mock_get_page,
    mock_builder_dispatch_context,
    mock_dispatch_page_data_sources,
    api_client,
    expected_exception,
    error,
    detail,
):
    """
    Test the PublicDispatchDataSourcesView endpoint.

    Ensure that exceptions are handled and returned correctly.
    """

    mock_page = MagicMock()
    mock_get_page.return_value = mock_page

    mock_dispatch_context = MagicMock()
    mock_builder_dispatch_context.return_value = mock_dispatch_context

    mock_service_contents = {"101": expected_exception("Exception content")}
    mock_dispatch_page_data_sources.return_value = mock_service_contents

    mock_page_id = 100
    url = reverse(
        "api:builder:domains:public_dispatch_all", kwargs={"page_id": mock_page_id}
    )
    response = api_client.post(url)

    assert response.status_code == 200
    assert response.json() == {
        "101": {
            "_error": error,
            "detail": detail,
        }
    }
    mock_get_page.assert_called_once_with(mock_page_id)
    mock_builder_dispatch_context.assert_called_once_with(
        ANY, mock_page, only_expose_public_allowed_properties=True
    )
    mock_dispatch_page_data_sources.assert_called_once_with(
        ANY, mock_page, mock_dispatch_context
    )


@pytest.mark.django_db
@pytest.mark.parametrize("route", ["public_dispatch", "public_dispatch_all"])
def test_public_dispatch_data_source_views_with_non_object_body(
    api_client, data_fixture, route
):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user, page=page
    )

    if route == "public_dispatch":
        url = reverse(
            "api:builder:domains:public_dispatch",
            kwargs={"data_source_id": data_source.id},
        )
    else:
        url = reverse(
            "api:builder:domains:public_dispatch_all", kwargs={"page_id": page.id}
        )

    response = api_client.post(url, "null", content_type="application/json")

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "error": "ERROR_REQUEST_BODY_VALIDATION",
        "detail": {
            "non_field_errors": [
                {
                    "code": "invalid",
                    "error": "Invalid data. Expected types are: dict, but got "
                    "NoneType.",
                }
            ]
        },
    }


@pytest.fixture
def user_source_user_fixture(data_fixture):
    """A fixture to provide a user source user."""

    user, token = data_fixture.create_user_and_token()
    workspace = data_fixture.create_workspace(user=user)
    builder = data_fixture.create_builder_application(user=user, workspace=workspace)
    integration = data_fixture.create_local_baserow_integration(
        user=user, application=builder
    )
    page = data_fixture.create_builder_page(user=user, builder=builder)

    user_source, _ = data_fixture.create_user_table_and_role(
        user,
        builder,
        "foo_user_role",
        integration=integration,
    )
    user_source_user = UserSourceUser(
        user_source, None, 1, "foo_username", "foo@bar.com", role="foo_user_role"
    )
    user_source_user_token = user_source_user.get_refresh_token().access_token

    return {
        "user": user,
        "page": page,
        "builder": builder,
        "workspace": workspace,
        "integration": integration,
        "user_source_user_token": user_source_user_token,
    }


@pytest.mark.django_db
def test_public_dispatch_data_source_cannot_use_hidden_element_refinements(
    api_client, data_fixture
):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(
        builder=builder_from, published_to=builder
    )
    public_page = data_fixture.create_builder_page(builder=builder)
    hidden_page = data_fixture.create_builder_page(
        builder=builder, visibility=Page.VISIBILITY_TYPES.LOGGED_IN
    )
    integration = data_fixture.create_local_baserow_integration(
        application=builder, authorized_user=user, name="test"
    )
    table, _, _ = data_fixture.build_table(
        user=user,
        columns=[
            ("Name", "text"),
            ("SSN", "text"),
        ],
        rows=[
            ["Peter", "111"],
            ["Afonso", "222"],
        ],
    )
    public_field = table.field_set.get(name="Name")
    private_field = table.field_set.get(name="SSN")
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user,
        page=builder.shared_page,
        integration=integration,
        table=table,
    )

    visible_element = data_fixture.create_builder_table_element(
        page=public_page,
        data_source=data_source,
        fields=[
            {
                "name": "Name",
                "type": "text",
                "config": {"value": f"get('current_record.{public_field.db_column}')"},
            },
        ],
    )
    visible_element.property_options.create(
        schema_property=private_field.db_column, filterable=False
    )

    hidden_element = data_fixture.create_builder_table_element(
        page=hidden_page,
        data_source=data_source,
        visibility=Element.VISIBILITY_TYPES.LOGGED_IN,
    )
    hidden_element.property_options.create(
        schema_property=private_field.db_column, filterable=True
    )

    advanced_filters = {
        "filter_type": "AND",
        "filters": [
            {
                "field": private_field.id,
                "type": "equal",
                "value": "222",
            }
        ],
    }
    url = reverse(
        "api:builder:domains:public_dispatch",
        kwargs={"data_source_id": data_source.id},
    )

    response = api_client.post(
        f"{url}?filters={json.dumps(advanced_filters)}",
        {"metadata": {"data_source": {"element": hidden_element.id}}},
        format="json",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "error": "ERROR_DATA_SOURCE_REFINEMENT_FORBIDDEN",
        "detail": "Data source filter, search and/or sort fields error: "
        "The data source is not available for the dispatched element.",
    }


@pytest.mark.django_db
def test_public_dispatch_data_sources_cannot_use_hidden_element(
    api_client, data_fixture
):
    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(
        builder=builder_from, published_to=builder
    )
    hidden_page = data_fixture.create_builder_page(
        builder=builder, visibility=Page.VISIBILITY_TYPES.LOGGED_IN
    )
    integration = data_fixture.create_local_baserow_integration(
        application=builder, authorized_user=user, name="test"
    )
    table, _, _ = data_fixture.build_table(
        user=user,
        database=data_fixture.create_database_application(
            workspace=builder_from.workspace
        ),
        columns=[("Name", "text")],
        rows=[["Peter"]],
    )
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user,
        page=builder.shared_page,
        integration=integration,
        table=table,
    )
    hidden_element = data_fixture.create_builder_table_element(
        page=hidden_page,
        data_source=data_source,
        visibility=Element.VISIBILITY_TYPES.LOGGED_IN,
    )

    url = reverse(
        "api:builder:domains:public_dispatch_all",
        kwargs={"page_id": builder.shared_page.id},
    )

    response = api_client.post(
        url,
        {"metadata": {"data_source": {"element": hidden_element.id}}},
        format="json",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "error": "ERROR_DATA_SOURCE_REFINEMENT_FORBIDDEN",
        "detail": "Data source filter, search and/or sort fields error: "
        "The data source is not available for the dispatched element.",
    }


@pytest.mark.django_db
@pytest.mark.parametrize("nested_in_group", [False, True])
def test_public_dispatch_data_source_filters_must_use_filterable_fields(
    api_client, data_fixture, nested_in_group
):
    user = data_fixture.create_user()
    table, _, rows = data_fixture.build_table(
        user=user,
        columns=[
            ("Name", "text"),
            ("SSN", "text"),
        ],
        rows=[
            ["Peter", "111"],
            ["Afonso", "222"],
        ],
    )
    builder_from = data_fixture.create_builder_application(
        workspace=table.database.workspace
    )
    builder = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(
        builder=builder_from, published_to=builder
    )
    page = data_fixture.create_builder_page(builder=builder)
    integration = data_fixture.create_local_baserow_integration(
        application=builder, authorized_user=user, name="test"
    )
    public_field = table.field_set.get(name="Name")
    private_field = table.field_set.get(name="SSN")
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user,
        page=page,
        integration=integration,
        table=table,
    )
    element = data_fixture.create_builder_table_element(
        page=page,
        data_source=data_source,
        fields=[
            {
                "name": "Name",
                "type": "text",
                "config": {"value": f"get('current_record.{public_field.db_column}')"},
            },
        ],
    )
    element.property_options.create(
        schema_property=public_field.db_column, filterable=True
    )
    element.property_options.create(
        schema_property=private_field.db_column, filterable=False
    )

    def build_filters(field, value):
        filters = [{"field": field.id, "type": "equal", "value": value}]
        if nested_in_group:
            return {
                "filter_type": "AND",
                "filters": [],
                "groups": [
                    {
                        "filter_type": "AND",
                        "filters": [],
                        "groups": [{"filter_type": "AND", "filters": filters}],
                    }
                ],
            }
        return {"filter_type": "AND", "filters": filters}

    url = reverse(
        "api:builder:domains:public_dispatch",
        kwargs={"data_source_id": data_source.id},
    )

    response = api_client.post(
        f"{url}?filters={json.dumps(build_filters(private_field, '222'))}",
        {"metadata": {"data_source": {"element": element.id}}},
        format="json",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_DATA_SOURCE_REFINEMENT_FORBIDDEN"

    response = api_client.post(
        f"{url}?filters={json.dumps(build_filters(public_field, 'Afonso'))}",
        {"metadata": {"data_source": {"element": element.id}}},
        format="json",
    )

    assert response.status_code == HTTP_200_OK
    assert [row["id"] for row in response.json()["results"]] == [rows[1].id]


@pytest.mark.django_db
def test_get_data_source_context_fields_are_excluded(api_client, data_fixture):
    """
    Test the PublicDataSourcesView. Ensure that data source context fields are
    filtered out from the response.
    """

    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    integration = data_fixture.create_local_baserow_integration(
        application=builder_to, authorized_user=user, name="test"
    )
    database = data_fixture.create_database_application(workspace=builder_to.workspace)
    table = data_fixture.create_database_table(database=database)
    multiple_select_field = data_fixture.create_multiple_select_field(
        table=table, name="option_field", order=1, primary=True
    )
    option_1 = data_fixture.create_select_option(
        field=multiple_select_field, value="doom-red", color="red", order=0
    )
    option_2 = data_fixture.create_select_option(
        field=multiple_select_field, value="quake-green", color="green", order=1
    )
    option_3 = data_fixture.create_select_option(
        field=multiple_select_field, value="warcraft-blue", color="blue", order=1
    )
    options = [option_1, option_2, option_3]

    data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page, user=user, integration=integration, table=table, row_id="1"
    )
    data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page, user=user, integration=integration, table=table
    )

    data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=page.builder,
        builder=builder_from,
    )

    url = reverse(
        "api:builder:domains:list_data_sources",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )

    response_json = response.json()

    assert response.status_code == HTTP_200_OK

    # Test the Get Row data source
    field_name = f"field_{multiple_select_field.id}"
    assert response_json[0]["context_data"] == {}
    assert field_name not in response_json[0]["schema"]["properties"]
    assert field_name not in response_json[0]["schema"]["properties"]

    # Test the List Rows data source
    assert response_json[1]["context_data"] == {}
    assert field_name not in response_json[1]["schema"]["items"]["properties"]


@pytest.mark.django_db
def test_get_data_source_context_fields_are_included(api_client, data_fixture):
    """
    Test the PublicDataSourcesView. Ensure that data source context fields are
    included if they are used by an element.
    """

    user = data_fixture.create_user()
    builder_from = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(user=user, workspace=None)
    page = data_fixture.create_builder_page(builder=builder_to, user=user)
    integration = data_fixture.create_local_baserow_integration(
        application=builder_to, authorized_user=user, name="test"
    )
    database = data_fixture.create_database_application(workspace=builder_to.workspace)
    table = data_fixture.create_database_table(database=database)
    multiple_select_field = data_fixture.create_multiple_select_field(
        table=table, name="option_field", order=1, primary=True
    )
    option_1 = data_fixture.create_select_option(
        field=multiple_select_field, value="doom-red", color="red", order=0
    )
    option_2 = data_fixture.create_select_option(
        field=multiple_select_field, value="quake-green", color="green", order=1
    )
    option_3 = data_fixture.create_select_option(
        field=multiple_select_field, value="warcraft-blue", color="blue", order=1
    )
    options = [option_1, option_2, option_3]

    data_source_1 = data_fixture.create_builder_local_baserow_get_row_data_source(
        page=page, user=user, integration=integration, table=table, row_id="1"
    )
    data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page, user=user, integration=integration, table=table
    )

    # Create an element that uses the field
    data_fixture.create_builder_heading_element(
        page=page,
        value=f"get('data_source.{data_source_1.id}.field_{multiple_select_field.id}')",
    )

    data_fixture.create_builder_custom_domain(
        domain_name="test.getbaserow.io",
        published_to=page.builder,
        builder=builder_from,
    )

    url = reverse(
        "api:builder:domains:list_data_sources",
        kwargs={"page_id": page.id},
    )
    response = api_client.get(
        url,
        format="json",
    )

    response_json = response.json()

    assert response.status_code == HTTP_200_OK

    expected_context_data = [
        {
            "color": option.color,
            "id": option.id,
            "value": option.value,
        }
        for option in options
    ]
    expected_properties = {
        "color": {
            "title": "color",
            "type": "string",
        },
        "id": {
            "title": "id",
            "type": "number",
        },
        "value": {
            "title": "value",
            "type": "string",
        },
    }

    # Test the Get Row data source
    field_name = f"field_{multiple_select_field.id}"
    assert response_json[0]["context_data"] == {field_name: expected_context_data}
    assert (
        response_json[0]["schema"]["properties"][field_name]["items"]["properties"]
        == expected_properties
    )
    assert (
        response_json[0]["schema"]["properties"][field_name]["metadata"][
            "select_options"
        ]
        == expected_context_data
    )

    # Test the List Rows data source
    assert response_json[1]["context_data"] == {field_name: expected_context_data}
    assert (
        response_json[1]["schema"]["items"]["properties"][field_name]["items"][
            "properties"
        ]
        == expected_properties
    )
    assert (
        response_json[1]["schema"]["items"]["properties"][field_name]["metadata"][
            "select_options"
        ]
        == expected_context_data
    )


@pytest.mark.django_db
def test_public_dispatch_data_source_with_refinements_referencing_trashed_field(
    api_client, data_fixture
):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(workspace=workspace)
    table, fields, rows = data_fixture.build_table(
        user=user,
        database=database,
        columns=[
            ("Name", "text"),
            ("Color", "text"),
        ],
        rows=[
            ["Apple", "Red"],
            ["Banana", "Yellow"],
            ["Cherry", "Purple"],
        ],
    )
    trashed_field = data_fixture.create_text_field(table=table, trashed=True)
    builder = data_fixture.create_builder_application(workspace=workspace)
    integration = data_fixture.create_local_baserow_integration(
        user=user, application=builder
    )
    page = data_fixture.create_builder_page(user=user, builder=builder)
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user,
        page=page,
        integration=integration,
        table=table,
    )
    service_filter = data_fixture.create_local_baserow_table_service_filter(
        service=data_source.service, field=trashed_field, value="abc", order=0
    )

    data_fixture.create_builder_heading_element(
        page=page,
        value=f"get('data_source.{data_source.id}.field_{fields[0].id}')",
    )
    published_from_workspace = builder.workspace
    builder.workspace = None
    builder.save()
    data_fixture.create_builder_custom_domain(
        builder=data_fixture.create_builder_application(
            workspace=published_from_workspace
        ),
        published_to=builder,
    )

    url = reverse(
        "api:builder:domains:public_dispatch",
        kwargs={"data_source_id": data_source.id},
    )
    response = api_client.post(url)

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "error": "ERROR_SERVICE_FILTER_PROPERTY_DOES_NOT_EXIST",
        "detail": "A data source filter is misconfigured: "
        "One or more filtered properties no longer exist.",
    }

    service_filter.delete()

    data_fixture.create_local_baserow_table_service_sort(
        service=data_source.service,
        field=trashed_field,
        order_by=SORT_ORDER_ASC,
        order=0,
    )

    response = api_client.post(url)

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "error": "ERROR_SERVICE_SORT_PROPERTY_DOES_NOT_EXIST",
        "detail": "A data source sort is misconfigured: "
        "One or more sorted properties no longer exist.",
    }


@pytest.mark.django_db
@pytest.mark.parametrize("endpoint", ["elements", "data_sources", "workflow_actions"])
def test_public_page_lists_serve_cached_anonymous_records_without_queries(
    api_client, data_fixture, django_assert_num_queries, endpoint
):
    """Anonymous visitors are served cached public records without any query."""

    user = data_fixture.create_user()
    draft = data_fixture.create_builder_application(user=user)
    published = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(builder=draft, published_to=published)
    page = data_fixture.create_builder_page(builder=published)
    element = data_fixture.create_builder_heading_element(page=page)
    data_fixture.create_builder_local_baserow_get_row_data_source(page=page)
    data_fixture.create_notification_workflow_action(page=page, element=element)
    url = reverse(f"api:builder:domains:list_{endpoint}", kwargs={"page_id": page.id})

    response = api_client.get(url)
    assert response.status_code == HTTP_200_OK
    assert len(response.json()) == 1

    with django_assert_num_queries(0):
        response = api_client.get(url)
    assert response.status_code == HTTP_200_OK
    assert len(response.json()) == 1


@pytest.mark.django_db
def test_public_workflow_actions_slack_write_message_service_fields(
    api_client, data_fixture
):
    """
    The published and the preview pages get the bot of a Slack action, which is
    what they check to show its button. The channel and the message stay with
    the dispatch.
    """

    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(builder=builder)
    element = data_fixture.create_builder_button_element(page=page)
    integration = data_fixture.create_slack_bot_integration(
        application=builder, user=user
    )
    service = data_fixture.create_slack_write_message_service(
        integration=integration, channel="general", text="'Hello'"
    )
    data_fixture.create_builder_workflow_service_action(
        SlackWriteMessageWorkflowAction,
        page=page,
        element=element,
        event=EventTypes.CLICK,
        service=service,
    )
    domain = data_fixture.create_builder_custom_domain(builder=builder)

    domain = DomainHandler().publish(domain)

    published_page = domain.published_to.visible_pages.get()
    response = api_client.get(
        reverse(
            "api:builder:domains:list_workflow_actions",
            kwargs={"page_id": published_page.id},
        )
    )
    assert response.status_code == HTTP_200_OK
    [published_action] = response.json()
    assert published_action["type"] == "slack_write_message"
    published_service = published_action["service"]
    assert published_service["type"] == "slack_write_message"
    assert published_service["integration_id"] is not None
    assert "channel" not in published_service
    assert "text" not in published_service

    authenticate_builder_preview(api_client, builder, user)
    response = api_client.get(
        reverse(
            "api:builder:preview:list_workflow_actions",
            kwargs={"builder_id": builder.id, "page_id": page.id},
        )
    )
    assert response.status_code == HTTP_200_OK
    [preview_action] = response.json()
    preview_service = preview_action["service"]
    assert preview_service["type"] == "slack_write_message"
    assert preview_service["integration_id"] == integration.id
    assert "channel" not in preview_service
    assert "text" not in preview_service
