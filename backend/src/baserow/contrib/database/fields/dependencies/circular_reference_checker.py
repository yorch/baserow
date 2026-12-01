from collections import defaultdict, deque
from typing import TYPE_CHECKING, Iterable

from django.conf import settings
from django.db import connection

from baserow.contrib.database.fields.dependencies.exceptions import (
    CircularFieldDependencyError,
)
from baserow.contrib.database.fields.dependencies.models import FieldDependency

if TYPE_CHECKING:
    from baserow.contrib.database.fields.models import Field


def will_cause_circular_dep(from_field, to_field):
    return from_field.id in get_all_field_dependencies(to_field)


def get_all_field_dependencies(field: "Field") -> set[int]:
    """
    Get all field dependencies for a field. This includes all fields that the given
    field depends on, directly or indirectly, even if the field have been trashed. For
    example, if the given field is a formula that references another formula which in
    turn references a text field, both the intermediate formula and the text field will
    be returned as dependencies.

    :param field: The field to get dependencies for.
    :return: A set of field ids that the given field depends on.
    :raises CircularFieldDependencyError: If a circular dependency is detected.
    """

    return get_all_field_dependencies_for_fields([field])[field.pk]


def get_all_field_dependencies_for_fields(
    fields: Iterable["Field"],
) -> dict[int, set[int]]:
    """
    Same as `get_all_field_dependencies`, but for several fields in one query.

    The query only collects the dependency edges that can be reached from the given
    fields. Walking them, counting the depth and spotting cycles is then done in
    memory, which keeps the work linear in the number of edges, however many paths
    lead to the same field.

    :param fields: The fields to get dependencies for.
    :return: The ids of the fields each given field depends on, by given field id.
    :raises CircularFieldDependencyError: If a circular dependency is detected.
    """

    field_ids = list({field.pk for field in fields})
    if not field_ids:
        return {}

    graph = _load_reachable_dependency_graph(field_ids)
    max_depth = settings.MAX_FIELD_REFERENCE_DEPTH
    return {
        field_id: _dependencies_within_depth(graph, field_id, max_depth)
        for field_id in field_ids
    }


def _load_reachable_dependency_graph(field_ids: list[int]) -> dict[int, list[int]]:
    """
    Loads, in a single query, every dependency edge on a path that starts at one of
    the given fields. Only the databases the fields live in are looked at, since
    dependencies never cross databases.

    :return: For every field with dependencies, the ids it depends on.
    """

    from baserow.contrib.database.fields.models import Field

    edges_in_database = FieldDependency.objects.filter(
        dependant_id__table__database_id__in=Field.objects_and_trash.filter(
            pk__in=field_ids
        )
        .order_by()
        .values("table__database_id")
    )
    edges_sql, edges_params = edges_in_database.query.get_compiler(
        connection=connection
    ).as_sql()

    # The edges table name and the filter come from the ORM, the ids are parameters.
    # `UNION` drops rows already seen, so every edge is produced at most once and the
    # recursion stops by itself, cycles included.
    sql = f"""
        WITH RECURSIVE edges AS ({edges_sql}),
        reachable(dependant_id, dependency_id) AS (
            SELECT dependant_id, dependency_id
            FROM edges
            WHERE dependant_id = ANY(%s)

            UNION

            SELECT e.dependant_id, e.dependency_id
            FROM edges e
            INNER JOIN reachable r ON e.dependant_id = r.dependency_id
        )
        SELECT dependant_id, dependency_id FROM reachable
    """  # noqa: S608

    graph: dict[int, list[int]] = defaultdict(list)
    with connection.cursor() as cursor:
        cursor.execute(sql, (*edges_params, field_ids))
        for dependant_id, dependency_id in cursor.fetchall():
            if dependency_id is not None:  # Skip broken references.
                graph[dependant_id].append(dependency_id)
    return graph


def _dependencies_within_depth(
    graph: dict[int, list[int]], root: int, max_depth: int
) -> set[int]:
    """
    :return: All ids reachable from `root` in at most `max_depth` steps.
    :raises CircularFieldDependencyError: If following those steps leads back to a
        field that was already passed on the way.
    """

    distance = {root: 0}
    queue = deque([root])
    while queue:
        node = queue.popleft()
        if distance[node] >= max_depth:
            continue
        for neighbour in graph.get(node, ()):
            if neighbour not in distance:
                distance[neighbour] = distance[node] + 1
                queue.append(neighbour)

    def steps_from(node):
        return graph.get(node, ()) if distance[node] < max_depth else ()

    _raise_if_cycle(distance, steps_from)
    return set(distance) - {root}


def _raise_if_cycle(nodes, steps_from) -> None:
    """Depth first search with explicit state, so deep chains can't overflow the
    interpreter's stack."""

    on_path, finished = set(), set()
    for start in nodes:
        if start in finished:
            continue
        on_path.add(start)
        stack = [(start, iter(steps_from(start)))]
        while stack:
            node, remaining = stack[-1]
            for neighbour in remaining:
                if neighbour in on_path:
                    raise CircularFieldDependencyError()
                if neighbour not in finished:
                    on_path.add(neighbour)
                    stack.append((neighbour, iter(steps_from(neighbour))))
                    break
            else:
                stack.pop()
                on_path.discard(node)
                finished.add(node)
