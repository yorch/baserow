from django.core.management.base import CommandError
from django.db import DEFAULT_DB_ALIAS, connections

# Django apps of the former proprietary editions. A database that applied migrations of
# these apps was created by an upstream install and cannot be migrated by this fork.
LEGACY_EDITION_APP_LABELS = ("baserow_premium", "baserow_enterprise")


def find_legacy_edition_app_labels(using: str = DEFAULT_DB_ALIAS) -> list[str]:
    """
    :param using: The database alias to inspect.
    :return: The labels of the legacy edition apps that have applied migrations
        recorded in the given database. Empty on a fresh database.
    """

    connection = connections[using]
    if "django_migrations" not in connection.introspection.table_names():
        return []

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT app FROM django_migrations WHERE app = ANY(%s)",
            [list(LEGACY_EDITION_APP_LABELS)],
        )
        return sorted(row[0] for row in cursor.fetchall())


def refuse_legacy_database(sender=None, using: str = DEFAULT_DB_ALIAS, **kwargs):
    """
    `pre_migrate` receiver that refuses to migrate a database originating from an
    upstream install of Baserow that had the premium or enterprise apps enabled.

    :raises CommandError: When such a database is detected.
    """

    labels = find_legacy_edition_app_labels(using)
    if not labels:
        return

    raise CommandError(
        "This database contains migrations of "
        f"{', '.join(labels)}, so it was created by an upstream Baserow install "
        "with premium or enterprise features. This fork only supports fresh "
        "installs: its feature apps use different tables, so an in-place upgrade "
        "would orphan your data. Nothing has been changed. To move your data, "
        "export your databases/applications (workspace settings > export "
        "workspace, or the export/import in the admin tools) from the old "
        "installation, start this fork with an empty database and import the "
        "export files there."
    )
