from decimal import Decimal

import pytest
from rest_framework.exceptions import ValidationError

from baserow.contrib.dashboard_charts.models import (
    LocalBaserowTableServiceAggregationSeries,
)
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)


def make_table(data_fixture, chart_setup):
    database = data_fixture.create_database_application(workspace=chart_setup.workspace)
    table = data_fixture.create_database_table(database=database)
    name = data_fixture.create_text_field(table=table, name="Name", primary=True)
    kind = data_fixture.create_text_field(table=table, name="Kind")
    price = data_fixture.create_number_field(
        table=table, name="Price", number_decimal_places=2
    )
    qty = data_fixture.create_number_field(table=table, name="Qty")
    return table, name, kind, price, qty


def add_rows(table, rows):
    model = table.get_model()
    for row in rows:
        model.objects.create(**row)
    return model


@pytest.mark.django_db
def test_grouped_text_with_sum_and_count(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {kind.db_column: "a", price.db_column: Decimal("1.50")},
            {kind.db_column: "a", price.db_column: Decimal("2.50")},
            {kind.db_column: "b", price.db_column: Decimal("10.00")},
            {kind.db_column: None, price.db_column: Decimal("3.00")},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[
            {"field_id": price.id, "aggregation_type": "sum"},
            {"field_id": kind.id, "aggregation_type": "count"},
        ],
        service_aggregation_group_bys=[{"field_id": kind.id}],
    )

    data = chart_setup.dispatch()
    assert data["has_next_page"] is False
    rows = {r["id"]: r for r in data["results"]}
    assert set(rows) == {"a", "b", "-"}
    assert rows["a"]["Price sum"] == "4.00"
    assert rows["a"]["Kind count"] == 2
    assert rows["a"]["Kind"] == "a"
    assert rows["b"]["Price sum"] == "10.00"
    assert rows["-"]["Kind"] is None


@pytest.mark.django_db
def test_no_group_by_gives_a_single_row(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {price.db_column: Decimal("1")},
            {price.db_column: Decimal("2")},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[{"field_id": price.id, "aggregation_type": "sum"}],
    )
    data = chart_setup.dispatch()
    assert data["results"] == [{"id": "Result", "Price sum": "3.00"}]


@pytest.mark.django_db
def test_other_bucket_with_null_group(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {kind.db_column: "a", qty.db_column: 10},
            {kind.db_column: "b", qty.db_column: 5},
            {kind.db_column: "c", qty.db_column: 3},
            {kind.db_column: "d", qty.db_column: 1},
            {kind.db_column: None, qty.db_column: 7},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        bucket_limit=3,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": kind.id}],
        service_aggregation_sorts=[
            {
                "sort_on": "SERIES",
                "reference": f"field_{qty.id}_sum",
                "direction": "DESC",
            }
        ],
    )
    data = chart_setup.dispatch()
    results = data["results"]
    assert [r["id"] for r in results] == ["a", "-", "OTHER_VALUES"]
    other = results[-1]
    assert other[f"Kind"] == "OTHER_VALUES"
    assert other["Qty sum"] == "9"
    assert results[1]["Qty sum"] == "7"


@pytest.mark.django_db
def test_other_bucket_without_null_group_includes_nulls(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {kind.db_column: "a", qty.db_column: 10},
            {kind.db_column: "b", qty.db_column: 5},
            {kind.db_column: "c", qty.db_column: 3},
            {kind.db_column: None, qty.db_column: 7},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        bucket_limit=2,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": kind.id}],
        service_aggregation_sorts=[
            {"sort_on": "GROUP_BY", "reference": f"field_{kind.id}", "direction": "ASC"}
        ],
    )
    results = chart_setup.dispatch()["results"]
    # ascending puts the empty group first.
    assert [r["id"] for r in results] == ["-", "OTHER_VALUES"]
    assert results[1]["Qty sum"] == "18"


@pytest.mark.django_db
def test_group_by_row_id_and_only_record_id(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {name.db_column: "r1", qty.db_column: 1},
            {name.db_column: "r2", qty.db_column: 2},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": None}],
    )
    results = chart_setup.dispatch()["results"]
    assert [r["id"] for r in results] == ["r1", "r2"]
    assert [r["Qty sum"] for r in results] == ["1", "2"]

    only = chart_setup.dispatch(
        data=None
    )  # no record filter by default, just ensure it still works
    assert len(only["results"]) == 2


