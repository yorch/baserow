import pytest

from baserow.contrib.database.fields.dependencies.circular_reference_checker import (
    get_all_field_dependencies,
    get_all_field_dependencies_for_fields,
    will_cause_circular_dep,
)
from baserow.contrib.database.fields.dependencies.exceptions import (
    CircularFieldDependencyError,
)
from baserow.contrib.database.fields.dependencies.models import FieldDependency


def make_fields(data_fixture, count):
    first = data_fixture.create_text_field()
    return [first] + [
        data_fixture.create_text_field(table=first.table) for _ in range(count - 1)
    ]


def link(dependant, dependency):
    FieldDependency.objects.create(dependant=dependant, dependency=dependency)


@pytest.mark.django_db
def test_no_fields_does_not_query(data_fixture, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert get_all_field_dependencies_for_fields([]) == {}


@pytest.mark.django_db
def test_a_field_without_dependencies(data_fixture):
    (field,) = make_fields(data_fixture, 1)
    assert get_all_field_dependencies(field) == set()


@pytest.mark.django_db
def test_direct_and_indirect_dependencies_are_returned(data_fixture):
    a, b, c, d = make_fields(data_fixture, 4)
    link(a, b)
    link(b, c)

    assert get_all_field_dependencies(a) == {b.id, c.id}
    assert get_all_field_dependencies(b) == {c.id}
    assert get_all_field_dependencies(c) == set()
    assert get_all_field_dependencies(d) == set()


@pytest.mark.django_db
def test_several_fields_are_resolved_in_one_query(
    data_fixture, django_assert_num_queries
):
    a, b, c, d = make_fields(data_fixture, 4)
    link(a, b)
    link(b, c)
    link(d, c)

    with django_assert_num_queries(1):
        result = get_all_field_dependencies_for_fields([a, b, c, d, a])

    assert result == {a.id: {b.id, c.id}, b.id: {c.id}, c.id: set(), d.id: {c.id}}


@pytest.mark.django_db
def test_shared_dependencies_in_a_diamond_are_returned_once(data_fixture):
    top, left, right, bottom = make_fields(data_fixture, 4)
    link(top, left)
    link(top, right)
    link(left, bottom)
    link(right, bottom)

    assert get_all_field_dependencies(top) == {left.id, right.id, bottom.id}


@pytest.mark.django_db
def test_trashed_fields_are_still_dependencies(data_fixture):
    a, b = make_fields(data_fixture, 2)
    link(a, b)
    b.trashed = True
    b.save()

    assert get_all_field_dependencies(a) == {b.id}


@pytest.mark.django_db
def test_broken_references_are_ignored(data_fixture):
    a, b = make_fields(data_fixture, 2)
    FieldDependency.objects.create(
        dependant=a, dependency=None, via=None, broken_reference_field_name="gone"
    )
    link(a, b)

    assert get_all_field_dependencies(a) == {b.id}


@pytest.mark.django_db
def test_dependencies_of_other_databases_are_not_followed(data_fixture):
    a, b = make_fields(data_fixture, 2)
    other = data_fixture.create_text_field()
    link(b, other)
    link(a, b)

    # Rows are only read for the database of the requested fields, and the
    # dependencies it holds are all inside it.
    assert get_all_field_dependencies(a) == {b.id, other.id}
    assert get_all_field_dependencies(other) == set()


@pytest.mark.django_db
def test_will_cause_circular_dep(data_fixture):
    a, b, c = make_fields(data_fixture, 3)
    link(a, b)
    link(b, c)

    # c depending on a would close the loop, a depending on c would not.
    assert will_cause_circular_dep(c, a)
    assert not will_cause_circular_dep(a, c)


@pytest.mark.django_db
@pytest.mark.parametrize("size", [1, 2, 5])
def test_a_cycle_raises(data_fixture, size):
    fields = make_fields(data_fixture, size)
    for index, field in enumerate(fields):
        link(field, fields[(index + 1) % size])

    for field in fields:
        with pytest.raises(CircularFieldDependencyError):
            get_all_field_dependencies(field)


@pytest.mark.django_db
def test_a_cycle_further_down_raises_for_every_field_leading_to_it(data_fixture):
    entry, a, b = make_fields(data_fixture, 3)
    link(entry, a)
    link(a, b)
    link(b, a)

    with pytest.raises(CircularFieldDependencyError):
        get_all_field_dependencies(entry)
    # One bad field in the batch is reported, rather than silently skipped.
    with pytest.raises(CircularFieldDependencyError):
        get_all_field_dependencies_for_fields([entry, a])


@pytest.mark.django_db
def test_a_dense_graph_with_many_paths_finishes(data_fixture):
    # Layers fully linked to the next one have 3**layers paths from top to
    # bottom, which would never finish if paths were enumerated.
    layers = 12
    width = 3
    fields = make_fields(data_fixture, layers * width)
    for layer in range(layers - 1):
        for dependant in fields[layer * width : (layer + 1) * width]:
            for dependency in fields[(layer + 1) * width : (layer + 2) * width]:
                link(dependant, dependency)

    result = get_all_field_dependencies(fields[0])
    assert result == {f.id for f in fields[width:]}


@pytest.mark.django_db
def test_the_max_depth_limits_how_far_dependencies_are_followed(data_fixture, settings):
    chain = make_fields(data_fixture, 5)
    for dependant, dependency in zip(chain, chain[1:]):
        link(dependant, dependency)

    settings.MAX_FIELD_REFERENCE_DEPTH = 2
    assert get_all_field_dependencies(chain[0]) == {chain[1].id, chain[2].id}

    settings.MAX_FIELD_REFERENCE_DEPTH = 10
    assert get_all_field_dependencies(chain[0]) == {f.id for f in chain[1:]}
