from typing import Iterable, Optional

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connection, transaction
from django.db.models import F, QuerySet

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.search.handler import SearchHandler
from baserow.core.embeddings import get_embedder

from .ranking import SemanticMatch, rank_matches
from .vector_table import (
    get_vector_table_name,
    to_vector_literal,
    vector_table_exists,
)

# The number of rows up to which every candidate row is compared exactly. Above it,
# the HNSW index finds the nearest chunks instead.
EXACT_SEARCH_MAX_ROWS = 2000
MAX_CHUNKS_TO_FETCH = 1000
CHUNKS_PER_RESULT_PER_FIELD = 4
MAX_FULL_TEXT_ROWS = 1000
MAX_QUERY_TERMS = 64


def embed_query(query: str) -> list[float]:
    """
    :param query: The text to search for, which is cut to the size of a chunk.
    :raises EmbeddingsServiceError: When the embeddings service fails.
    :return: The vector of the query.
    """

    text = query[: settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE]
    return get_embedder()([text])[0]


def _get_extension_version() -> tuple[int, ...]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        row = cursor.fetchone()
    if row is None:
        return (0,)
    return tuple(int(part) for part in row[0].split(".") if part.isdigit())


def get_exact_similarities(
    workspace_id: int, field_ids: list[int], row_ids: list[int], vector: list[float]
) -> dict[int, tuple[int, float]]:
    """
    Compares the chunks of the rows with the vector, without the index.

    :param workspace_id: The workspace of the fields.
    :param field_ids: The fields in which is searched.
    :param row_ids: The rows to compare.
    :param vector: The vector of the query.
    :return: The best chunk of every indexed row as `(field_id, similarity)`.
    """

    if not row_ids or not field_ids or not vector_table_exists(workspace_id):
        return {}
    literal = to_vector_literal(vector)
    table = connection.ops.quote_name(get_vector_table_name(workspace_id))
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT ON (row_id) row_id, field_id, "  # noqa: S608
            f"1 - (embedding <=> %s::vector) FROM {table} "
            f"WHERE field_id = ANY(%s) AND row_id = ANY(%s) "
            f"ORDER BY row_id, embedding <=> %s::vector",
            [literal, field_ids, row_ids, literal],
        )
        return {
            row_id: (field_id, float(similarity))
            for row_id, field_id, similarity in cursor.fetchall()
        }


def get_nearest_similarities(
    workspace_id: int,
    field_ids: list[int],
    queryset: QuerySet,
    vector: list[float],
    limit: int,
) -> dict[int, tuple[int, float]]:
    """
    Finds the nearest chunks with the HNSW index, only of the rows of the queryset.
    It fetches more chunks while fewer than `limit` rows were found, because
    several chunks can belong to the same row.

    :param workspace_id: The workspace of the fields.
    :param field_ids: The fields in which is searched.
    :param queryset: The rows that may be returned.
    :param vector: The vector of the query.
    :param limit: The number of rows that is needed.
    :return: The best chunk of every found row as `(field_id, similarity)`.
    """

    if not field_ids or not vector_table_exists(workspace_id):
        return {}

    literal = to_vector_literal(vector)
    table = connection.ops.quote_name(get_vector_table_name(workspace_id))
    rows_sql, rows_params = queryset.order_by().values("id").query.sql_with_params()
    chunk_limit = min(
        limit * CHUNKS_PER_RESULT_PER_FIELD * len(field_ids), MAX_CHUNKS_TO_FETCH
    )
    ef_search = min(max(limit, 40), 1000)
    supports_iterative_scan = _get_extension_version() >= (0, 8)

    results: dict[int, tuple[int, float]] = {}
    while True:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('hnsw.ef_search', %s, true)", [str(ef_search)]
                )
                if supports_iterative_scan:
                    cursor.execute(
                        "SELECT set_config('hnsw.iterative_scan', "
                        "'relaxed_order', true)"
                    )
                cursor.execute(
                    f"SELECT c.row_id, c.field_id, "  # noqa: S608
                    f"1 - (c.embedding <=> %s::vector) FROM {table} c "
                    f"WHERE c.field_id = ANY(%s) AND EXISTS "
                    f"(SELECT 1 FROM ({rows_sql}) q WHERE q.id = c.row_id) "
                    f"ORDER BY c.embedding <=> %s::vector LIMIT %s",
                    [literal, field_ids, *rows_params, literal, chunk_limit],
                )
                fetched = cursor.fetchall()

        results = {}
        for row_id, field_id, similarity in fetched:
            # The chunks come nearest first, so the first one of a row is its best.
            results.setdefault(row_id, (field_id, float(similarity)))
        if len(results) >= limit or chunk_limit >= MAX_CHUNKS_TO_FETCH:
            return results
        if len(fetched) < chunk_limit:
            # There are no more chunks to find.
            return results
        chunk_limit = min(chunk_limit * 4, MAX_CHUNKS_TO_FETCH)


