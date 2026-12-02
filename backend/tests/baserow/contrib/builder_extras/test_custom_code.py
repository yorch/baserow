from django.urls import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_401_UNAUTHORIZED, HTTP_404_NOT_FOUND

from baserow.api.applications.serializers import (
    PublicPolymorphicApplicationResponseSerializer,
)
from baserow.contrib.builder.preview import (
    BuilderPreviewGrantHandler,
    get_builder_preview_cookie_name,
)
from baserow.contrib.builder_extras.application_types import (
    CustomCodeBuilderApplicationTypeMixin,
)
from baserow.contrib.builder_extras.models import BuilderCustomScript
from baserow.core.deferred_callbacks import deferred_callback_context
from baserow.core.registries import ImportExportConfig, application_type_registry


def builder_type():
    return application_type_registry.get("builder")


def test_application_type_is_extended():
    assert isinstance(builder_type(), CustomCodeBuilderApplicationTypeMixin)
    # The type is still the builder.
    assert builder_type().type == "builder"
    assert "pages" in builder_type().serializer_field_names


@pytest.mark.django_db
def test_create_and_update_application_with_custom_code(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    workspace = data_fixture.create_workspace(user=user)

    response = api_client.post(
        reverse("api:applications:list", kwargs={"workspace_id": workspace.id}),
        {
            "name": "App",
            "type": "builder",
            "custom_code": {"css": "a{}", "js": "let a;"},
            "head_html": "  <meta name='x'>  ",
            "scripts": [
                {"type": "stylesheet", "url": "https://example.com/a.css"},
                {
                    "type": "javascript",
                    "url": "https://example.com/b.js",
                    "load_type": "defer",
                    "crossorigin": "anonymous",
                },
            ],
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["custom_code"] == {"css": "a{}", "js": "let a;"}
    assert body["head_html"] == "  <meta name='x'>  "
    assert [s["url"] for s in body["scripts"]] == [
        "https://example.com/a.css",
        "https://example.com/b.js",
    ]
    assert body["scripts"][1]["load_type"] == "defer"

    # Partial update only replaces the given parts, scripts wholesale.
    response = api_client.patch(
        reverse("api:applications:item", kwargs={"application_id": body["id"]}),
        {
            "custom_code": {"css": "b{}"},
            "scripts": [{"type": "javascript", "url": "https://example.com/c.js"}],
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["custom_code"] == {"css": "b{}", "js": "let a;"}
    assert body["head_html"] == "  <meta name='x'>  "
    assert [s["url"] for s in body["scripts"]] == ["https://example.com/c.js"]
    assert BuilderCustomScript.objects.count() == 1


@pytest.mark.django_db
def test_public_serializer_hides_head_html(data_fixture):

    builder = data_fixture.create_builder_application()
    builder.custom_code.html = "<script>x</script>"
    builder.custom_code.css = "a{}"
    builder.custom_code.save()
    BuilderCustomScript.objects.create(builder=builder, url="https://e.com/a.js")

    data = PublicPolymorphicApplicationResponseSerializer(builder).data
    assert data["has_head_html"] is True
    assert "head_html" not in data
    assert data["custom_code"] == {"css": "a{}", "js": ""}
    assert len(data["scripts"]) == 1

    builder.untrusted_content = True
    builder.save()
    builder.refresh_from_db()
    data = PublicPolymorphicApplicationResponseSerializer(builder).data
    assert data["has_head_html"] is False
    assert data["custom_code"] == {"css": "", "js": ""}
    assert data["scripts"] == []


@pytest.mark.django_db
def test_export_import_reports_active_content(data_fixture):
    builder = data_fixture.create_builder_application()
    builder.custom_code.css = "a{}"
    builder.custom_code.js = ""
    builder.custom_code.html = "<meta>"
    builder.custom_code.save()
    BuilderCustomScript.objects.create(
        builder=builder, order=0, type="stylesheet", url="https://e.com/a.css"
    )
    BuilderCustomScript.objects.create(
        builder=builder,
        order=1,
        type="javascript",
        url="https://e.com/b.js",
        load_type="async",
    )

    config = ImportExportConfig(include_permission_data=False)
    serialized = builder_type().export_serialized(builder, config)
    assert serialized["custom_code"] == {"css": "a{}", "js": "", "html": "<meta>"}
    assert serialized["scripts"] == [
        {
            "type": "stylesheet",
            "url": "https://e.com/a.css",
            "load_type": "",
            "crossorigin": "",
        },
        {
            "type": "javascript",
            "url": "https://e.com/b.js",
            "load_type": "async",
            "crossorigin": "",
        },
    ]

    with deferred_callback_context():
        imported = builder_type().import_serialized(
            builder.workspace, serialized, config, {}
        )
    imported.refresh_from_db()
    assert imported.untrusted_content is True
    kinds = [entry["type"] for entry in imported.import_report]
    assert kinds == [
        "custom_css",
        "custom_html",
        "external_stylesheet",
        "external_script",
    ]
    assert imported.custom_code.css == "a{}"
    assert [s.url for s in imported.scripts.all()] == [
        "https://e.com/a.css",
        "https://e.com/b.js",
    ]


@pytest.mark.django_db
def test_import_requires_html_string(data_fixture):
    builder = data_fixture.create_builder_application()
    config = ImportExportConfig(include_permission_data=False)
    serialized = builder_type().export_serialized(builder, config)
    serialized["custom_code"]["html"] = {"not": "a string"}
    with pytest.raises(ValueError, match="Custom HTML must be a string."):
        builder_type().import_serialized(builder.workspace, serialized, config, {})


@pytest.mark.django_db
def test_duplicate_is_not_untrusted(data_fixture):
    builder = data_fixture.create_builder_application()
    builder.custom_code.js = "alert(1)"
    builder.custom_code.save()
    config = ImportExportConfig(include_permission_data=False, is_duplicate=True)
    serialized = builder_type().export_serialized(builder, config)
    with deferred_callback_context():
        imported = builder_type().import_serialized(
            builder.workspace, serialized, config, {}
        )
    imported.refresh_from_db()
    assert imported.untrusted_content is False
    assert imported.custom_code.js == "alert(1)"


def public_url(name, builder_id):
    return reverse(f"api:builder_extras:{name}", kwargs={"builder_id": builder_id})


@pytest.fixture
def published(data_fixture):
    user = data_fixture.create_user()
    draft = data_fixture.create_builder_application(user=user)
    published = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(builder=draft, published_to=published)
    for builder in (draft, published):
        builder.custom_code.css = "body{color:red}"
        builder.custom_code.js = "console.log(1)"
        builder.custom_code.html = "<meta name='a'>"
        builder.custom_code.save()
    return user, draft, published


@pytest.mark.django_db
def test_public_endpoints(api_client, published):
    _, draft, published_builder = published

    response = api_client.get(public_url("public_css", published_builder.id))
    assert response.status_code == HTTP_200_OK
    assert response["Content-Type"] == "text/css; charset=utf-8"
    assert response.content == b"body{color:red}"

    response = api_client.get(public_url("public_js", published_builder.id))
    assert response["Content-Type"] == "application/javascript"
    assert response.content == b"console.log(1)"

    response = api_client.get(public_url("public_html", published_builder.id))
    assert response.json() == {"html": "<meta name='a'>"}
    assert response["Cache-Control"] == "no-store"

    # The draft is not served publicly.
    for name in ("public_css", "public_js", "public_html"):
        response = api_client.get(public_url(name, draft.id))
        assert response.status_code in (HTTP_401_UNAUTHORIZED, HTTP_404_NOT_FOUND)


@pytest.mark.django_db
def test_public_endpoints_never_serve_untrusted_code(api_client, published):
    _, _, published_builder = published
    published_builder.untrusted_content = True
    published_builder.save()
    for name in ("public_css", "public_js", "public_html"):
        response = api_client.get(public_url(name, published_builder.id))
        assert response.status_code == HTTP_404_NOT_FOUND

    response = api_client.get(public_url("public_css", 999999))
    assert response.status_code == HTTP_404_NOT_FOUND


def preview_url(kind, builder_id):
    return reverse(
        f"api:builder:preview:custom_code_{kind}", kwargs={"builder_id": builder_id}
    )


def authenticate_preview(api_client, builder, user):
    handler = BuilderPreviewGrantHandler()
    _, session = handler.exchange_token(handler.create_grant(builder, user))
    api_client.cookies[get_builder_preview_cookie_name()] = session


@pytest.mark.django_db
def test_preview_endpoints(api_client, published):
    user, draft, published_builder = published

    # Without a preview session nothing is served.
    response = api_client.get(preview_url("css", draft.id))
    assert response.status_code != HTTP_200_OK

    authenticate_preview(api_client, draft, user)
    response = api_client.get(preview_url("css", draft.id))
    assert response.status_code == HTTP_200_OK
    assert response.content == b"body{color:red}"
    assert api_client.get(preview_url("js", draft.id)).content == b"console.log(1)"
    assert api_client.get(preview_url("html", draft.id)).json() == {
        "html": "<meta name='a'>"
    }

    draft.untrusted_content = True
    draft.save()
    for kind in ("css", "js", "html"):
        assert (
            api_client.get(preview_url(kind, draft.id)).status_code
            == HTTP_404_NOT_FOUND
        )
