from types import SimpleNamespace

import pytest

from baserow.contrib.access_security.config.settings.settings import setup
from baserow.contrib.access_security.secure_files.constants import SECURE_STORAGE_PATH


def run_setup(monkeypatch, **env):
    for key in (
        "BASEROW_SERVE_FILES_THROUGH_BACKEND",
        "BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION",
        "BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS",
        "BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES",
        "BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = SimpleNamespace(
        STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}}
    )
    setup(settings)
    return settings


def test_defaults(monkeypatch):
    settings = run_setup(monkeypatch)
    assert settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES == 1440
    assert settings.BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS == 365
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND is False
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION == "DISABLED"
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS is None
    assert settings.STORAGES["default"]["BACKEND"].endswith("FileSystemStorage")


def test_secure_file_serve_settings(monkeypatch):
    settings = run_setup(
        monkeypatch,
        BASEROW_SERVE_FILES_THROUGH_BACKEND="true",
        BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION="workspace_access",
        BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS="3600",
    )
    assert settings.STORAGES["default"]["BACKEND"] == SECURE_STORAGE_PATH
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION == "WORKSPACE_ACCESS"
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS == 3600


@pytest.mark.parametrize("value", ["0", "-5", "abc"])
def test_invalid_expiry_means_never(monkeypatch, value):
    settings = run_setup(
        monkeypatch, BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS=value
    )
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS is None


def test_unknown_permission_falls_back(monkeypatch):
    settings = run_setup(
        monkeypatch, BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION="EVERYONE"
    )
    assert settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION == "DISABLED"


def test_retention_settings(monkeypatch):
    settings = run_setup(
        monkeypatch,
        BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS="30",
        BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES="60",
    )
    assert settings.BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS == 30
    assert settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES == 60
