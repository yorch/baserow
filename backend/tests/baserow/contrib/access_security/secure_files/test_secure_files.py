import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import urlparse

from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.test.utils import override_settings
from django.urls import reverse

import pytest
from freezegun import freeze_time
from rest_framework_simplejwt.tokens import RefreshToken

from baserow.contrib.access_security.secure_files.constants import (
    CONTENT_SECURITY_POLICY,
    SECURE_FILE_SALT,
)
from baserow.contrib.access_security.secure_files.exceptions import (
    SecureFileServeException,
)
from baserow.contrib.access_security.secure_files.handler import (
    SecureFileServeHandler,
)
from baserow.contrib.access_security.secure_files.signing import (
    sign_file,
    unsign_file,
)
from baserow.contrib.access_security.secure_files.storage import (
    build_secure_storage_class,
)
from baserow.core.context import clear_current_workspace_id, set_current_workspace_id
from baserow.core.storage import get_default_storage
from baserow.core.user.handler import UserHandler
from baserow.core.user.utils import generate_session_tokens_for_user

DISABLED = {"BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION": "DISABLED"}
SIGNED_IN = {"BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION": "SIGNED_IN"}
WORKSPACE_ACCESS = {
    "BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION": "WORKSPACE_ACCESS"
}


def save_file(name="user_files/hello.txt", content=b"hello"):
    return get_default_storage().save(
        f"{uuid.uuid4().hex}/{name.rsplit('/', 1)[-1]}", ContentFile(content)
    )


def download_url(signed):
    return reverse("api:access_security_files:download", kwargs={"signed_data": signed})


@pytest.mark.django_db
def test_sign_and_unsign_roundtrip():
    signed = sign_file("a/b.txt", 5)
    assert unsign_file(signed) == {"name": "a/b.txt", "workspace_id": 5}
    assert unsign_file(sign_file("a/b.txt", None))["workspace_id"] is None


def test_tampered_and_malformed_payloads():
    signed = sign_file("a/b.txt", 5)
    with pytest.raises(BadSignature):
        unsign_file(signed[:-2] + "xx")
    with pytest.raises(BadSignature):
        unsign_file("not signed")
    # Signed with the right salt but not what sign_file makes.
    malformed = TimestampSigner(salt=SECURE_FILE_SALT).sign_object(["a", "b"])
    with pytest.raises(BadSignature):
        unsign_file(malformed)
    wrong_salt = TimestampSigner(salt="other").sign_object(
        {"name": "a", "workspace_id": None}
    )
    with pytest.raises(BadSignature):
        unsign_file(wrong_salt)


@override_settings(BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS=60)
def test_links_expire():
    with freeze_time("2026-01-01 12:00:00"):
        signed = sign_file("a/b.txt", None)
    with freeze_time("2026-01-01 12:00:30"):
        assert unsign_file(signed)["name"] == "a/b.txt"
    with freeze_time("2026-01-01 12:02:00"):
        with pytest.raises(SignatureExpired):
            unsign_file(signed)


@override_settings(BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS=None)
def test_links_never_expire_without_a_limit():
    with freeze_time("2020-01-01"):
        signed = sign_file("a/b.txt", None)
    assert unsign_file(signed)["name"] == "a/b.txt"


@pytest.mark.parametrize(
    "path",
    [
        "django.core.files.storage.FileSystemStorage",
        "storages.backends.s3boto3.S3Boto3Storage",
        "storages.backends.gcloud.GoogleCloudStorage",
        "storages.backends.azure_storage.AzureStorage",
    ],
)
def test_storage_extends_the_configured_backend(path):
    from django.utils.module_loading import import_string

    storage_class = build_secure_storage_class(path)
    assert issubclass(storage_class, import_string(path))


@override_settings(PUBLIC_BACKEND_URL="https://backend.example.com")
def test_storage_url_is_a_signed_backend_link():
    storage = build_secure_storage_class(
        "django.core.files.storage.FileSystemStorage"
    )()
    assert isinstance(storage, FileSystemStorage)

    url = storage.url("user_files/a.txt")
    parsed = urlparse(url)
    assert parsed.scheme == "https" and parsed.netloc == "backend.example.com"
    assert parsed.path.startswith("/api/secure-files/")
    signed = parsed.path.removeprefix("/api/secure-files/")
    assert unsign_file(signed) == {"name": "user_files/a.txt", "workspace_id": None}

    set_current_workspace_id(42)
    try:
        signed = urlparse(storage.url("x.txt")).path.removeprefix("/api/secure-files/")
    finally:
        clear_current_workspace_id()
    assert unsign_file(signed)["workspace_id"] == 42


@pytest.mark.django_db
def test_handler_without_permission_checks():
    path = save_file()
    with override_settings(**DISABLED):
        secure_file = SecureFileServeHandler.extract_file_info_or_raise(
            None, sign_file(path, None)
        )
        assert secure_file.name == "hello.txt"
        assert secure_file.open().read() == b"hello"

        with pytest.raises(SecureFileServeException, match="Invalid signature"):
            SecureFileServeHandler.extract_file_info_or_raise(None, "garbage")
        with pytest.raises(SecureFileServeException, match="File does not exist"):
            SecureFileServeHandler.extract_file_info_or_raise(
                None, sign_file("missing/file.txt", None)
            )


@pytest.mark.django_db
@override_settings(BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS=10)
def test_handler_reports_expired_links():
    path = save_file()
    with freeze_time("2026-01-01"):
        signed = sign_file(path, None)
    with pytest.raises(SecureFileServeException, match="File expired"):
        SecureFileServeHandler.extract_file_info_or_raise(None, signed)


