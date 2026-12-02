"""
The chunk vectors of a workspace live in one table per workspace. It isn't a Django
model, because its name depends on the workspace and it's created lazily, so it's
managed with SQL here.
"""

from typing import Iterable, Sequence

from django.db import IntegrityError, ProgrammingError, connection, transaction

from loguru import logger

from baserow.core.pgvector import DEFAULT_EMBEDDING_DIMENSIONS
from baserow.core.psycopg import errors, sql

HNSW_M = 16
HNSW_EF_CONSTRUCTION = 64
INSERT_BATCH_SIZE = 500


def get_vector_table_name(workspace_id: int) -> str:
    """
    :param workspace_id: The workspace of which the vectors are stored.
    :return: The name of the table with the chunk vectors of the workspace.
    """

    return f"database_semantic_search_workspace_{workspace_id}_data"


_KNOWN_TABLES: set[int] = set()
"""The workspaces of which the vector table is known to exist."""


def vector_table_exists(workspace_id: int) -> bool:
    """
    :param workspace_id: The workspace to check.
    :return: Whether the vector table of the workspace exists. A positive answer is
        remembered until the table is dropped, a negative one isn't because another
        process can create the table.
    """

    if workspace_id in _KNOWN_TABLES:
        return True
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = current_schema() AND table_name = %s
            )
            """,
            [get_vector_table_name(workspace_id)],
        )
        exists = cursor.fetchone()[0]
    if exists:
        _KNOWN_TABLES.add(workspace_id)
    return exists


def clear_vector_table_cache():
    _KNOWN_TABLES.clear()


def create_vector_table_if_not_exists(workspace_id: int):
    """
    Creates the vector table of the workspace, together with its unique constraint and
    its HNSW index for cosine distance. It tolerates that another process creates it
    at the same time.

    :param workspace_id: The workspace of which the vectors are stored.
    """

    if vector_table_exists(workspace_id):
        return

    table = sql.Identifier(get_vector_table_name(workspace_id))
    prefix = get_vector_table_name(workspace_id)
    create_table = sql.SQL(
        """
        CREATE TABLE IF NOT EXISTS {table} (
            id bigserial PRIMARY KEY,
            field_id integer NOT NULL,
            row_id integer NOT NULL,
            chunk_index smallint NOT NULL,
            content_hash char(32) NOT NULL,
            embedding vector({dimensions}) NOT NULL,
            CONSTRAINT {unique} UNIQUE (field_id, row_id, chunk_index)
        )
        """
    ).format(
        table=table,
        dimensions=sql.Literal(DEFAULT_EMBEDDING_DIMENSIONS),
        unique=sql.Identifier(f"{prefix}_uniq"),
    )
    create_index = sql.SQL(
        """
        CREATE INDEX IF NOT EXISTS {index} ON {table}
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = {m}, ef_construction = {ef_construction})
        """
    ).format(
        index=sql.Identifier(f"{prefix}_hnsw_idx"),
        table=table,
        m=sql.Literal(HNSW_M),
        ef_construction=sql.Literal(HNSW_EF_CONSTRUCTION),
    )
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(create_table)
                cursor.execute(create_index)
    except ProgrammingError as exc:
        if not isinstance(
            exc.__cause__, (errors.DuplicateTable, errors.DuplicateObject)
        ):
            raise
        logger.debug("The semantic search table of workspace {} exists.", workspace_id)
    except IntegrityError as exc:
        if not isinstance(exc.__cause__, errors.UniqueViolation):
            raise
        logger.debug("Another process created the table of workspace {}.", workspace_id)
    finally:
        clear_vector_table_cache()


def drop_vector_table_if_exists(workspace_id: int):
    """
    :param workspace_id: The workspace of which the vectors are deleted.
    """

    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("DROP TABLE IF EXISTS {table} CASCADE").format(
                table=sql.Identifier(get_vector_table_name(workspace_id))
            )
        )
    clear_vector_table_cache()


def to_vector_literal(vector: Sequence[float]) -> str:
    """
    :param vector: The values of an embedding.
    :return: The text pgvector reads as a vector.
    """

    return "[" + ",".join(repr(float(value)) for value in vector) + "]"


def get_stored_hashes(
    workspace_id: int, field_id: int, row_ids: Iterable[int]
) -> dict[int, str]:
    """
    :param workspace_id: The workspace of the field.
    :param field_id: The field of which the hashes are returned.
    :param row_ids: The rows of which the hashes are returned.
    :return: The content hash of the first chunk of each row that has chunks.
    """

    row_ids = list(row_ids)
    if not row_ids or not vector_table_exists(workspace_id):
        return {}
    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL(
                "SELECT row_id, content_hash FROM {table} "
                "WHERE field_id = %s AND row_id = ANY(%s) AND chunk_index = 0"
            ).format(table=sql.Identifier(get_vector_table_name(workspace_id))),
            [field_id, row_ids],
        )
        return {row_id: content_hash for row_id, content_hash in cursor.fetchall()}


def replace_chunks(
    workspace_id: int,
    field_id: int,
    row_ids: Iterable[int],
    chunks: Iterable[tuple[int, int, str, Sequence[float]]],
):
    """
    Deletes all chunks of the rows of the field and inserts the new ones. It's up to
    the caller to run it in a transaction.

    :param workspace_id: The workspace of the field.
    :param field_id: The field of the chunks.
    :param row_ids: The rows of which the chunks are replaced.
    :param chunks: The new chunks, as `(row_id, chunk_index, content_hash, vector)`.
    """

    row_ids = list(row_ids)
    table = sql.Identifier(get_vector_table_name(workspace_id))
    with connection.cursor() as cursor:
        if row_ids:
            cursor.execute(
                sql.SQL(
                    "DELETE FROM {table} WHERE field_id = %s AND row_id = ANY(%s)"
                ).format(table=table),
                [field_id, row_ids],
            )
        insert = sql.SQL(
            "INSERT INTO {table} (field_id, row_id, chunk_index, content_hash, "
            "embedding) VALUES (%s, %s, %s, %s, %s::vector) "
            "ON CONFLICT (field_id, row_id, chunk_index) DO UPDATE SET "
            "content_hash = EXCLUDED.content_hash, embedding = EXCLUDED.embedding"
        ).format(table=table)
        rows = [
            (field_id, row_id, chunk_index, content_hash, to_vector_literal(vector))
            for row_id, chunk_index, content_hash, vector in chunks
        ]
        for start in range(0, len(rows), INSERT_BATCH_SIZE):
            cursor.executemany(insert, rows[start : start + INSERT_BATCH_SIZE])


def copy_vectors(workspace_id: int, from_field_id: int, to_field_id: int):
    """
    Copies the vectors of a field to another field of the same workspace, which is
    cheaper than embedding the same values again. Existing chunks are kept.

    :param workspace_id: The workspace of both fields.
    :param from_field_id: The field to copy the vectors of.
    :param to_field_id: The field that gets the vectors.
    """

    if not vector_table_exists(workspace_id):
        return
    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL(
                "INSERT INTO {table} (field_id, row_id, chunk_index, content_hash, "
                "embedding) SELECT %s, row_id, chunk_index, content_hash, embedding "
                "FROM {table} WHERE field_id = %s "
                "ON CONFLICT (field_id, row_id, chunk_index) DO NOTHING"
            ).format(table=sql.Identifier(get_vector_table_name(workspace_id))),
            [to_field_id, from_field_id],
        )


def delete_chunks(
    workspace_id: int, field_ids: list[int], row_ids: list[int] | None = None
):
    """
    :param workspace_id: The workspace of the fields.
    :param field_ids: The fields of which the chunks are deleted.
    :param row_ids: The rows of which the chunks are deleted, or None for all rows.
    """

    if not field_ids or not vector_table_exists(workspace_id):
        return
    table = sql.Identifier(get_vector_table_name(workspace_id))
    with connection.cursor() as cursor:
        if row_ids is None:
            cursor.execute(
                sql.SQL("DELETE FROM {table} WHERE field_id = ANY(%s)").format(
                    table=table
                ),
                [field_ids],
            )
        else:
            cursor.execute(
                sql.SQL(
                    "DELETE FROM {table} WHERE field_id = ANY(%s) AND row_id = ANY(%s)"
                ).format(table=table),
                [field_ids, row_ids],
            )


def delete_chunks_of_missing_rows(workspace_id: int, field_id: int, rows_table: str):
    """
    Deletes the chunks of rows that don't exist anymore, because not every deletion
    of a row goes through the trash.

    :param workspace_id: The workspace of the field.
    :param field_id: The field of which the chunks are checked.
    :param rows_table: The name of the database table with the rows of the field.
    """

    if not vector_table_exists(workspace_id):
        return
    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL(
                "DELETE FROM {table} c WHERE c.field_id = %s AND NOT EXISTS "
                "(SELECT 1 FROM {rows} r WHERE r.id = c.row_id)"
            ).format(
                table=sql.Identifier(get_vector_table_name(workspace_id)),
                rows=sql.Identifier(rows_table),
            ),
            [field_id],
        )
