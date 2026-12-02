"""
Pure calculation logic of the date dependency rule: how the start, end and duration of
a single row are derived from each other, and how the neighbours of a row are
rescheduled. Only calendar days and the end-to-start connection are implemented.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Iterable

from django.db import connection

from loguru import logger

from baserow.core.psycopg import sql

from .constants import BUFFER_TYPE_FIXED, BUFFER_TYPE_NONE

ONE_DAY = timedelta(days=1)
ZERO = timedelta(0)

# Marker for "the field was not part of the payload", an explicit `None` clears it.
NO_VALUE = object()

START = "start"
END = "end"
DURATION = "duration"
KEYS = (START, END, DURATION)

# Safety net against pathological graphs.
MAX_RESCHEDULE_STEPS = 10_000


@dataclass(frozen=True)
class DateValues:
    start: date | None = None
    end: date | None = None
    duration: timedelta | None = None

    @property
    def is_valid(self) -> bool:
        """
        Valid when all values are set, the duration is a positive number of whole
        days and matches `end - start + 1 day`.
        """

        if self.start is None or self.end is None or self.duration is None:
            return False
        try:
            return self.duration >= ONE_DAY and self.end - self.start + ONE_DAY == (
                self.duration
            )
        except (TypeError, OverflowError):
            return False

    @property
    def error(self) -> str | None:
        """Returns the reason why the values are not valid."""

        if self.start is None:
            return "start_empty"
        if self.end is None:
            return "end_empty"
        if self.end < self.start:
            return "end_before_start"
        if self.duration is None:
            return "duration_empty"
        if self.duration < ONE_DAY or self.duration % ONE_DAY != ZERO:
            return "duration_invalid"
        if self.end - self.start + ONE_DAY != self.duration:
            return "duration_mismatch"
        return None

    def as_dict(self) -> dict[str, Any]:
        return {START: self.start, END: self.end, DURATION: self.duration}


def calculate_row_values(
    previous: DateValues, incoming: dict[str, Any]
) -> DateValues | None:
    """
    Derives the missing start, end and duration values of a row from the values the
    user changed.

    :param previous: the values currently stored in the row (all `None` for a new row)
    :param incoming: the values that are written. A key that is missing or `NO_VALUE`
        was not part of the change, `None` means that the value is cleared.
    :return: the resulting values or `None` if nothing changes.
    """

    new = previous.as_dict()
    changed = set()
    for key in KEYS:
        value = incoming.get(key, NO_VALUE)
        if value is NO_VALUE:
            continue
        if value != new[key]:
            changed.add(key)
        new[key] = value

    if not changed:
        return None

    result = DateValues(**new)
    filled = [key for key in KEYS if new[key] is not None]

    try:
        # A duration of less than a day is coerced to nothing, no recalculation.
        if (
            DURATION in changed
            and new[DURATION] is not None
            and new[DURATION] < ONE_DAY
        ):
            return replace(result, duration=ZERO)

        # Nothing can be derived with fewer than two values, and a user that fills all
        # three values explicitly is trusted.
        if len(filled) < 2 or (len(changed) == 3 and len(filled) == 3):
            return result

        start, end, duration = new[START], new[END], new[DURATION]

        if START in changed and start is None and end is not None:
            return replace(result, duration=None)

        if len(changed) == 1:
            (key,) = changed
            if key == START and start is not None:
                if duration is not None:
                    end = start + duration - ONE_DAY
                elif end is not None:
                    duration = end - start + ONE_DAY
            elif key == END and end is not None:
                if start is not None and end < start and duration is not None:
                    start = end - (duration - ONE_DAY)
                elif start is not None:
                    duration = end - start + ONE_DAY
                elif duration is not None:
                    start = end - (duration - ONE_DAY)
            elif key == DURATION and duration is not None:
                if start is not None:
                    end = start + duration - ONE_DAY
                elif end is not None:
                    start = end - (duration - ONE_DAY)
            return DateValues(start, end, duration)

        # Several values changed.
        if DURATION not in changed and start is not None and end is not None:
            duration = end - start + ONE_DAY
        elif (
            START not in changed
            and duration is not None
            and end is not None
            and (DURATION in changed or END in changed)
        ):
            start = end - (duration - ONE_DAY)
        elif (
            END not in changed
            and duration is not None
            and start is not None
            and (DURATION in changed or START in changed)
        ):
            end = start + duration - ONE_DAY
        return DateValues(start, end, duration)
    except (TypeError, OverflowError, ValueError) as exc:
        logger.error(f"Date dependency calculation failed, values kept as is: {exc}")
        return result


def move_end(values: DateValues, new_end: date) -> DateValues:
    """Moves a valid row so it ends on `new_end`, the duration is preserved."""

    return DateValues(new_end - (values.duration - ONE_DAY), new_end, values.duration)


def move_start(values: DateValues, new_start: date) -> DateValues:
    """Moves a valid row so it starts on `new_start`, the duration is preserved."""

    return DateValues(new_start, new_start + values.duration - ONE_DAY, values.duration)


class DependencyGraph:
    """
    The part of the dependency graph around one row: all its ancestors, all its
    descendants and the other parents of those descendants.
    """

    def __init__(self, edges: Iterable[tuple[int, int]]):
        self.parents: dict[int, set[int]] = {}
        self.children: dict[int, set[int]] = {}
        for child, parent in edges:
            self.add_edge(child, parent)

    def add_edge(self, child: int, parent: int):
        self.parents.setdefault(child, set()).add(parent)
        self.children.setdefault(parent, set()).add(child)

    def remove_parents(self, child: int):
        for parent in self.parents.pop(child, set()):
            self.children.get(parent, set()).discard(child)

    @property
    def node_ids(self) -> set[int]:
        return set(self.parents) | set(self.children)


def fetch_dependency_edges(
    model, linkrow_field, row_id: int, extra_seed_ids: Iterable[int] = ()
) -> list[tuple[int, int]]:
    """
    Returns the `(child, parent)` pairs around a row with a single recursive query.
    The relation stored in the link row field of a row is the list of its parents
    (the predecessors). Trashed rows are ignored and cycles terminate because the
    recursive `UNION` removes duplicate pairs.

    :param extra_seed_ids: additional rows whose ancestors must be returned. Used
        when the link row value of the row is part of the change that's being
        applied, but not yet stored.
    """

    m2m_field = model._meta.get_field(linkrow_field.db_column)
    through_table = m2m_field.remote_field.through._meta.db_table
    child_column = m2m_field.m2m_column_name()
    parent_column = m2m_field.m2m_reverse_name()
    table_name = model._meta.db_table

    query = sql.SQL(
        """
        WITH RECURSIVE links(child, parent) AS (
            SELECT t.{child_column}, t.{parent_column}
            FROM {through_table} t
            JOIN {table_name} c ON c.id = t.{child_column} AND NOT c.trashed
            JOIN {table_name} p ON p.id = t.{parent_column} AND NOT p.trashed
        ),
        up(child, parent) AS (
            SELECT l.child, l.parent FROM links l WHERE l.child = ANY(%(seeds)s)
            UNION
            SELECT l.child, l.parent FROM links l JOIN up ON l.child = up.parent
        ),
        down(child, parent) AS (
            SELECT l.child, l.parent FROM links l WHERE l.parent = %(row_id)s
            UNION
            SELECT l.child, l.parent FROM links l JOIN down ON l.parent = down.child
        ),
        siblings(child, parent) AS (
            SELECT l.child, l.parent FROM links l
            WHERE l.child IN (SELECT child FROM down)
        )
        SELECT child, parent FROM up
        UNION SELECT child, parent FROM down
        UNION SELECT child, parent FROM siblings
        """
    ).format(
        child_column=sql.Identifier(child_column),
        parent_column=sql.Identifier(parent_column),
        through_table=sql.Identifier(through_table),
        table_name=sql.Identifier(table_name),
    )
    seeds = [row_id, *extra_seed_ids]
    with connection.cursor() as cursor:
        cursor.execute(query, {"seeds": seeds, "row_id": row_id})
        return [(child, parent) for child, parent in cursor.fetchall()]


class DateDependencyCalculator:
    """
    Reschedules the neighbours of a row that has been moved: the predecessors are
    moved earlier and the successors later until they don't overlap anymore (end to
    start, calendar days). A row that is already `visited` is never changed again,
    but its values are used as the reference for the next hop.
    """

    def __init__(
        self,
        graph: DependencyGraph,
        values: dict[int, DateValues],
        buffer_type: str,
        buffer: timedelta,
        visited: Iterable[int] = (),
    ):
        self.graph = graph
        self.values = dict(values)
        self.visited = set(visited)
        self.changed: dict[int, DateValues] = {}
        self._steps = 0

        if buffer_type == BUFFER_TYPE_NONE:
            self.gap = None
        elif buffer_type == BUFFER_TYPE_FIXED:
            self.gap = ONE_DAY
        else:
            # Flexible, the gap is the buffer rounded down to whole days plus the
            # mandatory day between the end of a parent and the start of a child.
            self.gap = timedelta(days=max(buffer.days, 0)) + ONE_DAY

    def reschedule(self, row_id: int) -> dict[int, DateValues]:
        """
        Reschedules the neighbours of `row_id`, which must already hold its new
        values. Returns the new values of every neighbour that has been moved.
        """

        if self.gap is None or row_id not in self.values:
            return {}

        self._walk_to_predecessors(row_id, {row_id})
        self._walk_to_successors(row_id, {row_id})
        self.changed.pop(row_id, None)
        return self.changed

    def _can_continue(self) -> bool:
        self._steps += 1
        return self._steps <= MAX_RESCHEDULE_STEPS

    def _get(self, row_id: int) -> DateValues:
        return self.values.get(row_id, DateValues())

    def _walk_to_predecessors(self, row_id: int, path: set[int]):
        node = self._get(row_id)
        if node.start is None:
            return
        latest_end = node.start - self.gap
        for parent_id in sorted(self.graph.parents.get(row_id, ())):
            if parent_id in path or not self._can_continue():
                continue
            parent = self._get(parent_id)
            if not parent.is_valid or parent.end <= latest_end:
                continue
            if parent_id in self.visited:
                continue
            self._apply(parent_id, move_end(parent, latest_end))
            self._walk_to_predecessors(parent_id, path | {parent_id})

    def _walk_to_successors(self, row_id: int, path: set[int]):
        node = self._get(row_id)
        if node.end is None:
            return
        for child_id in sorted(self.graph.children.get(row_id, ())):
            if child_id in path or not self._can_continue():
                continue
            child = self._get(child_id)
            if not child.is_valid:
                continue
            ends = [
                self._get(p).end
                for p in self.graph.parents.get(child_id, ())
                if p != child_id and self._get(p).end is not None
            ]
            earliest_start = max(ends) + self.gap
            if child.start >= earliest_start or child_id in self.visited:
                continue
            self._apply(child_id, move_start(child, earliest_start))
            self._walk_to_successors(child_id, path | {child_id})

    def _apply(self, row_id: int, values: DateValues):
        self.values[row_id] = values
        self.changed[row_id] = values
