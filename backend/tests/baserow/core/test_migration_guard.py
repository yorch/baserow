from django.core.management import CommandError
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.db.models.signals import pre_migrate

import pytest

from baserow.core.migration_guard import (
    find_legacy_edition_app_labels,
    refuse_legacy_database,
)


@pytest.mark.django_db
def test_guard_allows_fresh_database():
    assert find_legacy_edition_app_labels() == []
    refuse_legacy_database()


@pytest.mark.django_db
@pytest.mark.parametrize("label", ["baserow_premium", "baserow_enterprise"])
def test_guard_refuses_database_with_legacy_edition_migrations(label):
    MigrationRecorder(connection).record_applied(label, "0001_initial")

    assert find_legacy_edition_app_labels() == [label]
    with pytest.raises(CommandError) as exc:
        refuse_legacy_database()
    assert "fresh" in str(exc.value)
    assert label in str(exc.value)


@pytest.mark.django_db
def test_guard_is_connected_to_pre_migrate_of_core():
    receivers = [r[1]() for r in pre_migrate.receivers if r[1]() is not None]
    assert refuse_legacy_database in receivers
