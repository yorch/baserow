from unittest.mock import patch

from django.test.utils import override_settings
from django.urls import reverse

import pytest
from itsdangerous import URLSafeTimedSerializer
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.database.api.export.serializers import (
    SUPPORTED_EXPORT_CHARSETS,
)
from baserow.contrib.database.api.export.views import _validate_options
from baserow.contrib.database.export.models import ExportJob
from baserow.contrib.database.export.registries import table_exporter_registry
from baserow.contrib.export_types.signers import (
    export_job_id_to_token,
    token_to_export_job_id,
)


def test_exporter_types_are_registered():
    for exporter_type, extension in [
        ("json", ".json"),
        ("xml", ".xml"),
        ("excel", ".xlsx"),
        ("file", ".zip"),
    ]:
        exporter = table_exporter_registry.get(exporter_type)
        assert exporter.file_extension == extension
        assert exporter.can_export_table is True
        assert exporter.supported_views == ["grid"]
        assert exporter.option_serializer_class is not None
        assert exporter.queryset_serializer_class is not None


def test_option_defaults():
    base = {"exporter_type": "json"}
    json_options = _validate_options(base)
    assert json_options["export_charset"] == "utf-8"
    assert json_options["include_row_id"] is True
    assert json_options["include_primary_field"] is True
    assert "excel_include_header" not in json_options

    assert _validate_options({"exporter_type": "xml"})["include_row_id"] is True
    assert _validate_options({"exporter_type": "excel"})["excel_include_header"] is True
    assert _validate_options({"exporter_type": "file"})["organize_files"] is True
    assert (
        _validate_options({"exporter_type": "excel", "excel_include_header": False})[
            "excel_include_header"
        ]
        is False
    )
    assert (
        _validate_options({"exporter_type": "file", "organize_files": False})[
            "organize_files"
        ]
        is False
    )


def test_charsets_are_converted_to_python_names():
    options = _validate_options(
        {"exporter_type": "json", "export_charset": "windows-874"}
    )
    assert options["export_charset"] == "cp874"
    assert ("windows-874", "cp874") in SUPPORTED_EXPORT_CHARSETS


