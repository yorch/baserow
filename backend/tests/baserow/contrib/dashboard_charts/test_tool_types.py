import pytest
from pydantic import ValidationError

from baserow.contrib.dashboard.tools.widgets import (
    create_widgets,
    get_widget_data,
    list_widgets,
    update_widgets,
)
from baserow.contrib.dashboard_charts.models import ChartSeriesConfig


def _spec(widget_type, table, kind, amount, **kwargs):
    return {
        "type": widget_type,
        "title": "Chart",
        "table_id": table.id,
        "series": [{"field_id": amount.id, "aggregation_type": "sum"}],
        "group_by_field_id": kind.id,
        **kwargs,
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    "widget_type,default,other",
    [("chart", "BAR", "LINE"), ("pie_chart", "PIE", "DOUGHNUT")],
)
def test_create_chart_and_get_data(tool_ctx, widget_type, default, other):
    ctx, dashboard, table, kind, amount = tool_ctx

    result = create_widgets(
        ctx, dashboard.id, [_spec(widget_type, table, kind, amount)]
    )

    assert result["errors"] == []
    (created,) = result["created"]
    assert created["type"] == widget_type
    assert created["chart_type"] == default
    assert created["group_by_field_id"] == kind.id
    assert created["series"] == [{"field_id": amount.id, "aggregation_type": "sum"}]
    data = get_widget_data(ctx, [created["id"]])["widgets"][0]
    assert data["configured"] is True
    rows = {r["id"]: r for r in data["data"]["results"]}
    assert rows["a"]["Amount sum"] == "5"
    assert rows["b"]["Amount sum"] == "4"

    result = create_widgets(
        ctx,
        dashboard.id,
        [_spec(widget_type, table, kind, amount, chart_type=other)],
    )
    assert result["created"][0]["chart_type"] == other
    assert len(list_widgets(ctx, dashboard.id)["widgets"]) == 2


@pytest.mark.django_db
def test_chart_type_of_the_other_widget_is_refused(tool_ctx):
    ctx, dashboard, table, kind, amount = tool_ctx

    with pytest.raises(ValidationError):
        create_widgets(
            ctx,
            dashboard.id,
            [_spec("pie_chart", table, kind, amount, chart_type="BAR")],
        )

    (created,) = create_widgets(
        ctx, dashboard.id, [_spec("pie_chart", table, kind, amount)]
    )["created"]
    result = update_widgets(ctx, [{"widget_id": created["id"], "chart_type": "BAR"}])
    assert result["errors"]


@pytest.mark.django_db
def test_update_series_keeps_style_and_group_by_can_be_cleared(tool_ctx):
    ctx, dashboard, table, kind, amount = tool_ctx
    (created,) = create_widgets(
        ctx, dashboard.id, [_spec("chart", table, kind, amount)]
    )["created"]
    config_before = ChartSeriesConfig.objects.get(widget_id=created["id"])
    config_before.series_color = "#123456"
    config_before.save()

    result = update_widgets(
        ctx,
        [
            {
                "widget_id": created["id"],
                "series": [{"field_id": amount.id, "aggregation_type": "max"}],
            }
        ],
    )
    assert result["errors"] == [], result
    config = ChartSeriesConfig.objects.get(widget_id=created["id"])
    assert config.id == config_before.id
    assert config.series_color == "#123456"

    result = update_widgets(
        ctx,
        [{"widget_id": created["id"], "clear": ["group_by_field_id"]}],
    )
    assert result["errors"] == [], result
    widget = list_widgets(ctx, dashboard.id)["widgets"][0]
    assert widget["group_by_field_id"] is None