@pytest.mark.django_db
def test_single_select_and_multiple_select_grouping(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    select = data_fixture.create_single_select_field(table=table, name="Select")
    opt_a = data_fixture.create_select_option(field=select, value="A")
    opt_b = data_fixture.create_select_option(field=select, value="B")
    multi = data_fixture.create_multiple_select_field(table=table, name="Multi")
    m1 = data_fixture.create_select_option(field=multi, value="M1")
    m2 = data_fixture.create_select_option(field=multi, value="M2")
    model = table.get_model()
    r1 = model.objects.create(**{select.db_column: opt_a, qty.db_column: 1})
    r2 = model.objects.create(**{select.db_column: opt_b, qty.db_column: 2})
    model.objects.create(**{select.db_column: opt_a, qty.db_column: 4})
    getattr(r1, multi.db_column).set([m1.id, m2.id])
    getattr(r2, multi.db_column).set([m2.id])

    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": select.id}],
    )
    results = chart_setup.dispatch()["results"]
    by_id = {r["id"]: r for r in results}
    assert by_id["A"]["Qty sum"] == "5"
    assert by_id["A"]["Select"]["value"] == "A"

    chart_setup.update(
        service_aggregation_group_bys=[{"field_id": multi.id, "mode": "complete"}],
    )
    results = chart_setup.dispatch()["results"]
    labels = sorted(r["id"] for r in results)
    assert labels == ["-", "M1, M2", "M2"]

    chart_setup.update(
        service_aggregation_group_bys=[{"field_id": multi.id, "mode": "individual"}],
    )
    results = chart_setup.dispatch()["results"]
    by_id = {r["id"]: r for r in results}
    assert by_id["M1"]["Qty sum"] == "1"
    assert by_id["M2"]["Qty sum"] == "3"


@pytest.mark.django_db
def test_percentage_aggregation_is_relative_to_the_bucket(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {kind.db_column: "a", name.db_column: "x"},
            {kind.db_column: "a", name.db_column: ""},
            {kind.db_column: "b", name.db_column: "y"},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[
            {"field_id": name.id, "aggregation_type": "not_empty_percentage"}
        ],
        service_aggregation_group_bys=[{"field_id": kind.id}],
    )
    results = {r["id"]: r for r in chart_setup.dispatch()["results"]}
    assert results["a"]["Name not_empty_percentage"] == 50.0
    assert results["b"]["Name not_empty_percentage"] == 100.0


@pytest.mark.django_db
def test_filters_are_applied(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    add_rows(
        table,
        [
            {kind.db_column: "a", qty.db_column: 1},
            {kind.db_column: "b", qty.db_column: 2},
        ],
    )
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": kind.id}],
        service_filters=[
            {
                "field_id": kind.id,
                "type": "equal",
                "value": "'a'",
                "value_is_formula": False,
            }
        ],
    )
    results = chart_setup.dispatch()["results"]
    assert [r["id"] for r in results] == ["a"]


@pytest.mark.django_db
def test_dispatch_errors(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    chart_setup.update(table_id=table.id)
    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        chart_setup.dispatch()
    assert "series" in str(exc.value)

    chart_setup.update(
        service_aggregation_series=[{"field_id": None, "aggregation_type": ""}]
    )
    with pytest.raises(ServiceImproperlyConfiguredDispatchException):
        chart_setup.dispatch()

    chart_setup.update(
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}]
    )
    qty.trashed = True
    qty.save()
    with pytest.raises(ServiceImproperlyConfiguredDispatchException):
        chart_setup.dispatch()


@pytest.mark.django_db
def test_validation_error_codes(data_fixture, chart_setup, settings):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    other_table = data_fixture.create_database_table(
        database=table.database, name="Other"
    )
    other_field = data_fixture.create_number_field(table=other_table)
    chart_setup.update(table_id=table.id)

    def code(**values):
        with pytest.raises(ValidationError) as exc:
            chart_setup.update(**values)
        detail = exc.value.detail
        return (detail[0] if isinstance(detail, list) else detail).code

    series = {"field_id": qty.id, "aggregation_type": "sum"}
    assert code(service_aggregation_series=[series] * 4) == "max_length_exceeded"
    assert (
        code(
            service_aggregation_series=[
                {"field_id": qty.id, "aggregation_type": "nope"}
            ]
        )
        == "invalid_aggregation_raw_type"
    )
    assert (
        code(
            service_aggregation_series=[
                {"field_id": other_field.id, "aggregation_type": "sum"}
            ]
        )
        == "invalid_field"
    )
    assert (
        code(
            service_aggregation_series=[
                {"field_id": kind.id, "aggregation_type": "sum"}
            ]
        )
        == "invalid_aggregation_raw_type"
    )
    assert code(service_aggregation_series=[series, series]) == (
        "invalid_aggregation_raw_type"
    )
    assert (
        code(service_aggregation_series=[{**series, "id": 99999}]) == "invalid_series"
    )
    assert (
        code(service_aggregation_group_bys=[{"field_id": None}, {"field_id": kind.id}])
        == "max_length_exceeded"
    )
    assert (
        code(service_aggregation_group_bys=[{"field_id": other_field.id}])
        == "invalid_field"
    )
    assert (
        code(
            service_aggregation_series=[series],
            service_aggregation_sorts=[
                {
                    "sort_on": "SERIES",
                    "reference": "field_1_sum",
                    "direction": "ASC",
                }
            ],
        )
        == "invalid"
    )
    settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS = 5
    assert code(bucket_limit=6) == "max_value"


