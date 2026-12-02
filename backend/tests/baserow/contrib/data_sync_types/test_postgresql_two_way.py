from django.conf import settings
from django.db import connection

import pytest

from baserow.contrib.data_sync_types.postgresql import TwoWayPostgreSQLDataSyncType
from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import (
    DataSyncSyncedProperty,
    PostgreSQLDataSync,
)
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.contrib.database.rows.handler import RowHandler


def _create(data_fixture, table_name, two_way=True, properties=None):
    default_database = settings.DATABASES["default"]
    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Test",
        type_name="postgresql",
        synced_properties=properties or ["id", "text_col", "int_col"],
        two_way_sync=two_way,
        postgresql_host=default_database["HOST"],
        postgresql_username=default_database["USER"],
        postgresql_password=default_database["PASSWORD"],
        postgresql_port=default_database["PORT"],
        postgresql_database=default_database["NAME"],
        postgresql_table=table_name,
        postgresql_sslmode=default_database["OPTIONS"].get("sslmode", "prefer"),
    )
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    return user, handler, data_sync


def _field_ids(data_sync):
    return {
        p.key: p.field_id
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }


def _select(table_name, columns="id, text_col, int_col"):
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {columns} FROM {table_name} ORDER BY id")  # noqa: S608
        return cursor.fetchall()


@pytest.mark.django_db(transaction=True)
def test_postgresql_type_supports_realtime_push():
    data_sync_type = data_sync_type_registry.get("postgresql")
    assert isinstance(data_sync_type, TwoWayPostgreSQLDataSyncType)
    assert data_sync_type.two_way_sync_strategy_type == "realtime_push"


@pytest.mark.django_db(transaction=True)
def test_create_rows_returns_generated_primary(
    data_fixture, create_postgresql_test_table
):
    user, handler, data_sync = _create(data_fixture, create_postgresql_test_table)
    ids = _field_ids(data_sync)
    data_sync_type = data_sync_type_registry.get("postgresql")
    data_sync = data_sync.specific

    result = data_sync_type.create_rows(
        [
            {
                "id": 100,
                f"field_{ids['text_col']}": "a",
                f"field_{ids['int_col']}": "1",
            },
            {
                "id": 101,
                f"field_{ids['text_col']}": "b",
                f"field_{ids['int_col']}": None,
            },
        ],
        data_sync,
    )
    rows = _select(create_postgresql_test_table)
    assert [r[1:] for r in rows[-2:]] == [("a", 1), ("b", None)]
    assert result == [
        {"id": 100, f"field_{ids['id']}": rows[-2][0]},
        {"id": 101, f"field_{ids['id']}": rows[-1][0]},
    ]
    assert data_sync_type.create_rows([], data_sync) is None


@pytest.mark.django_db(transaction=True)
def test_update_rows_case_query_for_multiple_rows_and_fields(
    data_fixture, create_postgresql_test_table
):
    user, handler, data_sync = _create(data_fixture, create_postgresql_test_table)
    ids = _field_ids(data_sync)
    data_sync_type = data_sync_type_registry.get("postgresql")
    data_sync = data_sync.specific
    first, second = _select(create_postgresql_test_table)

    data_sync_type.update_rows(
        [
            {
                f"field_{ids['id']}": first[0],
                f"field_{ids['text_col']}": "changed 1",
                f"field_{ids['int_col']}": "11",
            },
            {
                f"field_{ids['id']}": second[0],
                f"field_{ids['text_col']}": "changed 2",
                f"field_{ids['int_col']}": "22",
            },
            # Rows without a primary are skipped, the creation could have failed.
            {f"field_{ids['id']}": None, f"field_{ids['text_col']}": "skipped"},
            {f"field_{ids['id']}": "", f"field_{ids['text_col']}": "skipped"},
        ],
        data_sync,
        [ids["text_col"], ids["int_col"]],
    )
    rows = _select(create_postgresql_test_table)
    assert rows == [(first[0], "changed 1", 11), (second[0], "changed 2", 22)]

    # Only the updated fields are written.
    data_sync_type.update_rows(
        [
            {
                f"field_{ids['id']}": first[0],
                f"field_{ids['text_col']}": "only text",
                f"field_{ids['int_col']}": "999",
            }
        ],
        data_sync,
        [ids["text_col"]],
    )
    rows = _select(create_postgresql_test_table)
    assert rows[0] == (first[0], "only text", 11)
    assert rows[1] == (second[0], "changed 2", 22)


