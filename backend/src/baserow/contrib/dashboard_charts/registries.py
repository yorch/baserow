from baserow.contrib.database.fields.registries import FieldAggregationTypeRegistry


class GroupedAggregationTypeRegistry(FieldAggregationTypeRegistry):
    """
    The aggregations a grouped aggregate service can compute for each of its
    buckets. They are field aggregations that give one number, so the values of
    the series of a chart can be drawn. Aggregations that give a date or a
    distribution are not part of it.
    """

    name = "grouped_aggregations"


grouped_aggregation_registry = GroupedAggregationTypeRegistry()
