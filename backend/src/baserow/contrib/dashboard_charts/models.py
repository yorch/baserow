from django.db import models

from baserow.contrib.dashboard.data_sources.models import DashboardDataSource
from baserow.contrib.dashboard.widgets.models import Widget
from baserow.contrib.database.fields.models import Field
from baserow.contrib.integrations.local_baserow.models import (
    LocalBaserowFilterableServiceMixin,
    LocalBaserowViewService,
)
from baserow.core.services.models import Service

from .charts import ChartSeriesChartType, PieChartSeriesChartType

SERIES_COLOR_REGEX = r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"


class LocalBaserowGroupedAggregateRows(
    LocalBaserowViewService, LocalBaserowFilterableServiceMixin
):
    """
    The configuration of the "group and summarize rows" service: a list of
    aggregation series, at most one group by and the sorts of the buckets. They
    live in the related models below.
    """

    bucket_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=None,
        help_text="The maximum number of buckets, the bucket that holds all the "
        "other values included. Null uses the maximum of the server.",
    )


class LocalBaserowTableServiceAggregationSeries(models.Model):
    """One aggregated value of a grouped aggregate service."""

    service = models.ForeignKey(
        Service,
        related_name="service_aggregation_series",
        on_delete=models.CASCADE,
        help_text="The service this series belongs to.",
    )
    field = models.ForeignKey(
        Field,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
        help_text="The aggregated field. Empty while the series is incomplete.",
    )
    aggregation_type = models.CharField(
        max_length=48,
        default="",
        blank=True,
        help_text="The aggregation computed on the field.",
    )
    order = models.PositiveIntegerField()

    class Meta:
        ordering = ("order", "id")


class LocalBaserowTableServiceAggregationGroupBy(models.Model):
    """The field the rows of a grouped aggregate service are grouped by."""

    class Mode(models.TextChoices):
        COMPLETE = "complete", "Complete selection"
        INDIVIDUAL = "individual", "Each selected option"

    service = models.ForeignKey(
        Service,
        related_name="service_aggregation_group_bys",
        on_delete=models.CASCADE,
        help_text="The service this group by belongs to.",
    )
    field = models.ForeignKey(
        Field,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
        help_text="The field to group by. Null groups by the id of the rows.",
    )
    mode = models.CharField(
        max_length=16,
        choices=Mode.choices,
        default=Mode.COMPLETE,
        db_default=Mode.COMPLETE,
        help_text="Whether a field with several values groups by the whole "
        "selection, or by each selected option.",
    )
    order = models.PositiveIntegerField()

    class Meta:
        ordering = ("order", "id")


class LocalBaserowTableServiceAggregationSortBy(models.Model):
    """How the buckets of a grouped aggregate service are ordered."""

    class SortOn(models.TextChoices):
        SERIES = "SERIES", "Series"
        GROUP_BY = "GROUP_BY", "Group by"
        PRIMARY = "PRIMARY", "Primary field"

    class Direction(models.TextChoices):
        ASC = "ASC", "Ascending"
        DESC = "DESC", "Descending"

    service = models.ForeignKey(
        Service,
        related_name="service_aggregation_sorts",
        on_delete=models.CASCADE,
        help_text="The service this sort belongs to.",
    )
    sort_on = models.CharField(max_length=16, choices=SortOn.choices)
    reference = models.CharField(
        max_length=255,
        help_text="What is sorted on: `field_{id}_{aggregation}` for a series, "
        "`field_{id}` for the group by or the primary field.",
    )
    direction = models.CharField(
        max_length=4, choices=Direction.choices, default=Direction.ASC
    )
    order = models.PositiveIntegerField()

    class Meta:
        ordering = ("order", "id")


class ChartWidget(Widget):
    """A bar or line chart of the rows of a table."""

    data_source = models.ForeignKey(
        DashboardDataSource,
        on_delete=models.PROTECT,
        help_text="Data source for fetching the buckets to draw.",
    )
    default_series_chart_type = models.CharField(
        max_length=4,
        choices=ChartSeriesChartType.choices,
        default=ChartSeriesChartType.BAR,
        db_default=ChartSeriesChartType.BAR,
        help_text="How the series that have no type of their own are drawn.",
    )


class ChartSeriesConfig(models.Model):
    """The style of one series of a chart widget."""

    widget = models.ForeignKey(
        ChartWidget, on_delete=models.CASCADE, related_name="series_config"
    )
    series = models.ForeignKey(
        LocalBaserowTableServiceAggregationSeries, on_delete=models.CASCADE
    )
    series_chart_type = models.CharField(
        max_length=4,
        choices=ChartSeriesChartType.choices,
        default=ChartSeriesChartType.BAR,
    )
    series_color = models.CharField(max_length=9, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["series"], name="unique_series")]


class PieChartWidget(Widget):
    """A pie or doughnut chart of the rows of a table."""

    data_source = models.ForeignKey(
        DashboardDataSource,
        on_delete=models.PROTECT,
        help_text="Data source for fetching the buckets to draw.",
    )
    default_series_chart_type = models.CharField(
        max_length=10,
        choices=PieChartSeriesChartType.choices,
        default=PieChartSeriesChartType.PIE,
        db_default=PieChartSeriesChartType.PIE,
        help_text="How the series that have no type of their own are drawn.",
    )


class PieChartSeriesConfig(models.Model):
    """The style of one series of a pie chart widget."""

    widget = models.ForeignKey(
        PieChartWidget, on_delete=models.CASCADE, related_name="series_config"
    )
    series = models.ForeignKey(
        LocalBaserowTableServiceAggregationSeries, on_delete=models.CASCADE
    )
    series_chart_type = models.CharField(
        max_length=10,
        choices=PieChartSeriesChartType.choices,
        default=PieChartSeriesChartType.PIE,
    )
    series_color = models.CharField(max_length=9, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["series"], name="pie_chart_unique_series")
        ]