@pytest.mark.django_db
@pytest.mark.parametrize("exporter_type", ["json", "xml", "excel", "file"])
def test_create_export_job_through_the_api(data_fixture, api_client, exporter_type):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, primary=True)
    view = data_fixture.create_grid_view(table=table)

    response = api_client.post(
        reverse("api:database:export:export_table", kwargs={"table_id": table.id}),
        data={"exporter_type": exporter_type, "view_id": view.id},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    assert response.status_code == HTTP_200_OK, response.json()
    job = ExportJob.objects.get()
    assert response.json()["id"] == job.id
    assert response.json()["exporter_type"] == exporter_type
    assert job.export_options["export_charset"] == "utf-8"
    if exporter_type == "excel":
        assert job.export_options["excel_include_header"] is True
    if exporter_type == "file":
        assert job.export_options["organize_files"] is True


@pytest.mark.django_db
def test_export_of_unsupported_view_type_is_refused(data_fixture, api_client):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    gallery = data_fixture.create_gallery_view(table=table)

    response = api_client.post(
        reverse("api:database:export:export_table", kwargs={"table_id": table.id}),
        data={"exporter_type": "json", "view_id": gallery.id},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE"


@pytest.mark.django_db
def test_unknown_exporter_type_is_refused(data_fixture, api_client):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)

    response = api_client.post(
        reverse("api:database:export:export_table", kwargs={"table_id": table.id}),
        data={"exporter_type": "pdf"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


def test_signer_round_trip_and_tampering():
    token = export_job_id_to_token(42)
    assert token_to_export_job_id(token) == 42

    from itsdangerous import BadData

    with pytest.raises(BadData):
        token_to_export_job_id(token + "x")
    with pytest.raises(BadData):
        token_to_export_job_id("garbage")
    with pytest.raises(BadData):
        token_to_export_job_id("42")
    # A token signed with another salt, for another purpose, isn't accepted.
    from django.conf import settings

    other = URLSafeTimedSerializer(settings.SECRET_KEY, "something-else").dumps(42)
    with pytest.raises(BadData):
        token_to_export_job_id(other)


def public_export_url(view):
    return reverse("api:export_types:export_public_view", kwargs={"slug": view.slug})


def public_job_url(token):
    return reverse("api:export_types:get_public_view_export", kwargs={"job_id": token})


@pytest.mark.django_db
@pytest.mark.parametrize("exporter_type", ["json", "xml", "excel", "file"])
def test_anonymous_can_export_a_publicly_exportable_view(
    data_fixture, api_client, exporter_type
):
    table = data_fixture.create_database_table()
    data_fixture.create_text_field(table=table, primary=True)
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )

    response = api_client.post(
        public_export_url(view),
        data={"exporter_type": exporter_type},
        format="json",
    )

    assert response.status_code == HTTP_200_OK, response.json()
    job = ExportJob.objects.get()
    assert job.user is None
    assert job.view_id == view.id
    body = response.json()
    # The id is replaced by a signed token.
    assert body["id"] != job.id
    assert token_to_export_job_id(body["id"]) == job.id
    assert body["exporter_type"] == exporter_type
    assert body["state"] == "pending"

    response = api_client.get(public_job_url(body["id"]))

    assert response.status_code == HTTP_200_OK
    assert token_to_export_job_id(response.json()["id"]) == job.id
    assert response.json()["exporter_type"] == exporter_type


@pytest.mark.django_db
def test_public_export_ignores_the_view_id_of_the_body(data_fixture, api_client):
    table = data_fixture.create_database_table()
    data_fixture.create_text_field(table=table, primary=True)
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )
    other_view = data_fixture.create_grid_view(table=table)

    response = api_client.post(
        public_export_url(view),
        data={"exporter_type": "json", "view_id": other_view.id},
        format="json",
    )

    assert response.status_code == HTTP_200_OK
    assert ExportJob.objects.get().view_id == view.id


@pytest.mark.django_db
def test_public_export_refused_when_export_is_not_allowed(data_fixture, api_client):
    table = data_fixture.create_database_table()
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=False
    )

    response = api_client.post(
        public_export_url(view), data={"exporter_type": "json"}, format="json"
    )

    assert response.status_code == HTTP_403_FORBIDDEN
    assert response.json()["error"] == "ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED"
    assert ExportJob.objects.count() == 0