@pytest.mark.django_db(transaction=True)
def test_delete_rows(data_fixture, create_postgresql_test_table):
    user, handler, data_sync = _create(data_fixture, create_postgresql_test_table)
    ids = _field_ids(data_sync)
    data_sync_type = data_sync_type_registry.get("postgresql")
    data_sync = data_sync.specific
    first, second = _select(create_postgresql_test_table)

    data_sync_type.delete_rows(
        [{f"field_{ids['id']}": first[0]}, {f"field_{ids['id']}": None}], data_sync
    )
    assert [r[0] for r in _select(create_postgresql_test_table)] == [second[0]]
    # Nothing to delete is fine.
    data_sync_type.delete_rows([{f"field_{ids['id']}": None}], data_sync)


@pytest.mark.django_db(transaction=True)
def test_missing_unique_primary_and_database_errors(
    data_fixture, create_postgresql_test_table
):
    user, handler, data_sync = _create(data_fixture, create_postgresql_test_table)
    data_sync_type = data_sync_type_registry.get("postgresql")
    data_sync = data_sync.specific

    DataSyncSyncedProperty.objects.filter(data_sync=data_sync).update(
        unique_primary=False
    )
    with pytest.raises(SyncError, match="No unique primary defined."):
        data_sync_type.delete_rows([{"id": 1}], data_sync)
    DataSyncSyncedProperty.objects.filter(data_sync=data_sync, key="id").update(
        unique_primary=True
    )

    # A column that doesn't exist maps to the generic database error.
    DataSyncSyncedProperty.objects.filter(data_sync=data_sync, key="text_col").update(
        key="does_not_exist"
    )
    ids = _field_ids(data_sync)
    with pytest.raises(SyncError, match="A database error occurred"):
        data_sync_type.update_rows(
            [{f"field_{ids['id']}": 1, f"field_{ids['does_not_exist']}": "x"}],
            data_sync,
            [ids["does_not_exist"]],
        )

    PostgreSQLDataSync.objects.filter(id=data_sync.id).update(postgresql_port=1)
    data_sync.refresh_from_db()
    with pytest.raises(SyncError, match="Could not connect to the PostgreSQL"):
        data_sync_type.delete_rows([{f"field_{ids['id']}": 1}], data_sync.specific)


@pytest.mark.django_db(transaction=True)
def test_two_way_end_to_end(data_fixture, create_postgresql_test_table):
    user, handler, data_sync = _create(data_fixture, create_postgresql_test_table)
    ids = _field_ids(data_sync)
    table = data_sync.table
    model = table.get_model()
    first = model.objects.order_by("id").first()
    first_pk = getattr(first, f"field_{ids['id']}")

    # The synced fields can be edited, except the unique primary.
    id_field = table.field_set.get(id=ids["id"])
    text_field = table.field_set.get(id=ids["text_col"])
    assert id_field.read_only is True
    assert text_field.read_only is False

    RowHandler().update_row_by_id(
        user, table, first.id, {f"field_{ids['text_col']}": "edited in baserow"}
    )
    rows = _select(create_postgresql_test_table)
    assert rows[0][0] == first_pk
    assert rows[0][1] == "edited in baserow"

    RowHandler().delete_row_by_id(user, table, first.id)
    assert all(r[0] != first_pk for r in _select(create_postgresql_test_table))

    # A created row is pushed and the generated primary written back.
    new_row = RowHandler().create_row(
        user, table, {f"field_{ids['text_col']}": "from baserow"}
    )
    rows = _select(create_postgresql_test_table)
    assert rows[-1][1] == "from baserow"
    new_row = table.get_model().objects.get(id=new_row.id)
    assert getattr(new_row, f"field_{ids['id']}") == rows[-1][0]
