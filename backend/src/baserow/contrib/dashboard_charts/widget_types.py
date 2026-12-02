from typing import Any

from django.db import IntegrityError, transaction

from rest_framework import serializers

from baserow.contrib.dashboard.data_sources.handler import DashboardDataSourceHandler
from baserow.contrib.dashboard.data_sources.models import DashboardDataSource
from baserow.contrib.dashboard.types import WidgetDict
from baserow.contrib.dashboard.widgets.exceptions import WidgetImproperlyConfigured
from baserow.contrib.dashboard.widgets.mixins import DisplayWidgetTypeMixin
from baserow.contrib.dashboard.widgets.models import Widget
from baserow.contrib.dashboard.widgets.registries import WidgetType
from baserow.contrib.dashboard.widgets.types import UpdatedWidget, WidgetGridLayout
from baserow.core.services.registries import service_type_registry

from .api.serializers import PieChartSeriesConfigSerializer, SeriesConfigSerializer
from .charts import ChartSeriesChartType, PieChartSeriesChartType
from .models import (
    ChartSeriesConfig,
    ChartWidget,
    LocalBaserowTableServiceAggregationSeries,
    PieChartSeriesConfig,
    PieChartWidget,
)
from .service_types import LocalBaserowGroupedAggregateRowsUserServiceType