@pytest.mark.django_db
def test_handler_permission_modes(data_fixture):
    from django.contrib.auth.models import AnonymousUser

    member = data_fixture.create_user()
    outsider = data_fixture.create_user()
    staff = data_fixture.create_user(is_staff=True)
    workspace = data_fixture.create_workspace(user=member)
    trashed = data_fixture.create_workspace(user=member, trashed=True)
    path = save_file()

    def check(user, workspace_id):
        return SecureFileServeHandler.extract_file_info_or_raise(
            user, sign_file(path, workspace_id)
        )

    with override_settings(**SIGNED_IN):
        with pytest.raises(SecureFileServeException, match="not authenticated"):
            check(AnonymousUser(), workspace.id)
        assert check(outsider, workspace.id)
        assert check(outsider, None)

    with override_settings(**WORKSPACE_ACCESS):
        with pytest.raises(SecureFileServeException, match="not authenticated"):
            check(AnonymousUser(), workspace.id)
        with pytest.raises(SecureFileServeException, match="Can't access"):
            check(outsider, workspace.id)
        assert check(member, workspace.id)
        # Staff are only exempt for files without a workspace.
        assert check(staff, None)
        with pytest.raises(SecureFileServeException, match="Workspace id"):
            check(outsider, None)
        with pytest.raises(SecureFileServeException, match="Can't access"):
            check(staff, workspace.id)
        with pytest.raises(SecureFileServeException):
            check(member, trashed.id)
        with pytest.raises(SecureFileServeException):
            check(member, 999999)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name,disposition_start",
    [
        ("a.png", "inline"),
        ("a.pdf", "inline"),
        ("a.txt", "inline"),
        ("a.jpg", "inline"),
        ("a.html", "attachment"),
        ("a.svg", "attachment"),
        ("a.csv", "attachment"),
        ("a.json", "attachment"),
        ("a.tar.gz", "attachment"),
        ("noextension", "attachment"),
    ],
)
def test_content_disposition(api_client, name, disposition_start):
    path = save_file(name)
    response = api_client.get(download_url(sign_file(path, None)))
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith(disposition_start)
    assert response["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert b"".join(response.streaming_content) == b"hello"


@pytest.mark.django_db
def test_dl_parameter_forces_a_download(api_client):
    path = save_file("a.png")
    response = api_client.get(download_url(sign_file(path, None)), {"dl": "mine.png"})
    assert response["Content-Disposition"].startswith("attachment")
    assert "mine.png" in response["Content-Disposition"]
    response = api_client.get(download_url(sign_file(path, None)), {"dl": ""})
    assert response["Content-Disposition"].startswith("inline")


@pytest.mark.django_db
def test_invalid_links_share_one_error(api_client):
    for signed in ("garbage", sign_file("missing.txt", None)):
        response = api_client.get(download_url(signed))
        assert response.status_code == 403
        assert response.json()["error"] == "ERROR_SECURE_FILE_SERVE_EXCEPTION"


@pytest.mark.django_db
def test_session_cookie_authentication(api_client, data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    path = save_file()
    url = download_url(sign_file(path, workspace.id))

    with override_settings(**WORKSPACE_ACCESS):
        # No cookie.
        assert api_client.get(url).status_code in (401, 403)

        tokens = generate_session_tokens_for_user(user, include_refresh_token=True)
        api_client.cookies["user_session"] = tokens["user_session"]
        assert api_client.get(url).status_code == 200

        # Tampered cookie.
        api_client.cookies["user_session"] = tokens["user_session"][:-3] + "abc"
        assert api_client.get(url).status_code in (401, 403)
        api_client.cookies["user_session"] = tokens["user_session"]

        # Inactive user.
        user.is_active = False
        user.save()
        assert api_client.get(url).status_code in (401, 403)
        user.is_active = True
        user.save()
        assert api_client.get(url).status_code == 200

        # Password changed after the cookie was signed.
        user.profile.last_password_change = datetime.now(tz=timezone.utc) + timedelta(
            hours=1
        )
        user.profile.save()
        assert api_client.get(url).status_code in (401, 403)
        user.profile.last_password_change = None
        user.profile.save()

        # Logged out.
        UserHandler().revoke_refresh_token_session(
            RefreshToken(tokens["refresh_token"])
        )
        assert api_client.get(url).status_code in (401, 403)


@pytest.mark.django_db
def test_exported_files_are_served_in_the_workspace_of_the_job(data_fixture):
    from baserow.contrib.access_security.models import AuditLogExportJob

    admin = data_fixture.create_user()
    staff = data_fixture.create_user(is_staff=True)
    workspace = data_fixture.create_workspace(user=admin)
    admin_job = AuditLogExportJob.objects.create(
        user=admin, filter_workspace_id=workspace.id, exported_file_name="a.csv"
    )
    staff_job = AuditLogExportJob.objects.create(
        user=staff, filter_workspace_id=workspace.id, exported_file_name="a.csv"
    )
    assert admin_job.workspace_id == workspace.id
    assert staff_job.workspace_id is None

    storage_class = build_secure_storage_class(
        "django.core.files.storage.FileSystemStorage"
    )
    with patch("baserow.core.storage.get_default_storage", lambda: storage_class()):
        signed = admin_job.url.rsplit("/", 1)[-1]
        assert unsign_file(signed)["workspace_id"] == workspace.id
        signed = staff_job.url.rsplit("/", 1)[-1]
        assert unsign_file(signed)["workspace_id"] is None
