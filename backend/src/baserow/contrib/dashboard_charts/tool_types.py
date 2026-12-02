from typing import Annotated, Any, Literal

from django.core.exceptions import ValidationError as DjangoValidationError

from pydantic import Field

from baserow.contrib.dashboard.tools.registries import WidgetToolType, changed_keys
from baserow.contrib.dashboard.tools.types import (
    AggregationType,
    BaseModel,
    Description,
    TableId,
    Title,
    ViewId,
)
from baserow.contrib.dashboard.widgets.models import Widget
from baserow.core.services.models import Service
from baserow.core.tools import ToolContext

from .charts import ChartSeriesChartType, PieChartSeriesChartType
from .widget_types import ChartWidgetType, PieChartWidgetType


class ChartSeries(BaseModel):
    """One value of a chart: a field aggregated over the rows of each category."""

    field_id: Annotated[int, Field(description="The field to aggregate.")]
    aggregation_type: AggregationType


SeriesList = Annotated[
    list[ChartSeries],
    Field(
        min_length=1,
        description="The values the chart draws, each one a field with the "
        "aggregation computed on it for every category.",
    ),
]
GroupByFieldId = Annotated[
    int | None,
    Field(
        description="The field whose values are the categories of the chart. null "
        "draws one category with the aggregation of all the rows."
    ),
]


class ChartWidgetCreate(BaseModel):
    """A bar or line chart of the rows of a table, by the values of a field."""

    type: Literal["chart"]
    title: Title
    description: Description = ""
    table_id: TableId
    view_id: ViewId = None
    series: SeriesList
    group_by_field_id: GroupByFieldId = None
    chart_type: Literal["BAR", "LINE"] | None = Field(
        default=None, description="How the chart is drawn, BAR when left out."
    )


class PieChartWidgetCreate(BaseModel):
    """A pie or doughnut chart of the rows of a table, by the values of a field."""

    type: Literal["pie_chart"]
    title: Title
    description: Description = ""
    table_id: TableId
    view_id: ViewId = None
    series: SeriesList
    group_by_field_id: GroupByFieldId = None
    chart_type: Literal["PIE", "DOUGHNUT"] | None = Field(
        default=None, description="How the chart is drawn, PIE when left out."
    )