class SeriesConfigMixin:
    """
    The behaviour the chart widgets share: a data source with series, and a style
    for each of them, stored in `series_config_model`.
    """

    series_config_model: type
    series_config_serializer: type
    chart_types: type

    allowed_fields = [*WidgetType.allowed_fields, "default_series_chart_type"]
    serializer_field_names = [
        "data_source_id",
        "series_config",
        "default_series_chart_type",
    ]
    request_serializer_field_names = ["series_config", "default_series_chart_type"]

    @property
    def request_serializer_field_overrides(self):
        return {
            "series_config": self.series_config_serializer(many=True, required=False)
        }

    @property
    def serializer_field_overrides(self):
        return {
            "data_source_id": serializers.PrimaryKeyRelatedField(
                queryset=DashboardDataSource.objects.all(),
                required=False,
                default=None,
                help_text="References the data source of the widget.",
            ),
            "series_config": self.series_config_serializer(many=True, required=False),
        }

    class SerializedDict(WidgetDict):
        data_source_id: int
        series_config: list
        default_series_chart_type: str

    def enhance_queryset(self, queryset):
        return super().enhance_queryset(queryset).prefetch_related("series_config")

    def prepare_value_for_db(self, values: dict, instance: Widget | None = None):
        if instance is None:
            # The widget gets a data source of its own.
            handler = DashboardDataSourceHandler()
            name = handler.find_unused_data_source_name(
                values["dashboard"], "WidgetDataSource"
            )
            values["data_source"] = handler.create_data_source(
                dashboard=values["dashboard"],
                name=name,
                service_type=service_type_registry.get(
                    LocalBaserowGroupedAggregateRowsUserServiceType.type
                ),
            )
        return values

    def after_delete(self, instance: Widget):
        DashboardDataSourceHandler().delete_data_source(instance.data_source)

    # ------------------------------------------------------------------
    # Series configuration
    # ------------------------------------------------------------------

    def _get_series_ids(self, widget) -> set[int]:
        service_id = widget.data_source.service_id
        if service_id is None:
            return set()
        return set(
            LocalBaserowTableServiceAggregationSeries.objects.filter(
                service_id=service_id
            ).values_list("id", flat=True)
        )

    def series_config_for(self, widget, restyle: bool = False) -> list[dict[str, Any]]:
        """
        The configuration of every series of the data source of the widget. A
        series that has a configuration keeps its chart type, unless the series
        are restyled, and all take the default type of the widget. The color is
        left out, so an update keeps it.

        :param widget: The specific widget.
        :param restyle: Whether every series takes the default type.
        :return: The configuration of the series, to update the widget with.
        """

        existing = {
            config.series_id: config.series_chart_type
            for config in self.series_config_model.objects.filter(widget=widget)
        }
        series_ids = LocalBaserowTableServiceAggregationSeries.objects.filter(
            service_id=widget.data_source.service_id
        ).values_list("id", flat=True)
        return [
            {
                "series_id": series_id,
                "series_chart_type": (
                    widget.default_series_chart_type
                    if restyle or series_id not in existing
                    else existing[series_id]
                ),
            }
            for series_id in series_ids
        ]

    def export_prepared_values(self, instance: Widget):
        values = super().export_prepared_values(instance)
        values["default_series_chart_type"] = instance.default_series_chart_type
        values["series_config"] = [
            {
                "series_id": config.series_id,
                "series_chart_type": config.series_chart_type,
                "series_color": config.series_color,
            }
            for config in self.series_config_model.objects.filter(
                widget=instance
            ).order_by("id")
        ]
        return values

    def after_update(self, updated_widget: UpdatedWidget, **kwargs) -> UpdatedWidget:
        updated_widget = super().after_update(updated_widget, **kwargs)
        widget = updated_widget.widget
        if kwargs.get("series_config") is not None:
            self._update_series_config(widget, kwargs["series_config"])
            cache = getattr(widget, "_prefetched_objects_cache", None)
            if cache:
                cache.pop("series_config", None)
            updated_widget.new_values = self.export_prepared_values(widget)
        return updated_widget

    def _update_series_config(self, widget, series_config: list[dict[str, Any]]):
        series_ids = [item["series_id"] for item in series_config]
        if len(set(series_ids)) != len(series_ids):
            raise WidgetImproperlyConfigured(
                "The series id cannot be repeated in the configuration."
            )
        if not set(series_ids) <= self._get_series_ids(widget):
            raise WidgetImproperlyConfigured(
                "The series id cannot be used with the widget."
            )

        existing = {
            config.series_id: config
            for config in self.series_config_model.objects.filter(widget=widget)
        }
        try:
            with transaction.atomic():
                to_create = []
                for item in series_config:
                    config = existing.get(item["series_id"])
                    if config is not None:
                        config.series_chart_type = item["series_chart_type"]
                        if "series_color" in item:
                            config.series_color = item["series_color"]
                        config.save()
                    else:
                        to_create.append(
                            self.series_config_model(
                                widget=widget,
                                series_id=item["series_id"],
                                series_chart_type=item.get(
                                    "series_chart_type",
                                    widget.default_series_chart_type,
                                ),
                                series_color=item.get("series_color"),
                            )
                        )
                self.series_config_model.objects.bulk_create(to_create)
                self.series_config_model.objects.filter(widget=widget).exclude(
                    series_id__in=series_ids
                ).delete()
        except IntegrityError as exc:
            raise WidgetImproperlyConfigured(
                "The series id cannot be repeated in the configuration."
            ) from exc

    # ------------------------------------------------------------------
    # Import and export
    # ------------------------------------------------------------------

    def serialize_property(
        self,
        instance: Widget,
        prop_name: str,
        import_export_config=None,
        files_zip=None,
        storage=None,
        cache=None,
    ):
        if prop_name == "data_source_id":
            return instance.data_source_id
        if prop_name == "series_config":
            return [
                {
                    "series_id": config.series_id,
                    "series_chart_type": config.series_chart_type,
                    **(
                        {"series_color": config.series_color}
                        if config.series_color
                        else {}
                    ),
                }
                for config in self.series_config_model.objects.filter(
                    widget=instance
                ).order_by("id")
            ]
        return super().serialize_property(
            instance,
            prop_name,
            import_export_config=import_export_config,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
        )

    def deserialize_property(
        self,
        prop_name: str,
        value: Any,
        id_mapping: dict[str, Any],
        **kwargs,
    ) -> Any:
        if prop_name == "data_source_id" and value:
            return id_mapping["dashboard_data_sources"][value]
        return super().deserialize_property(prop_name, value, id_mapping, **kwargs)

    def create_instance_from_serialized(self, serialized_values, id_mapping, **kwargs):
        series_config = serialized_values.pop("series_config", [])
        widget = super().create_instance_from_serialized(
            serialized_values, id_mapping=id_mapping, **kwargs
        )
        series_mapping = id_mapping.get("service_aggregation_series", {})
        configs = [
            self.series_config_model(
                widget=widget,
                series_id=series_mapping[item["series_id"]],
                series_chart_type=item["series_chart_type"],
                series_color=item.get("series_color"),
            )
            for item in series_config
            if item["series_id"] in series_mapping
        ]
        self.series_config_model.objects.bulk_create(configs)
        return widget


class ChartWidgetType(SeriesConfigMixin, DisplayWidgetTypeMixin, WidgetType):
    type = "chart"
    model_class = ChartWidget
    series_config_model = ChartSeriesConfig
    series_config_serializer = SeriesConfigSerializer
    chart_types = ChartSeriesChartType
    grid_layout = WidgetGridLayout(
        default_width=6,
        default_height=9,
        min_width=3,
        min_height=8,
        max_width=6,
        max_height=16,
    )


class PieChartWidgetType(SeriesConfigMixin, DisplayWidgetTypeMixin, WidgetType):
    type = "pie_chart"
    model_class = PieChartWidget
    series_config_model = PieChartSeriesConfig
    series_config_serializer = PieChartSeriesConfigSerializer
    chart_types = PieChartSeriesChartType
    grid_layout = WidgetGridLayout(
        default_width=3,
        default_height=9,
        min_width=3,
        min_height=8,
        max_width=6,
        max_height=16,
    )