def get_query_terms(query: str) -> list[str]:
    """
    :param query: The text to search for.
    :return: The words of the query that can be used in a full-text query.
    """

    terms = SearchHandler.escape_query(query).split()
    return [term for term in terms if "$" not in term][:MAX_QUERY_TERMS]


def get_full_text_ranks(
    table_workspace_id: int,
    field_ids: list[int],
    terms: list[str],
    row_filter: dict,
) -> dict[int, tuple[int, float]]:
    """
    Ranks the rows in which every term is found.

    :param table_workspace_id: The workspace of the fields.
    :param field_ids: The fields in which is searched.
    :param terms: The words that must all match.
    :param row_filter: The filter of the rows that are ranked, as keyword arguments
        of the search table.
    :return: The best matching field and rank of every found row.
    """

    if not terms:
        return {}

    search_query = SearchQuery(
        " & ".join(f"$${term}$$:*" for term in terms),
        search_type="raw",
        config=SearchHandler.search_config(),
    )
    search_model = SearchHandler.get_workspace_search_table_model(table_workspace_id)
    rows = (
        search_model.objects.filter(
            field_id__in=field_ids, value=search_query, **row_filter
        )
        .annotate(rank=SearchRank(F("value"), search_query))
        .order_by("-rank", "row_id", "field_id")
        .values_list("row_id", "field_id", "rank")[:MAX_FULL_TEXT_ROWS]
    )
    results: dict[int, tuple[int, float]] = {}
    for row_id, field_id, rank in rows:
        results.setdefault(row_id, (field_id, float(rank)))
    return results


def search_rows(
    fields: list[Field],
    query: str,
    queryset: QuerySet,
    limit: int,
    min_similarity: Optional[float] = None,
) -> list[SemanticMatch]:
    """
    See `SemanticSearchHandler.search`.
    """

    query = (query or "").strip()
    if not fields or not query or limit <= 0:
        return []

    table = fields[0].table
    workspace_id = table.database.workspace_id
    field_ids = [field.id for field in fields]
    vector = embed_query(query)

    candidate_ids = list(
        queryset.order_by().values_list("id", flat=True)[: EXACT_SEARCH_MAX_ROWS + 1]
    )
    exact = len(candidate_ids) <= EXACT_SEARCH_MAX_ROWS
    if exact:
        semantic = get_exact_similarities(
            workspace_id, field_ids, candidate_ids, vector
        )
    else:
        semantic = get_nearest_similarities(
            workspace_id, field_ids, queryset, vector, limit
        )

    full_text: dict[int, tuple[int, float]] = {}
    if SearchHandler.can_use_full_text_search(table):
        terms = get_query_terms(query)
        full_text = get_full_text_ranks(
            workspace_id,
            field_ids,
            terms,
            {"row_id__in": candidate_ids}
            if exact
            else {"row_id__in": queryset.order_by().values("id")},
        )
        # The rows that were found by their meaning also get the rank of their words.
        missing_rank = [row_id for row_id in semantic if row_id not in full_text]
        if missing_rank:
            full_text.update(
                get_full_text_ranks(
                    workspace_id, field_ids, terms, {"row_id__in": missing_rank}
                )
            )
        # Rows found by their words only, still get a similarity if they're indexed.
        missing_similarity = [row_id for row_id in full_text if row_id not in semantic]
        if missing_similarity:
            semantic.update(
                get_exact_similarities(
                    workspace_id, field_ids, missing_similarity, vector
                )
            )

    return rank_matches(semantic, full_text, limit=limit, min_similarity=min_similarity)


def get_matched_field_ids(matches: Iterable[SemanticMatch]) -> set[int]:
    return {match.field_id for match in matches}