@pytest.mark.django_db
def test_public_export_refused_when_view_is_not_public(data_fixture, api_client):
    table = data_fixture.create_database_table()
    view = data_fixture.create_grid_view(
        table=table, public=False, allow_public_export=True
    )

    response = api_client.post(
        public_export_url(view), data={"exporter_type": "json"}, format="json"
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_VIEW_DOES_NOT_EXIST"

    # Not even a member of the workspace can use the anonymous export.
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    view = data_fixture.create_grid_view(
        table=table, public=False, allow_public_export=True
    )
    response = api_client.post(
        public_export_url(view),
        data={"exporter_type": "json"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert ExportJob.objects.count() == 0


@pytest.mark.django_db
def test_public_export_unknown_view_and_bad_options(data_fixture, api_client):
    response = api_client.post(
        reverse("api:export_types:export_public_view", kwargs={"slug": "nope"}),
        data={"exporter_type": "json"},
        format="json",
    )
    assert response.status_code == HTTP_404_NOT_FOUND

    table = data_fixture.create_database_table()
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )
    response = api_client.post(
        public_export_url(view), data={"exporter_type": "pdf"}, format="json"
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_public_export_of_a_password_protected_view_requires_authorization(
    data_fixture, api_client
):
    table = data_fixture.create_database_table()
    data_fixture.create_text_field(table=table, primary=True)
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )
    view.set_password("a password")
    view.save()

    response = api_client.post(
        public_export_url(view), data={"exporter_type": "json"}, format="json"
    )

    assert response.status_code == HTTP_401_UNAUTHORIZED
    assert response.json()["error"] == "ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"
    assert ExportJob.objects.count() == 0


@pytest.mark.django_db
def test_public_export_job_stops_after_password_or_slug_change(
    data_fixture, api_client
):
    from baserow.contrib.database.export.handler import ExportHandler
    from baserow.contrib.database.views.handler import ViewHandler

    table = data_fixture.create_database_table()
    data_fixture.create_text_field(table=table, primary=True)
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )
    view.set_password("a password")
    view.save()
    token = ViewHandler().encode_public_view_token(view)

    response = api_client.post(
        public_export_url(view),
        data={"exporter_type": "json"},
        format="json",
        HTTP_BASEROW_VIEW_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    job = ExportJob.objects.get()
    assert job.public_view_token_hash is not None
    assert job.public_view_token_hash != token

    # Changing the password fails the queued job when it runs.
    view.set_password("a new password")
    view.save()
    ExportHandler().run_export_job(job)
    job.refresh_from_db()
    assert job.state == "failed"

    # Changing the slug also fails a queued job.
    response = api_client.post(
        public_export_url(view),
        data={"exporter_type": "json"},
        format="json",
        HTTP_BASEROW_VIEW_AUTHORIZATION=f"JWT {ViewHandler().encode_public_view_token(view)}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    job = ExportJob.objects.exclude(id=job.id).get()
    view.slug = "a-new-link"
    view.save()
    ExportHandler().run_export_job(job)
    job.refresh_from_db()
    assert job.state == "failed"


@pytest.mark.django_db
def test_public_export_job_endpoint_errors(data_fixture, api_client):
    # Tampered, malformed and unsigned ids.
    for job_id in ["garbage", "1", "abc.def.ghi"]:
        response = api_client.get(public_job_url(job_id))
        assert response.status_code == HTTP_404_NOT_FOUND
        assert response.json()["error"] == "ERROR_EXPORT_JOB_DOES_NOT_EXIST"

    # A valid signature of a job that has a user isn't reachable anonymously.
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    job = ExportJob.objects.create(
        user=user,
        table=table,
        exporter_type="json",
        state="pending",
        export_options={},
    )
    response = api_client.get(public_job_url(export_job_id_to_token(job.id)))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_EXPORT_JOB_DOES_NOT_EXIST"

    # A signed id of a job that doesn't exist.
    response = api_client.get(public_job_url(export_job_id_to_token(99999)))
    assert response.status_code == HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_public_export_job_token_expires(data_fixture, api_client):
    table = data_fixture.create_database_table()
    job = ExportJob.objects.create(
        user=None,
        table=table,
        exporter_type="json",
        state="pending",
        export_options={},
    )
    token = export_job_id_to_token(job.id)

    assert api_client.get(public_job_url(token)).status_code == HTTP_200_OK

    with override_settings(EXPORT_FILE_EXPIRE_MINUTES=0):
        with patch("time.time", return_value=__import__("time").time() + 120):
            response = api_client.get(public_job_url(token))
    assert response.status_code == HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_public_export_runs_and_downloads(data_fixture, api_client, run_export):
    """An anonymous job runs without any workspace permission."""

    table = data_fixture.create_database_table()
    text = data_fixture.create_text_field(table=table, primary=True, name="Name")
    view = data_fixture.create_grid_view(
        table=table, public=True, allow_public_export=True
    )
    table.get_model().objects.create(**{f"field_{text.id}": "hello"})

    job, content = run_export(table, view, None, {"exporter_type": "json"})

    assert job.state == "finished"
    assert job.user is None
    assert b'"Name": "hello"' in content
