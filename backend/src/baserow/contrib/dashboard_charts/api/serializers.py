from django.conf import settings

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.contrib.dashboard_charts.charts import (
    ChartSeriesChartType,
    PieChartSeriesChartType,
)
from baserow.contrib.dashboard_charts.models import (
    SERIES_COLOR_REGEX,
    LocalBaserowTableServiceAggregationGroupBy,
    LocalBaserowTableServiceAggregationSortBy,
)


class SeriesConfigSerializer(serializers.Serializer):
    """The style of one series of a chart widget, request and response."""

    series_id = serializers.IntegerField(
        help_text="The id of the series of the data source of the widget."
    )
    series_chart_type = serializers.ChoiceField(
        choices=ChartSeriesChartType.choices,
        help_text="How the series is drawn.",
    )
    series_color = serializers.RegexField(
        SERIES_COLOR_REGEX,
        required=False,
        allow_null=True,
        allow_blank=False,
        help_text="The hex color of the series. Null picks a color automatically.",
    )

    def to_representation(self, instance):
        representation = {
            "series_id": instance.series_id,
            "series_chart_type": instance.series_chart_type,
        }
        # Without a color of its own the chart picks one.
        if instance.series_color:
            representation["series_color"] = instance.series_color
        return representation


class PieChartSeriesConfigSerializer(SeriesConfigSerializer):
    series_chart_type = serializers.ChoiceField(
        choices=PieChartSeriesChartType.choices,
        help_text="How the series is drawn.",
    )


class AggregationSeriesSerializer(serializers.Serializer):
    id = serializers.IntegerField(
        required=False, help_text="The id of the series, when it already exists."
    )
    field_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        default=None,
        help_text="The aggregated field.",
    )
    aggregation_type = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=48,
        help_text="The aggregation computed on the field.",
    )
    trashed = serializers.SerializerMethodField(
        help_text="Whether the field of the series is trashed."
    )

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_trashed(self, instance) -> bool:
        return bool(instance.field_id and instance.field.trashed)


class AggregationGroupBySerializer(serializers.Serializer):
    order = serializers.IntegerField(read_only=True)
    field_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        default=None,
        help_text="The field to group by. Null groups by the id of the rows.",
    )
    mode = serializers.ChoiceField(
        choices=LocalBaserowTableServiceAggregationGroupBy.Mode.choices,
        required=False,
        default=LocalBaserowTableServiceAggregationGroupBy.Mode.COMPLETE,
        help_text="Whether a field with several values groups by the complete "
        "selection or by each selected option.",
    )
    trashed = serializers.SerializerMethodField(
        help_text="Whether the field to group by is trashed."
    )

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_trashed(self, instance) -> bool:
        return bool(instance.field_id and instance.field.trashed)


class AggregationSortBySerializer(serializers.Serializer):
    order = serializers.IntegerField(read_only=True)
    sort_on = serializers.ChoiceField(
        choices=LocalBaserowTableServiceAggregationSortBy.SortOn.choices
    )
    reference = serializers.CharField(max_length=255)
    direction = serializers.ChoiceField(
        choices=LocalBaserowTableServiceAggregationSortBy.Direction.choices,
        required=False,
        default=LocalBaserowTableServiceAggregationSortBy.Direction.ASC,
    )


class PublicGroupedAggregateSerializerMixin(serializers.Serializer):
    """
    The part of a grouped aggregate service the visitors of a publicly shared
    dashboard need to name and format the buckets. The sorts and filters stay
    private.
    """

    def to_representation(self, instance):
        if isinstance(instance, dict):
            return instance

        representation = super().to_representation(instance)
        representation["aggregation_series"] = AggregationSeriesSerializer(
            instance.service_aggregation_series.all(),
            many=True,
            context=self.context,
        ).data
        representation["aggregation_group_bys"] = AggregationGroupBySerializer(
            instance.service_aggregation_group_bys.all(),
            many=True,
            context=self.context,
        ).data
        return representation


class GroupedAggregateSerializerMixin(PublicGroupedAggregateSerializerMixin):
    """
    Adds the series, group bys and sorts of a grouped aggregate service to its
    representation, and reads them from a request into the values the service
    type saves.
    """

    def to_representation(self, instance):
        if isinstance(instance, dict):
            return instance

        representation = super().to_representation(instance)
        representation["aggregation_sorts"] = AggregationSortBySerializer(
            instance.service_aggregation_sorts.all(),
            many=True,
            context=self.context,
        ).data
        return representation

    def to_internal_value(self, data):
        series = data.pop("aggregation_series", None)
        group_bys = data.pop("aggregation_group_bys", None)
        sorts = data.pop("aggregation_sorts", None)
        data = super().to_internal_value(data)
        if series is not None:
            data["service_aggregation_series"] = self._many(
                AggregationSeriesSerializer, series, "aggregation_series"
            )
        if group_bys is not None:
            data["service_aggregation_group_bys"] = self._many(
                AggregationGroupBySerializer, group_bys, "aggregation_group_bys"
            )
        if sorts is not None:
            data["service_aggregation_sorts"] = self._many(
                AggregationSortBySerializer, sorts, "aggregation_sorts"
            )
        return data

    def _many(self, serializer_class, items, name):
        if not isinstance(items, list):
            raise serializers.ValidationError(
                {name: ["Expected a list of items."]}, code="not_a_list"
            )
        try:
            return [
                {
                    **serializer_class(context=self.context).to_internal_value(item),
                }
                for item in items
            ]
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({name: exc.detail}) from exc


class BucketLimitField(serializers.IntegerField):
    """The most buckets a grouped aggregate service returns."""

    def __init__(self, **kwargs):
        super().__init__(
            required=False,
            allow_null=True,
            min_value=1,
            help_text="The maximum number of buckets, the bucket with the other "
            f"values included. At most {settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS}"
            ", null uses that maximum.",
            **kwargs,
        )


class UpdatePremiumDashboardAttributesSerializer(serializers.Serializer):
    show_logo = serializers.BooleanField(
        required=False,
        help_text="Whether the Baserow logo is shown on the publicly shared "
        "dashboard and its password page.",
    )