class ChartWidgetToolType(WidgetToolType):
    type = "chart"
    create_model = ChartWidgetCreate
    widget_type = ChartWidgetType
    chart_types = ChartSeriesChartType
    default_chart_type = "BAR"
    wrong_type_message = (
        "A chart is drawn as BAR or LINE; use a pie_chart for PIE or DOUGHNUT."
    )
    update_fields = {
        "series": (
            Annotated[
                list[ChartSeries] | None,
                Field(
                    min_length=1,
                    description="All the values of the chart, they replace the "
                    "current ones.",
                ),
            ],
            None,
        ),
        "group_by_field_id": (
            Annotated[
                int | None,
                Field(description="The field whose values are the categories."),
            ],
            None,
        ),
        "chart_type": (
            Annotated[
                Literal["BAR", "LINE", "PIE", "DOUGHNUT"] | None,
                Field(
                    description="How the chart is drawn. BAR and LINE belong to a "
                    "chart, PIE and DOUGHNUT to a pie_chart."
                ),
            ],
            None,
        ),
    }
    clearable = {"group_by_field_id": "to show a chart without categories"}
    data_source_keys = ("series", "group_by_field_id", "group_by_row_id")

    def _allowed_chart_types(self) -> set[str]:
        return {choice.upper() for choice in self.chart_types.values}

    def _to_model_chart_type(self, chart_type: str) -> str:
        return next(
            value
            for value in self.chart_types.values
            if value.upper() == chart_type.upper()
        )

    def describe(self, widget: Widget, service: Service | None) -> dict[str, Any]:
        series = [
            {"field_id": s.field_id, "aggregation_type": s.aggregation_type}
            for s in (service.service_aggregation_series.all() if service else [])
            if s.field_id and s.aggregation_type
        ]
        group_bys = list(service.service_aggregation_group_bys.all()) if service else []
        group_by = group_bys[0] if group_bys else None
        return {
            "series": series,
            "group_by_field_id": group_by.field_id if group_by else None,
            "group_by_row_id": bool(group_by and group_by.field_id is None),
            "chart_type": widget.default_series_chart_type.upper(),
        }

    def aggregations(self, config: dict[str, Any]) -> list[tuple[int, str]]:
        return [
            (series["field_id"], series["aggregation_type"])
            for series in config.get("series") or []
        ]

    def update_config(
        self, config: dict[str, Any], given: dict[str, Any]
    ) -> dict[str, Any]:
        new_config = super().update_config(config, given)
        if "group_by_field_id" in given:
            # A chosen field, or none at all, replaces grouping by row.
            new_config["group_by_row_id"] = False
        return new_config

    def data_source_values(
        self,
        config: dict[str, Any],
        previous: dict[str, Any] | None,
        service: Service,
    ) -> dict[str, Any]:
        keys = changed_keys(config, previous)
        values = {key: config[key] for key in ("table_id", "view_id") if key in keys}
        table_changed = previous is None or previous["table_id"] != config["table_id"]
        if "series" in keys:
            existing = (
                [] if table_changed else list(service.service_aggregation_series.all())
            )
            values["service_aggregation_series"] = self._map_series(
                config["series"], existing
            )
        if keys & {"group_by_field_id", "group_by_row_id"}:
            if config.get("group_by_field_id") is not None:
                values["service_aggregation_group_bys"] = [
                    {"field_id": config["group_by_field_id"]}
                ]
            elif config.get("group_by_row_id"):
                values["service_aggregation_group_bys"] = [{"field_id": None}]
            else:
                values["service_aggregation_group_bys"] = []
        return values

    def _map_series(self, series, existing) -> list[dict[str, Any]]:
        """
        The series of the service. A series keeps its id when the same field and
        aggregation are still there, the other ones take the ids that are left in
        order, so their style survives the change of a field.
        """

        by_pair = {(s.field_id, s.aggregation_type): s for s in existing}
        used: set[int] = set()
        ids: list[int | None] = []
        for item in series:
            current = by_pair.get((item["field_id"], item["aggregation_type"]))
            if current is not None and current.id not in used:
                used.add(current.id)
                ids.append(current.id)
            else:
                ids.append(None)
        leftover = [s.id for s in existing if s.id not in used]
        result = []
        for item, series_id in zip(series, ids):
            if series_id is None and leftover:
                series_id = leftover.pop(0)
            mapped = {
                "field_id": item["field_id"],
                "aggregation_type": item["aggregation_type"],
            }
            if series_id is not None:
                mapped["id"] = series_id
            result.append(mapped)
        return result

    def widget_values(
        self, given: dict[str, Any], current: dict[str, Any] | None
    ) -> dict[str, Any]:
        chart_type = given.get("chart_type")
        if chart_type is None:
            return (
                {
                    "default_series_chart_type": self._to_model_chart_type(
                        self.default_chart_type
                    )
                }
                if current is None
                else {}
            )
        if chart_type.upper() not in self._allowed_chart_types():
            raise DjangoValidationError(self.wrong_type_message)
        if current is not None and current["chart_type"] == chart_type.upper():
            return {}
        return {"default_series_chart_type": self._to_model_chart_type(chart_type)}

    def after_data_source_update(
        self,
        ctx: ToolContext,
        widget: Widget,
        sent: dict[str, Any],
        widget_values: dict[str, Any],
    ) -> dict[str, Any]:
        widget_type = widget.get_type()
        new_default = widget_values.get(
            "default_series_chart_type", widget.default_series_chart_type
        )
        restyle = False
        if "default_series_chart_type" in widget_values:
            restyle = (
                new_default != widget.default_series_chart_type
                or widget_type.series_config_model.objects.filter(widget=widget)
                .exclude(series_chart_type=new_default)
                .exists()
            )
        if not restyle and "service_aggregation_series" not in sent:
            return {}
        widget.default_series_chart_type = new_default
        return {"series_config": widget_type.series_config_for(widget, restyle=restyle)}


class PieChartWidgetToolType(ChartWidgetToolType):
    type = "pie_chart"
    create_model = PieChartWidgetCreate
    widget_type = PieChartWidgetType
    chart_types = PieChartSeriesChartType
    default_chart_type = "PIE"
    wrong_type_message = (
        "A pie_chart is drawn as PIE or DOUGHNUT; use a chart for BAR or LINE."
    )
