from dataclasses import dataclass
from typing import Optional

SEMANTIC_WEIGHT = 0.75
FULL_TEXT_WEIGHT = 0.25


@dataclass(frozen=True)
class SemanticMatch:
    """A row that matches a search query."""

    row_id: int
    field_id: int
    similarity: Optional[float]
    """1 minus the cosine distance of the best chunk, None if no chunk is indexed."""
    relevance: float
    """The score the rows are ordered by."""


def compute_relevance(
    similarity: Optional[float], rank: float, best_rank: float
) -> float:
    """
    Combines how close the meaning of a row is to the query, with how well its words
    match the query.

    :param similarity: The similarity of the row, None when it isn't indexed.
    :param rank: The full-text rank of the row, 0 when its words don't match.
    :param best_rank: The highest full-text rank of all rows.
    :return: The relevance, between 0 and 1.
    """

    semantic_part = max(similarity, 0.0) if similarity is not None else 0.0
    full_text_part = rank / best_rank if best_rank > 0 else 0.0
    return SEMANTIC_WEIGHT * semantic_part + FULL_TEXT_WEIGHT * full_text_part


def rank_matches(
    semantic: dict[int, tuple[int, float]],
    full_text: dict[int, tuple[int, float]],
    limit: int,
    min_similarity: Optional[float] = None,
) -> list[SemanticMatch]:
    """
    Merges the semantic and the full-text results into one ranked list. Every row is
    returned once, with the field that matched best.

    :param semantic: The best chunk of each row as `(field_id, similarity)`, with the
        similarity of rows that were found by their words only filled in when known.
    :param full_text: The best full-text match of each row as `(field_id, rank)`.
    :param limit: The most matches that are returned.
    :param min_similarity: Rows with a lower similarity are left out, a missing
        similarity counts as 0.
    :return: The matches by relevance, best first, and by row id for equal relevance.
    """

    best_rank = max((rank for _, rank in full_text.values()), default=0.0)
    matches = []
    for row_id in semantic.keys() | full_text.keys():
        similarity = None
        field_id = None
        if row_id in semantic:
            field_id, similarity = semantic[row_id]
        rank = 0.0
        if row_id in full_text:
            full_text_field_id, rank = full_text[row_id]
            if field_id is None:
                field_id = full_text_field_id
        if min_similarity is not None and (similarity or 0.0) < min_similarity:
            continue
        matches.append(
            SemanticMatch(
                row_id=row_id,
                field_id=field_id,
                similarity=similarity,
                relevance=compute_relevance(similarity, rank, best_rank),
            )
        )
    matches.sort(key=lambda match: (-match.relevance, match.row_id))
    return matches[:limit]
