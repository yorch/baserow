from django.apps import AppConfig


class DashboardChartsConfig(AppConfig):
    name = "baserow.contrib.dashboard_charts"

    def ready(self):
        from baserow.contrib.dashboard.tools.registries import (
            widget_tool_type_registry,
        )
        from baserow.contrib.dashboard.widgets.registries import widget_type_registry
        from baserow.contrib.database.fields.field_aggregations import (
            AverageFieldAggregationType,
            CheckedFieldAggregationType,
            CheckedPercentageFieldAggregationType,
            CountFieldAggregationType,
            EmptyCountFieldAggregationType,
            EmptyPercentageFieldAggregationType,
            MaxFieldAggregationType,
            MedianFieldAggregationType,
            MinFieldAggregationType,
            NotCheckedFieldAggregationType,
            NotCheckedPercentageFieldAggregationType,
            NotEmptyCountFieldAggregationType,
            NotEmptyPercentageFieldAggregationType,
            StdDevFieldAggregationType,
            SumFieldAggregationType,
            UniqueCountFieldAggregationType,
            VarianceFieldAggregationType,
        )
        from baserow.core.registries import plugin_registry
        from baserow.core.services.registries import service_type_registry

        from .plugins import DashboardChartsPlugin
        from .registries import grouped_aggregation_registry
        from .service_types import LocalBaserowGroupedAggregateRowsUserServiceType
        from .tool_types import ChartWidgetToolType, PieChartWidgetToolType
        from .widget_types import ChartWidgetType, PieChartWidgetType

        plugin_registry.register(DashboardChartsPlugin())

        for aggregation_type in [
            CountFieldAggregationType,
            EmptyCountFieldAggregationType,
            NotEmptyCountFieldAggregationType,
            CheckedFieldAggregationType,
            NotCheckedFieldAggregationType,
            EmptyPercentageFieldAggregationType,
            NotEmptyPercentageFieldAggregationType,
            CheckedPercentageFieldAggregationType,
            NotCheckedPercentageFieldAggregationType,
            UniqueCountFieldAggregationType,
            MinFieldAggregationType,
            MaxFieldAggregationType,
            SumFieldAggregationType,
            AverageFieldAggregationType,
            StdDevFieldAggregationType,
            VarianceFieldAggregationType,
            MedianFieldAggregationType,
        ]:
            grouped_aggregation_registry.register(aggregation_type())

        service_type_registry.register(
            LocalBaserowGroupedAggregateRowsUserServiceType()
        )
        widget_type_registry.register(ChartWidgetType())
        widget_type_registry.register(PieChartWidgetType())
        widget_tool_type_registry.register(ChartWidgetToolType())
        widget_tool_type_registry.register(PieChartWidgetToolType())
