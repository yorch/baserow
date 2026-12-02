import pytest

from baserow.contrib.semantic_search.ranking import compute_relevance, rank_matches
from baserow.contrib.semantic_search.updater import (
    chunk_texts,
    compute_content_hash,
    get_retry_delay,
)


def test_relevance_combines_similarity_and_rank():
    assert compute_relevance(1.0, 1.0, 1.0) == pytest.approx(1.0)
    assert compute_relevance(0.8, 0.5, 1.0) == pytest.approx(0.75 * 0.8 + 0.25 * 0.5)


def test_relevance_without_similarity_or_ranks():
    assert compute_relevance(None, 0.0, 0.0) == 0.0
    assert compute_relevance(None, 1.0, 1.0) == pytest.approx(0.25)
    # A negative similarity never lowers the score below the rank part.
    assert compute_relevance(-0.5, 0.0, 1.0) == 0.0


def test_rank_matches_orders_by_relevance_then_row_id():
    matches = rank_matches(
        semantic={1: (10, 0.5), 2: (10, 0.9), 3: (11, 0.5)},
        full_text={},
        limit=10,
    )
    assert [match.row_id for match in matches] == [2, 1, 3]
    assert matches[0].field_id == 10
    assert matches[0].similarity == pytest.approx(0.9)


def test_rank_matches_is_deterministic_for_ties():
    matches = rank_matches({5: (1, 0.5), 3: (1, 0.5), 4: (1, 0.5)}, {}, limit=2)
    assert [match.row_id for match in matches] == [3, 4]


def test_rank_matches_full_text_only_rows_have_no_similarity():
    matches = rank_matches(
        semantic={1: (10, 0.2)}, full_text={2: (11, 0.4), 1: (10, 0.1)}, limit=10
    )
    by_id = {match.row_id: match for match in matches}
    assert by_id[2].similarity is None
    assert by_id[2].field_id == 11
    # Row 2 has the best rank, so the full-text part is complete.
    assert by_id[2].relevance == pytest.approx(0.25)
    assert by_id[1].relevance == pytest.approx(0.75 * 0.2 + 0.25 * 0.25)


def test_rank_matches_min_similarity_drops_rows_without_similarity():
    matches = rank_matches(
        semantic={1: (10, 0.2), 2: (10, 0.6)},
        full_text={3: (10, 1.0)},
        limit=10,
        min_similarity=0.5,
    )
    assert [match.row_id for match in matches] == [2]
    # A missing similarity counts as 0, so a threshold of 0 keeps those rows.
    matches = rank_matches({}, {3: (10, 1.0)}, limit=10, min_similarity=0.0)
    assert [match.row_id for match in matches] == [3]


def test_rank_matches_limit():
    semantic = {row_id: (1, row_id / 10) for row_id in range(1, 6)}
    assert [m.row_id for m in rank_matches(semantic, {}, limit=2)] == [5, 4]


def test_retry_delay_doubles_up_to_the_maximum():
    assert [get_retry_delay(n) for n in range(1, 7)] == [60, 120, 240, 480, 900, 900]


def test_chunk_texts_splits_and_limits(settings):
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE = 20
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP = 5
    settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL = 3
    assert chunk_texts(["short"]) == ["short"]
    chunks = chunk_texts(["word " * 100])
    assert len(chunks) == 3
    assert all(0 < len(chunk) <= 20 for chunk in chunks)
    assert chunk_texts(["   "]) == []
    assert chunk_texts([]) == []


def test_content_hash_depends_on_texts_and_settings(settings):
    assert compute_content_hash([]) is None
    first = compute_content_hash(["a"])
    assert len(first) == 32
    assert first == compute_content_hash(["a"])
    assert first != compute_content_hash(["b"])

    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE += 1
    assert first != compute_content_hash(["a"])
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE -= 1
    settings.BASEROW_EMBEDDINGS_API_URL = "http://other"
    assert first != compute_content_hash(["a"])
