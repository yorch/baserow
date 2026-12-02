from datetime import date, timedelta

import pytest

from baserow.contrib.date_dependency.calculators import (
    NO_VALUE,
    DateDependencyCalculator,
    DateValues,
    DependencyGraph,
    calculate_row_values,
)

D = timedelta


def d(day: int) -> date:
    return date(2026, 1, day)


def values(start=None, end=None, days=None):
    return DateValues(
        d(start) if start else None,
        d(end) if end else None,
        D(days=days) if days is not None else None,
    )


FULL = values(1, 5, 5)


def test_is_valid_and_error():
    assert FULL.is_valid and FULL.error is None
    assert values(None, 5, 5).error == "start_empty"
    assert values(1, None, 5).error == "end_empty"
    assert values(5, 1, 1).error == "end_before_start"
    assert values(1, 5, None).error == "duration_empty"
    assert values(1, 5, 0).error == "duration_invalid"
    assert DateValues(d(1), d(5), D(days=5, hours=3)).error == "duration_invalid"
    assert values(1, 5, 4).error == "duration_mismatch"
    assert not values(1, 5, 4).is_valid


@pytest.mark.parametrize(
    "previous,incoming,expected",
    [
        # nothing changed
        (FULL, {}, None),
        (FULL, {"start": d(1), "end": d(5), "duration": D(days=5)}, None),
        (FULL, {"start": NO_VALUE}, None),
        # a single changed field
        (FULL, {"start": d(3)}, values(3, 7, 5)),
        (FULL, {"end": d(8)}, values(1, 8, 8)),
        (FULL, {"duration": D(days=2)}, values(1, 2, 2)),
        # the end moves before the start: the start follows, the duration stays
        (
            FULL,
            {"end": d(1) - D(days=3)},
            DateValues(d(1) - D(days=7), d(1) - D(days=3), D(days=5)),
        ),
        # only start and end are known: the duration is derived
        (values(1, 5, None), {"start": d(2)}, values(2, 5, 4)),
        (values(None, 5, None), {"start": d(3)}, values(3, 5, 3)),
        # only start and duration are known: the end is derived
        (values(None, None, 3), {"start": d(2)}, values(2, 4, 3)),
        # only end and duration are known: the start is derived
        (values(None, None, 3), {"end": d(10)}, values(8, 10, 3)),
        (values(None, None, 3), {"duration": D(days=4)}, values(None, None, 4)),
        (values(None, 9, None), {"duration": D(days=2)}, values(8, 9, 2)),
        (values(2, None, None), {"duration": D(days=2)}, values(2, 3, 2)),
        # several changed fields
        (FULL, {"start": d(2), "end": d(4)}, values(2, 4, 3)),
        (FULL, {"start": d(2), "duration": D(days=2)}, values(2, 3, 2)),
        (FULL, {"end": d(10), "duration": D(days=2)}, values(9, 10, 2)),
        # all three changed with values: accepted as is, even if inconsistent
        (FULL, {"start": d(2), "end": d(4), "duration": D(days=9)}, values(2, 4, 9)),
        # less than two values: nothing to derive
        (FULL, {"start": None, "end": None}, values(None, None, 5)),
        (FULL, {"start": None, "duration": None}, values(None, 5, None)),
        (values(1, None, None), {"start": d(3)}, values(3, None, None)),
        # clearing
        (FULL, {"start": None}, values(None, 5, None)),
        (FULL, {"end": None}, values(1, None, 5)),
        (FULL, {"duration": None}, values(1, 5, None)),
        # a duration below a day is coerced to zero and nothing is recalculated
        (FULL, {"duration": D(days=-2)}, values(1, 5, 0)),
        (FULL, {"duration": D(0)}, values(1, 5, 0)),
        (FULL, {"duration": D(hours=5)}, values(1, 5, 0)),
        (
            values(None, None, None),
            {"start": d(1), "duration": D(hours=3)},
            DateValues(d(1), None, D(0)),
        ),
    ],
)
def test_calculate_row_values(previous, incoming, expected):
    assert calculate_row_values(previous, incoming) == expected


def test_calculate_row_values_creation():
    empty = DateValues()
    assert calculate_row_values(empty, {}) is None
    assert (
        calculate_row_values(empty, {"start": None, "end": None, "duration": None})
        is None
    )
    assert calculate_row_values(empty, {"start": d(1), "duration": D(days=3)}) == (
        values(1, 3, 3)
    )
    assert calculate_row_values(empty, {"start": d(1), "end": d(4)}) == values(1, 4, 4)
    assert calculate_row_values(empty, {"end": d(4), "duration": D(days=2)}) == (
        values(3, 4, 2)
    )


def test_calculate_row_values_overflow_keeps_values():
    previous = DateValues(None, date.max, D(days=3))
    # start + duration - 1 day exceeds the max date
    result = calculate_row_values(previous, {"start": date.max})
    assert result == DateValues(date.max, date.max, D(days=3))


def graph_of(*edges):
    """Edges are `(child, parent)` pairs."""
    return DependencyGraph(edges)