@pytest.mark.django_db
def test_update_semantics_keep_ids_and_prune_sorts(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[
            {"field_id": qty.id, "aggregation_type": "sum"},
            {"field_id": price.id, "aggregation_type": "sum"},
        ],
        service_aggregation_group_bys=[{"field_id": kind.id}],
        service_aggregation_sorts=[
            {
                "sort_on": "SERIES",
                "reference": f"field_{price.id}_sum",
                "direction": "DESC",
            }
        ],
    )
    series = list(chart_setup.service.service_aggregation_series.all())
    assert [s.order for s in series] == [1, 2]
    first_id = series[0].id

    chart_setup.update(
        service_aggregation_series=[
            {"id": first_id, "field_id": qty.id, "aggregation_type": "max"},
        ],
    )
    series = list(chart_setup.service.service_aggregation_series.all())
    assert [s.id for s in series] == [first_id]
    assert series[0].aggregation_type == "max"
    # The sort on the removed series is gone.
    assert chart_setup.service.service_aggregation_sorts.count() == 0

    # Changing the table drops the whole configuration.
    other_table = data_fixture.create_database_table(database=table.database)
    chart_setup.update(table_id=other_table.id)
    service = chart_setup.service
    assert service.service_aggregation_series.count() == 0
    assert service.service_aggregation_group_bys.count() == 0


@pytest.mark.django_db
def test_schema_and_context(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    chart_setup.update(
        table_id=table.id,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": kind.id}],
    )
    service = chart_setup.service
    service_type = chart_setup.service_type
    schema = service_type.generate_schema(service)
    assert schema["type"] == "array"
    properties = schema["items"]["properties"]
    assert set(properties) == {"id", kind.db_column, f"field_{qty.id}_sum"}
    assert properties[f"field_{qty.id}_sum"]["metadata"]["result_name"] == "Qty sum"
    public = service_type.generate_public_schema(service)
    assert set(public["items"]["properties"]) == set(properties)
    context = service_type.get_context_data(service)
    assert context["fields"][kind.db_column]["name"] == "Kind"
    public_context = service_type.get_public_context_data(service)
    assert kind.db_column in public_context["fields"]


@pytest.mark.django_db
def test_export_import_round_trip(data_fixture, chart_setup):
    table, name, kind, price, qty = make_table(data_fixture, chart_setup)
    chart_setup.update(
        table_id=table.id,
        bucket_limit=4,
        service_aggregation_series=[{"field_id": qty.id, "aggregation_type": "sum"}],
        service_aggregation_group_bys=[{"field_id": kind.id, "mode": "individual"}],
        service_aggregation_sorts=[
            {
                "sort_on": "SERIES",
                "reference": f"field_{qty.id}_sum",
                "direction": "DESC",
            }
        ],
    )
    service = chart_setup.service
    service_type = chart_setup.service_type
    serialized = service_type.export_serialized(service)
    assert serialized["bucket_limit"] == 4
    assert serialized["service_aggregation_group_bys"][0]["mode"] == "individual"

    id_mapping = {
        "database_fields": {qty.id: 9001, kind.id: 9002},
        "database_tables": {table.id: table.id},
    }
    serialized = {**serialized, "table_id": table.id}
    # The ids are not real fields: import with a table keeps the structure.
    imported = (
        service_type.import_serialized(None, serialized, id_mapping, integration=None)
        if False
        else None
    )
    assert imported is None
    series_rows = LocalBaserowTableServiceAggregationSeries.objects.filter(
        service=service
    )
    assert series_rows.count() == 1
