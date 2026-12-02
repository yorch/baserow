from typing import Any, List, Optional

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.postgresql_data_sync_type import (
    PostgreSQLDataSyncType,
)
from baserow.core.psycopg import sql


class TwoWayPostgreSQLDataSyncType(PostgreSQLDataSyncType):
    """
    The core PostgreSQL data sync type extended with the two-way sync. Changes made
    in the synced table are pushed to the source table immediately.
    """

    type = "postgresql"
    two_way_sync_strategy_type = "realtime_push"

    @staticmethod
    def _is_empty(value: Any) -> bool:
        return value is None or value == ""

    def _get_synced_properties(self, data_sync):
        properties = list(
            DataSyncSyncedProperty.objects.filter(data_sync=data_sync).order_by("id")
        )
        primary = [p for p in properties if p.unique_primary]
        if not primary:
            raise SyncError("No unique primary defined. Cannot safely proceed.")
        return properties, primary

    @staticmethod
    def _table_identifier(data_sync):
        return sql.SQL("{}.{}").format(
            sql.Identifier(data_sync.postgresql_schema),
            sql.Identifier(data_sync.postgresql_table),
        )

    def _split_rows_by_primary(self, rows: List[dict], primary) -> List[tuple]:
        """
        Returns tuples of (row, primary values), without the rows that have an empty
        primary. That can happen if the creation of that row in the source failed.
        """

        result = []
        for row in rows:
            values = [row.get(f"field_{p.field_id}") for p in primary]
            if any(self._is_empty(v) for v in values):
                continue
            result.append((row, values))
        return result

    def _where_primary_in(self, primary, count: int):
        columns = sql.SQL(", ").join(sql.Identifier(p.key) for p in primary)
        placeholder = sql.SQL("({})").format(
            sql.SQL(", ").join(sql.Placeholder() for _ in primary)
        )
        return sql.SQL("({}) IN ({})").format(
            columns, sql.SQL(", ").join(placeholder for _ in range(count))
        )

    def create_rows(
        self, serialized_rows: List[dict], data_sync
    ) -> Optional[List[dict]]:
        if not serialized_rows:
            return None

        data_sync = data_sync.specific
        properties, primary = self._get_synced_properties(data_sync)
        columns = [p for p in properties if not p.unique_primary]
        returning = sql.SQL(", ").join(sql.Identifier(p.key) for p in primary)

        with self._connection(data_sync) as cursor:
            table = self._table_identifier(data_sync)
            results = []
            if columns:
                row_placeholder = sql.SQL("({})").format(
                    sql.SQL(", ").join(sql.Placeholder() for _ in columns)
                )
                query = sql.SQL("INSERT INTO {} ({}) VALUES {} RETURNING {}").format(
                    table,
                    sql.SQL(", ").join(sql.Identifier(p.key) for p in columns),
                    sql.SQL(", ").join(row_placeholder for _ in serialized_rows),
                    returning,
                )
                params = [
                    self._to_param(row.get(f"field_{p.field_id}"))
                    for row in serialized_rows
                    for p in columns
                ]
                cursor.execute(query, params)
                returned = cursor.fetchall()
            else:
                returned = []
                query = sql.SQL("INSERT INTO {} DEFAULT VALUES RETURNING {}").format(
                    table, returning
                )
                for _ in serialized_rows:
                    cursor.execute(query)
                    returned.append(cursor.fetchone())
            cursor.connection.commit()

        for row, returned_values in zip(serialized_rows, returned):
            result = {"id": row["id"]}
            for p, value in zip(primary, returned_values):
                result[f"field_{p.field_id}"] = value
            results.append(result)
        return results

    @staticmethod
    def _to_param(value):
        # Dicts and lists can't be adapted by psycopg without a wrapper.
        if isinstance(value, (dict, list)):
            from psycopg.types.json import Jsonb

            return Jsonb(value)
        return value

    def update_rows(
        self, serialized_rows: List[dict], data_sync, updated_field_ids: List[int]
    ):
        data_sync = data_sync.specific
        properties, primary = self._get_synced_properties(data_sync)
        rows_with_primary = self._split_rows_by_primary(serialized_rows, primary)
        if not rows_with_primary:
            return

        updated_properties = [
            p
            for p in properties
            if p.field_id in updated_field_ids and not p.unique_primary
        ]
        if not updated_properties:
            return

        table = self._table_identifier(data_sync)
        primary_condition = sql.SQL(" AND ").join(
            sql.SQL("{} = {}").format(sql.Identifier(p.key), sql.Placeholder())
            for p in primary
        )

        set_clauses = []
        params: List[Any] = []
        for prop in updated_properties:
            column = sql.Identifier(prop.key)
            whens = []
            for row, primary_values in rows_with_primary:
                whens.append(
                    sql.SQL("WHEN ({}) THEN {}").format(
                        primary_condition, sql.Placeholder()
                    )
                )
                params.extend(primary_values)
                params.append(self._to_param(row.get(f"field_{prop.field_id}")))
            set_clauses.append(
                sql.SQL("{col} = CASE {whens} ELSE {col} END").format(
                    col=column, whens=sql.SQL(" ").join(whens)
                )
            )
        for _, primary_values in rows_with_primary:
            params.extend(primary_values)

        query = sql.SQL("UPDATE {} SET {} WHERE {}").format(
            table,
            sql.SQL(", ").join(set_clauses),
            self._where_primary_in(primary, len(rows_with_primary)),
        )
        with self._connection(data_sync) as cursor:
            cursor.execute(query, params)
            cursor.connection.commit()

    def delete_rows(self, serialized_rows: List[dict], data_sync):
        data_sync = data_sync.specific
        _, primary = self._get_synced_properties(data_sync)
        rows_with_primary = self._split_rows_by_primary(serialized_rows, primary)
        if not rows_with_primary:
            return

        query = sql.SQL("DELETE FROM {} WHERE {}").format(
            self._table_identifier(data_sync),
            self._where_primary_in(primary, len(rows_with_primary)),
        )
        params = [v for _, values in rows_with_primary for v in values]
        with self._connection(data_sync) as cursor:
            cursor.execute(query, params)
            cursor.connection.commit()