def run(graph, rows, moved, buffer_type="fixed", buffer=D(0), visited=()):
    calculator = DateDependencyCalculator(
        graph, rows, buffer_type, buffer, visited=visited
    )
    return calculator.reschedule(moved)


def test_successors_are_moved_later_in_a_chain():
    rows = {1: values(1, 3, 3), 2: values(4, 5, 2), 3: values(6, 8, 3)}
    graph = graph_of((2, 1), (3, 2))
    # row 1 is moved so it ends on day 6
    rows[1] = values(4, 6, 3)
    result = run(graph, rows, 1)
    assert result == {2: values(7, 8, 2), 3: values(9, 11, 3)}


def test_successors_are_untouched_when_there_is_no_overlap():
    rows = {1: values(1, 3, 3), 2: values(4, 5, 2)}
    assert run(graph_of((2, 1)), rows, 1) == {}


def test_predecessors_are_moved_earlier():
    rows = {1: values(10, 12, 3), 2: values(13, 14, 2), 3: values(15, 17, 3)}
    graph = graph_of((2, 1), (3, 2))
    rows[3] = values(13, 15, 3)
    assert run(graph, rows, 3) == {2: values(11, 12, 2), 1: values(8, 10, 3)}


def test_both_directions_from_the_middle_row():
    rows = {1: values(1, 3, 3), 2: values(4, 5, 2), 3: values(6, 8, 3)}
    graph = graph_of((2, 1), (3, 2))
    rows[2] = values(3, 7, 5)
    result = run(graph, rows, 2)
    assert result[1] == DateValues(d(3) - D(days=3), d(2), D(days=3))
    assert result[3] == values(8, 10, 3)


def test_diamond_waits_for_the_slowest_parent():
    # 1 -> 2, 1 -> 3, 2 -> 4, 3 -> 4
    rows = {
        1: values(1, 2, 2),
        2: values(3, 4, 2),
        3: values(3, 4, 2),
        4: values(5, 6, 2),
    }
    graph = graph_of((2, 1), (3, 1), (4, 2), (4, 3))
    rows[1] = values(3, 10, 8)
    result = run(graph, rows, 1)
    assert result[2] == values(11, 12, 2)
    assert result[3] == values(11, 12, 2)
    assert result[4] == values(13, 14, 2)


def test_multiple_roots_are_all_moved():
    # 1 -> 3 and 2 -> 3, row 3 moves earlier
    rows = {1: values(1, 3, 3), 2: values(2, 4, 3), 3: values(5, 6, 2)}
    graph = graph_of((3, 1), (3, 2))
    rows[3] = values(2, 3, 2)
    result = run(graph, rows, 3)
    assert result[1].end == d(1)
    assert result[2].end == d(1)


def test_cycles_terminate():
    rows = {1: values(1, 3, 3), 2: values(4, 5, 2), 3: values(6, 8, 3)}
    graph = graph_of((2, 1), (3, 2), (1, 3))
    rows[1] = values(4, 6, 3)
    result = run(graph, rows, 1)
    assert 1 not in result


def test_self_reference_is_ignored():
    rows = {1: values(1, 3, 3)}
    assert run(graph_of((1, 1)), rows, 1) == {}


def test_visited_rows_are_not_changed_but_are_a_reference():
    rows = {1: values(4, 6, 3), 2: values(4, 5, 2), 3: values(6, 8, 3)}
    graph = graph_of((2, 1), (3, 2))
    # row 2 was already handled by another row, row 3 is compared with its values
    result = run(graph, rows, 1, visited={2})
    assert result == {}


def test_invalid_neighbour_stops_the_walk():
    rows = {1: values(4, 6, 3), 2: values(4, 5, 7), 3: values(6, 8, 3)}
    graph = graph_of((2, 1), (3, 2))
    assert run(graph, rows, 1) == {}


def test_invalid_reference_row_stops_the_walk():
    rows = {1: DateValues(None, None, None), 2: values(4, 5, 2)}
    assert run(graph_of((2, 1)), rows, 1) == {}


def test_buffer_none_never_reschedules():
    rows = {1: values(4, 6, 3), 2: values(4, 5, 2)}
    assert run(graph_of((2, 1)), rows, 1, buffer_type="none") == {}


def test_buffer_flexible_enforces_the_gap():
    rows = {1: values(1, 3, 3), 2: values(4, 5, 2)}
    graph = graph_of((2, 1))
    # a gap of two days is required: the successor starts on day 6
    result = run(graph, rows, 1, buffer_type="flexible", buffer=D(days=2))
    assert result == {2: values(6, 7, 2)}
    # fixed only fixes overlaps
    assert run(graph, rows, 1, buffer_type="fixed", buffer=D(days=2)) == {}


def test_buffer_flexible_moves_predecessors_earlier():
    rows = {1: values(1, 3, 3), 2: values(5, 6, 2)}
    result = run(graph_of((2, 1)), rows, 2, buffer_type="flexible", buffer=D(days=2))
    assert result == {1: DateValues(d(5) - D(days=3) - D(days=2), d(2), D(days=3))}
