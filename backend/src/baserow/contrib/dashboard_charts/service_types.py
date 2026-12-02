import re
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db.models import F, Prefetch, Q

from rest_framework.exceptions import ValidationError as DRFValidationError

from baserow.contrib.database.api.fields.serializers import (
    FieldSerializer,
    serialize_public_field,
)
from baserow.contrib.database.api.rows.serializers import (
    RowSerializer,
    get_row_serializer_class,
)
from baserow.contrib.database.fields.exceptions import IncompatibleField
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import (
    ManyToManyGroupByMixin,
    field_type_registry,
)
from baserow.contrib.database.fields.utils import (
    guess_json_type_from_response_serializer_field,
)
from baserow.contrib.database.views.exceptions import AggregationTypeDoesNotExist
from baserow.contrib.database.views.models import DEFAULT_SORT_TYPE_KEY
from baserow.contrib.database.views.utils import AnnotatedAggregation
from baserow.contrib.integrations.local_baserow.mixins import (
    LocalBaserowTableServiceFilterableMixin,
    import_refinement_field_id,
)
from baserow.contrib.integrations.local_baserow.service_types import (
    LocalBaserowSubjectReadableTablesMixin,
    LocalBaserowViewServiceType,
)
from baserow.core.services.dispatch_context import DispatchContext
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)
from baserow.core.services.models import Service
from baserow.core.services.registries import DispatchTypes, ListServiceTypeMixin
from baserow.core.services.types import DispatchResult, ServiceSubClass
from baserow.core.utils import atomic_if_not_already

from .api.serializers import (
    BucketLimitField,
    GroupedAggregateSerializerMixin,
    PublicGroupedAggregateSerializerMixin,
)
from .models import (
    LocalBaserowGroupedAggregateRows,
    LocalBaserowTableServiceAggregationGroupBy,
    LocalBaserowTableServiceAggregationSeries,
    LocalBaserowTableServiceAggregationSortBy,
)
from .registries import grouped_aggregation_registry

OTHER_VALUES = "OTHER_VALUES"
NO_GROUP_LABEL = "Result"

SortOn = LocalBaserowTableServiceAggregationSortBy.SortOn
GroupByMode = LocalBaserowTableServiceAggregationGroupBy.Mode

BUCKET_KEY = "bucket_key"
TOTAL_ALIAS = "agg_total"
FIELD_KEY_REGEX = re.compile(r"^field_(\d+)(.*)$")


def get_max_series() -> int:
    return settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_SERIES


def get_max_buckets() -> int:
    return settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS


def series_reference(field_id: int, aggregation_type: str) -> str:
    """The key of a series in the buckets, and the reference of a sort on it."""

    return f"field_{field_id}_{aggregation_type}"


def get_table_primary_field(table_id: int) -> Optional[Field]:
    return Field.objects.filter(table_id=table_id, primary=True).first()


def _display_label(display: Any) -> str:
    """The text of a display value of `get_group_by_display_values`."""

    if display is None:
        return ""
    if isinstance(display, (list, tuple)):
        return ", ".join(
            label for label in (_display_label(item) for item in display) if label
        )
    if isinstance(display, dict):
        value = display.get("value")
        if value is None:
            value = display.get("name")
        return "" if value is None else str(value)
    return str(display)


class LocalBaserowGroupedAggregateRowsUserServiceType(
    LocalBaserowSubjectReadableTablesMixin,
    ListServiceTypeMixin,
    LocalBaserowTableServiceFilterableMixin,
    LocalBaserowViewServiceType,
):
    """
    Groups the rows of a table, or of a view, in buckets and computes the
    aggregations of its series for each of them. It's what the chart widgets of a
    dashboard draw.
    """

    type = "local_baserow_grouped_aggregate_rows"
    form_choices_with_views = True
    model_class = LocalBaserowGroupedAggregateRows
    # The aggregations the series can compute.
    aggregation_registry = grouped_aggregation_registry
    dispatch_types = [DispatchTypes.DATA]
    serializer_mixins = [
        *LocalBaserowTableServiceFilterableMixin.mixin_serializer_mixins,
        GroupedAggregateSerializerMixin,
    ]
    public_serializer_mixins = [PublicGroupedAggregateSerializerMixin]

    @property
    def allowed_fields(self):
        return (
            super().allowed_fields
            + LocalBaserowTableServiceFilterableMixin.mixin_allowed_fields
            + ["bucket_limit"]
        )

    @property
    def serializer_field_names(self):
        return (
            super().serializer_field_names
            + LocalBaserowTableServiceFilterableMixin.mixin_serializer_field_names
            + ["bucket_limit"]
        )

    @property
    def serializer_field_overrides(self):
        return {
            **super().serializer_field_overrides,
            **LocalBaserowTableServiceFilterableMixin.mixin_serializer_field_overrides,
            "bucket_limit": BucketLimitField(),
        }

    @property
    def public_serializer_field_names(self):
        return super().public_serializer_field_names + ["bucket_limit"]

    @property
    def public_serializer_field_overrides(self):
        return {"bucket_limit": BucketLimitField()}

    class SerializedDict(
        LocalBaserowViewServiceType.SerializedDict,
        LocalBaserowTableServiceFilterableMixin.SerializedDict,
    ):
        service_aggregation_series: List[Dict]
        service_aggregation_group_bys: List[Dict]
        service_aggregation_sorts: List[Dict]
        bucket_limit: Optional[int]

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def get_configuration_errors(
        self, service: LocalBaserowGroupedAggregateRows
    ) -> dict[str, str]:
        if not any(
            s.field_id and s.aggregation_type
            for s in service.service_aggregation_series.all()
        ):
            return {"aggregation_series": "required"}
        return {}

    def get_max_result_limit(self, service) -> int:
        return get_max_buckets()

    def get_default_result_limit(self, service) -> int:
        return get_max_buckets()

    def prepare_record_ids(self, record_ids):
        # The buckets are identified by their label.
        return [str(record_id) for record_id in record_ids]

    def get_record_names(self, service, record_ids, dispatch_context):
        return {record_id: str(record_id) for record_id in record_ids}

    def enhance_queryset(self, queryset):
        return (
            super()
            .enhance_queryset(queryset)
            .prefetch_related(
                Prefetch(
                    "service_aggregation_series",
                    queryset=LocalBaserowTableServiceAggregationSeries.objects.select_related(
                        "field"
                    ),
                ),
                Prefetch(
                    "service_aggregation_group_bys",
                    queryset=LocalBaserowTableServiceAggregationGroupBy.objects.select_related(
                        "field"
                    ),
                ),
                "service_aggregation_sorts",
            )
        )

    def get_used_field_names(self, service, dispatch_context):
        # The buckets need the fields of the series and of the group by, whatever
        # a consumer of the result uses.
        return None

    def _invalidate_prefetch_cache(self, service):
        cache = getattr(service, "_prefetched_objects_cache", None)
        if cache:
            for name in (
                "service_aggregation_series",
                "service_aggregation_group_bys",
                "service_aggregation_sorts",
            ):
                cache.pop(name, None)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[ServiceSubClass] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        if "bucket_limit" in values and values["bucket_limit"] is not None:
            if values["bucket_limit"] > get_max_buckets():
                raise DRFValidationError(
                    f"The maximum number of buckets is {get_max_buckets()}.",
                    code="max_value",
                )

        has_relations = any(
            key in values
            for key in (
                "service_aggregation_series",
                "service_aggregation_group_bys",
                "service_aggregation_sorts",
            )
        )
        if not has_relations:
            return values

        table = (
            values["table"] if "table" in values else getattr(instance, "table", None)
        )
        table_changed = "table" in values and (
            instance is None or values["table"] != instance.table
        )

        series = values.get("service_aggregation_series")
        if series is not None:
            self._validate_series(series, table, instance, table_changed)
        group_bys = values.get("service_aggregation_group_bys")
        if group_bys is not None:
            self._validate_group_bys(group_bys, table)
        sorts = values.get("service_aggregation_sorts")
        if sorts is not None:
            self._validate_sorts(
                sorts, series, group_bys, table, instance, table_changed
            )
        return values

    def _get_table_fields(self, table, field_ids) -> Dict[int, Field]:
        if table is None or not field_ids:
            return {}
        return {
            field.id: field
            for field in Field.objects_and_trash.filter(
                table_id=table.id, id__in=field_ids
            ).select_related("content_type")
        }

    def _validate_series(self, series, table, instance, table_changed):
        if len(series) > get_max_series():
            raise DRFValidationError(
                f"A maximum of {get_max_series()} series can be defined.",
                code="max_length_exceeded",
            )

        existing_ids = (
            set()
            if instance is None or table_changed
            else {s.id for s in instance.service_aggregation_series.all()}
        )
        # A table that is replaced takes its series with it, the editor sends the
        # ones it had before again.
        field_ids = {s["field_id"] for s in series if s.get("field_id") is not None}
        fields = self._get_table_fields(table, field_ids)
        seen = set()
        for item in series:
            series_id = item.get("id")
            if series_id is not None and series_id not in existing_ids:
                if not table_changed:
                    raise DRFValidationError(
                        f"The series with id {series_id} doesn't exist.",
                        code="invalid_series",
                    )
            aggregation_type = item.get("aggregation_type") or ""
            if aggregation_type:
                try:
                    grouped_aggregation_registry.get(aggregation_type)
                except AggregationTypeDoesNotExist:
                    raise DRFValidationError(
                        f"The aggregation type {aggregation_type} doesn't exist.",
                        code="invalid_aggregation_raw_type",
                    )
            field_id = item.get("field_id")
            if field_id is None:
                continue
            field = fields.get(field_id)
            if field is None:
                raise DRFValidationError(
                    f"The field with ID {field_id} is not related to the given table.",
                    code="invalid_field",
                )
            if not aggregation_type:
                continue
            aggregation = grouped_aggregation_registry.get(aggregation_type)
            if not aggregation.field_is_compatible(field.specific):
                raise DRFValidationError(
                    f"The field with ID {field_id} is not compatible with "
                    f"aggregation type {aggregation_type}.",
                    code="invalid_aggregation_raw_type",
                )
            pair = (field_id, aggregation_type)
            if pair in seen:
                raise DRFValidationError(
                    f"The aggregation type {aggregation_type} is used twice on the "
                    f"field with ID {field_id}.",
                    code="invalid_aggregation_raw_type",
                )
            seen.add(pair)

    def _validate_group_bys(self, group_bys, table):
        if len(group_bys) > 1:
            raise DRFValidationError(
                "A maximum of 1 group by can be defined.",
                code="max_length_exceeded",
            )
        for group_by in group_bys:
            field_id = group_by.get("field_id")
            if field_id is None:
                continue
            field = self._get_table_fields(table, {field_id}).get(field_id)
            if field is None:
                raise DRFValidationError(
                    f"The field with ID {field_id} is not related to the given table.",
                    code="invalid_field",
                )
            field = field.specific
            field_type = field_type_registry.get_by_model(field)
            if not field_type.check_can_group_by(field, DEFAULT_SORT_TYPE_KEY):
                raise DRFValidationError(
                    f"The field with ID {field_id} can't be grouped by.",
                    code="invalid_field",
                )

    def get_allowed_sort_references(
        self,
        series: List[Tuple[int, str]],
        group_by: Optional[Tuple[Optional[int]]],
        table,
    ) -> set:
        """
        :param series: The (field id, aggregation) pairs of the complete series.
        :param group_by: A tuple with the field id of the group by, None for the
            id of the rows, or None for no group by at all.
        :param table: The table of the service.
        :return: The references a sort can use.
        """

        references = {series_reference(field_id, agg) for field_id, agg in series}
        if group_by is not None:
            field_id = group_by[0]
            if field_id is None and table is not None:
                primary = get_table_primary_field(table.id)
                field_id = primary.id if primary else None
            if field_id is not None:
                references.add(f"field_{field_id}")
        return references

    def _validate_sorts(self, sorts, series, group_bys, table, instance, table_changed):
        keep_existing = instance is not None and not table_changed
        if series is None:
            series_pairs = (
                [
                    (s.field_id, s.aggregation_type)
                    for s in instance.service_aggregation_series.all()
                    if s.field_id and s.aggregation_type
                ]
                if keep_existing
                else []
            )
        else:
            series_pairs = [
                (s["field_id"], s["aggregation_type"])
                for s in series
                if s.get("field_id") and s.get("aggregation_type")
            ]
        if group_bys is None:
            existing = (
                list(instance.service_aggregation_group_bys.all())
                if keep_existing
                else []
            )
            group_by = (existing[0].field_id,) if existing else None
        else:
            group_by = (group_bys[0].get("field_id"),) if group_bys else None
        allowed = self.get_allowed_sort_references(series_pairs, group_by, table)
        for sort in sorts:
            if sort["reference"] not in allowed:
                raise DRFValidationError(
                    f"The reference {sort['reference']} can't be sorted on.",
                    code="invalid",
                )

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _replace_series(self, service, series):
        existing = {s.id: s for s in service.service_aggregation_series.all()}
        kept = set()
        for index, item in enumerate(series):
            values = {
                "field_id": item.get("field_id"),
                "aggregation_type": item.get("aggregation_type") or "",
                "order": index + 1,
            }
            series_id = item.get("id")
            if series_id in existing:
                row = existing[series_id]
                for key, value in values.items():
                    setattr(row, key, value)
                row.save()
                kept.add(series_id)
            else:
                row = LocalBaserowTableServiceAggregationSeries.objects.create(
                    service=service, **values
                )
                kept.add(row.id)
        service.service_aggregation_series.exclude(id__in=kept).delete()

    def _replace_group_bys(self, service, group_bys):
        service.service_aggregation_group_bys.all().delete()
        LocalBaserowTableServiceAggregationGroupBy.objects.bulk_create(
            [
                LocalBaserowTableServiceAggregationGroupBy(
                    service=service,
                    field_id=item.get("field_id"),
                    mode=item.get("mode") or GroupByMode.COMPLETE,
                    order=index + 1,
                )
                for index, item in enumerate(group_bys)
            ]
        )

    def _replace_sorts(self, service, sorts):
        service.service_aggregation_sorts.all().delete()
        LocalBaserowTableServiceAggregationSortBy.objects.bulk_create(
            [
                LocalBaserowTableServiceAggregationSortBy(
                    service=service,
                    sort_on=item["sort_on"],
                    reference=item["reference"],
                    direction=item.get("direction") or "ASC",
                    order=index + 1,
                )
                for index, item in enumerate(sorts)
            ]
        )

    def _prune_sorts(self, service):
        # Query afresh, the relations of the instance may be prefetched.
        series = [
            (s.field_id, s.aggregation_type)
            for s in LocalBaserowTableServiceAggregationSeries.objects.filter(
                service=service
            )
            if s.field_id and s.aggregation_type
        ]
        group_bys = list(
            LocalBaserowTableServiceAggregationGroupBy.objects.filter(
                service=service
            ).order_by("order")
        )
        allowed = self.get_allowed_sort_references(
            series,
            (group_bys[0].field_id,) if group_bys else None,
            service.table if service.table_id else None,
        )
        for sort in list(
            LocalBaserowTableServiceAggregationSortBy.objects.filter(service=service)
        ):
            if sort.reference not in allowed:
                sort.delete()

    def _save_relations(self, instance, values, table_changed=False):
        with atomic_if_not_already():
            if table_changed:
                instance.service_aggregation_series.all().delete()
                instance.service_aggregation_group_bys.all().delete()
                instance.service_aggregation_sorts.all().delete()
            if "service_aggregation_series" in values:
                self._replace_series(instance, values["service_aggregation_series"])
            if "service_aggregation_group_bys" in values:
                self._replace_group_bys(
                    instance, values["service_aggregation_group_bys"]
                )
            if "service_aggregation_sorts" in values:
                self._replace_sorts(instance, values["service_aggregation_sorts"])
            if (
                "service_aggregation_series" in values
                or "service_aggregation_group_bys" in values
                or table_changed
            ):
                self._prune_sorts(instance)
        self._invalidate_prefetch_cache(instance)

    def after_create(self, instance, values):
        super().after_create(instance, values)
        self._save_relations(instance, values)

    def after_update(self, instance, values, changes):
        super().after_update(instance, values, changes)
        self._save_relations(instance, values, table_changed="table" in changes)

    def export_prepared_values(self, instance: Service) -> dict[str, Any]:
        values = super().export_prepared_values(instance)
        # Without the ids of the rows, so that a restore creates them again.
        values["service_aggregation_series"] = [
            {"field_id": s.field_id, "aggregation_type": s.aggregation_type}
            for s in instance.service_aggregation_series.all()
        ]
        values["service_aggregation_group_bys"] = [
            {"field_id": g.field_id, "mode": g.mode}
            for g in instance.service_aggregation_group_bys.all()
        ]
        values["service_aggregation_sorts"] = [
            {
                "sort_on": s.sort_on,
                "reference": s.reference,
                "direction": s.direction,
            }
            for s in instance.service_aggregation_sorts.all()
        ]
        return values

    # ------------------------------------------------------------------
    # Import and export
    # ------------------------------------------------------------------

    def serialize_property(
        self,
        service,
        prop_name,
        import_export_config=None,
        files_zip=None,
        storage=None,
        cache=None,
    ):
        if prop_name == "service_aggregation_series":
            return [
                {
                    "id": s.id,
                    "field_id": s.field_id,
                    "aggregation_type": s.aggregation_type,
                }
                for s in service.service_aggregation_series.all()
            ]
        if prop_name == "service_aggregation_group_bys":
            return [
                {"field_id": g.field_id, "mode": g.mode}
                for g in service.service_aggregation_group_bys.all()
            ]
        if prop_name == "service_aggregation_sorts":
            return [
                {
                    "sort_on": s.sort_on,
                    "reference": s.reference,
                    "direction": s.direction,
                }
                for s in service.service_aggregation_sorts.all()
            ]
        return super().serialize_property(
            service,
            prop_name,
            import_export_config=import_export_config,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
        )

    def _import_sort_reference(self, reference, id_mapping, import_export_config):
        match = FIELD_KEY_REGEX.match(reference)
        if not match:
            return None
        field_id = import_refinement_field_id(
            int(match.group(1)), id_mapping, import_export_config
        )
        if field_id is None:
            return None
        return f"field_{field_id}{match.group(2)}"

    def create_instance_from_serialized(
        self,
        serialized_values,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        series = serialized_values.pop("service_aggregation_series", [])
        group_bys = serialized_values.pop("service_aggregation_group_bys", [])
        sorts = serialized_values.pop("service_aggregation_sorts", [])
        import_export_config = kwargs.get("import_export_config")

        service = super().create_instance_from_serialized(
            serialized_values,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )
        if not service.table_id:
            return service

        series_mapping = id_mapping.setdefault("service_aggregation_series", {})
        for index, item in enumerate(series):
            field_id = (
                import_refinement_field_id(
                    item["field_id"], id_mapping, import_export_config
                )
                if item.get("field_id") is not None
                else None
            )
            created = LocalBaserowTableServiceAggregationSeries.objects.create(
                service=service,
                field_id=field_id,
                aggregation_type=item.get("aggregation_type") or "",
                order=index + 1,
            )
            if item.get("id") is not None:
                series_mapping[item["id"]] = created.id

        for index, item in enumerate(group_bys):
            field_id = (
                import_refinement_field_id(
                    item["field_id"], id_mapping, import_export_config
                )
                if item.get("field_id") is not None
                else None
            )
            LocalBaserowTableServiceAggregationGroupBy.objects.create(
                service=service,
                field_id=field_id,
                mode=item.get("mode") or GroupByMode.COMPLETE,
                order=index + 1,
            )

        order = 0
        for item in sorts:
            reference = self._import_sort_reference(
                item["reference"], id_mapping, import_export_config
            )
            if reference is None:
                continue
            order += 1
            LocalBaserowTableServiceAggregationSortBy.objects.create(
                service=service,
                sort_on=item["sort_on"],
                reference=reference,
                direction=item.get("direction") or "ASC",
                order=order,
            )
        return service

    def import_property_name(self, property_name, id_mapping):
        if (
            property_name
            and "database_fields" in id_mapping
            and (match := FIELD_KEY_REGEX.match(str(property_name)))
        ):
            new_id = id_mapping["database_fields"].get(int(match.group(1)))
            return f"field_{new_id}{match.group(2)}" if new_id else None
        return property_name

    # ------------------------------------------------------------------
    # Series, group by and result names
    # ------------------------------------------------------------------

    def _get_group_by(self, service):
        group_bys = list(service.service_aggregation_group_bys.all())
        return group_bys[0] if group_bys else None

    def _get_complete_series(self, service):
        return [
            s
            for s in service.service_aggregation_series.all()
            if s.field_id and s.aggregation_type
        ]

    def _get_group_by_field(self, service, group_by) -> Optional[Field]:
        """
        :return: The specific field the buckets are named after: the one that is
            grouped by, or the primary field when grouping by the id of the rows.
        """

        if group_by is None or not service.table_id:
            return None
        if group_by.field_id:
            return None if group_by.field.trashed else group_by.field.specific
        primary = get_table_primary_field(service.table_id)
        return primary.specific if primary else None

    def _get_result_names(self, service) -> Dict[str, str]:
        """
        :return: The name of every key of a bucket, by its key. The names are what
            the consumers of the result use, a field name can be used twice.
        """

        names = {"id": "id"}
        used = {"id"}

        def unique(name):
            candidate, n = name, 1
            while candidate in used:
                n += 1
                candidate = f"{name} ({n})"
            used.add(candidate)
            return candidate

        group_by = self._get_group_by(service)
        group_field = self._get_group_by_field(service, group_by)
        if group_field is not None:
            names[group_field.db_column] = unique(group_field.name)
        for series in self._get_complete_series(service):
            if series.field.trashed:
                continue
            names[series_reference(series.field_id, series.aggregation_type)] = unique(
                f"{series.field.name} {series.aggregation_type}"
            )
        return names

    # ------------------------------------------------------------------
    # Schema and context
    # ------------------------------------------------------------------

    def get_schema_name(self, service) -> str:
        return f"GroupedAggregation{service.id}Schema"

    def _generate_schema(self, service, allowed_fields, public):
        if not service.table_id:
            return None

        names = self._get_result_names(service)
        properties = {
            "id": {
                "type": "string",
                "title": "Id",
                "metadata": {"result_name": names["id"]},
            }
        }
        group_by = self._get_group_by(service)
        group_field = self._get_group_by_field(service, group_by)
        if group_field is not None:
            field_type = field_type_registry.get_by_model(group_field)
            if public:
                metadata = serialize_public_field(group_field)
            else:
                metadata = field_type.get_serializer(
                    group_field, FieldSerializer, extra_params={"data_schema": True}
                ).data
            properties[group_field.db_column] = {
                "title": group_field.name,
                **guess_json_type_from_response_serializer_field(
                    field_type.get_response_serializer_field(group_field)
                ),
                "metadata": {**metadata, "result_name": names[group_field.db_column]},
            }
        for series in self._get_complete_series(service):
            if series.field.trashed:
                continue
            try:
                aggregation = grouped_aggregation_registry.get(series.aggregation_type)
            except AggregationTypeDoesNotExist:
                continue
            key = series_reference(series.field_id, series.aggregation_type)
            field = series.field.specific
            properties[key] = {
                "title": f"{field.name} {series.aggregation_type}",
                **aggregation.get_result_schema(field),
                "metadata": {
                    "result_name": names[key],
                    "field_id": series.field_id,
                    "aggregation_type": series.aggregation_type,
                },
            }

        if allowed_fields is not None:
            properties = {
                key: value
                for key, value in properties.items()
                if key in allowed_fields or names.get(key) in allowed_fields
            }
        return self.get_schema_for_return_type(service, properties)

    def generate_schema(self, service, allowed_fields=None):
        return self._generate_schema(service, allowed_fields, public=False)

    def generate_public_schema(self, service, allowed_fields=None):
        return self._generate_schema(service, allowed_fields, public=True)

    def _get_group_context(self, service, public) -> Dict[str, Any]:
        group_field = self._get_group_by_field(service, self._get_group_by(service))
        if group_field is None:
            return {}
        if public:
            serialized = serialize_public_field(group_field)
        else:
            serialized = field_type_registry.get_serializer(
                group_field, FieldSerializer, extra_params={"data_schema": True}
            ).data
        return {"fields": {group_field.db_column: serialized}}

    def get_context_data(self, service, allowed_fields=None):
        return {
            **(super().get_context_data(service, allowed_fields) or {}),
            **self._get_group_context(service, public=False),
        }

    def get_public_context_data(self, service, allowed_fields=None):
        return {
            **(super().get_public_context_data(service, allowed_fields) or {}),
            **self._get_group_context(service, public=True),
        }

    # ------------------------------------------------------------------
    # Paths and results used by the builder formulas
    # ------------------------------------------------------------------

    def extract_properties(self, service, path, **kwargs):
        if not path:
            return ["id", *self._get_result_names(service)]
        return [path[0]]

    def prepare_value_path(self, service, path):
        if len(path) < 1:
            return path
        key, *rest = path
        return [self._get_result_names(service).get(key, key), *rest]

    def sanitize_result(self, service, result, allowed_field_names):
        names = self._get_result_names(service)
        allowed = [names.get(name, name) for name in allowed_field_names]
        return super().sanitize_result(service, result, allowed)

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------

    def resolve_service_formulas(self, service, dispatch_context):
        series = list(service.service_aggregation_series.all())
        if not series:
            raise ServiceImproperlyConfiguredDispatchException(
                "No aggregation series is defined."
            )
        seen = set()
        for item in series:
            if not item.field_id:
                raise ServiceImproperlyConfiguredDispatchException(
                    "The field of a series is not set."
                )
            if not item.aggregation_type:
                raise ServiceImproperlyConfiguredDispatchException(
                    "The aggregation type of a series is not set."
                )
            if item.field.trashed:
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The field with ID {item.field_id} is trashed."
                )
            try:
                aggregation = grouped_aggregation_registry.get(item.aggregation_type)
            except AggregationTypeDoesNotExist as exc:
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The aggregation type {item.aggregation_type} doesn't exist."
                ) from exc
            if not aggregation.field_is_compatible(item.field.specific):
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The field with ID {item.field_id} is not compatible with the "
                    f"aggregation type {item.aggregation_type}."
                )
            pair = (item.field_id, item.aggregation_type)
            if pair in seen:
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The aggregation {item.aggregation_type} of the field with ID "
                    f"{item.field_id} is defined twice."
                )
            seen.add(pair)

        group_by = self._get_group_by(service)
        if group_by is not None and group_by.field_id:
            if group_by.field.trashed:
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The field with ID {group_by.field_id} is trashed."
                )
            field = group_by.field.specific
            field_type = field_type_registry.get_by_model(field)
            if not field_type.check_can_group_by(field, DEFAULT_SORT_TYPE_KEY):
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The field with ID {group_by.field_id} can't be grouped by."
                )

        allowed = self.get_allowed_sort_references(
            [(s.field_id, s.aggregation_type) for s in series],
            (group_by.field_id,) if group_by is not None else None,
            service.table if service.table_id else None,
        )
        for sort in service.service_aggregation_sorts.all():
            if sort.reference not in allowed:
                raise ServiceImproperlyConfiguredDispatchException(
                    f"The reference {sort.reference} can't be sorted on."
                )
        return super().resolve_service_formulas(service, dispatch_context)

    def _get_bucket_limit(self, service) -> int:
        limit = get_max_buckets()
        if service.bucket_limit:
            limit = min(limit, service.bucket_limit)
        return limit

    def dispatch_data(
        self,
        service: LocalBaserowGroupedAggregateRows,
        resolved_values: Dict[str, Any],
        dispatch_context: DispatchContext,
    ) -> Dict[str, Any]:
        table = service.table
        model = self.get_table_model(service)
        queryset = self.build_queryset(service, table, dispatch_context, model=model)
        # Wrapped to not conflict with the joins and annotations of the filters.
        base = model.objects.filter(
            id__in=queryset.order_by().clear_multi_field_prefetch().values("id")
        )

        series = self._get_complete_series(service)
        group_by = self._get_group_by(service)
        names = self._get_result_names(service)

        aggregations = []
        pre_annotations = {}
        annotations = {}
        needs_total = False
        for index, item in enumerate(series):
            field = item.field.specific
            aggregation = grouped_aggregation_registry.get(item.aggregation_type)
            model_field = model._meta.get_field(field.db_column)
            agg_dict = aggregation._get_aggregation_dict(
                base, model_field, field, include_agg_type=True
            )
            raw = agg_dict[f"{field.db_column}_{aggregation.type}_raw"]
            if isinstance(raw, AnnotatedAggregation):
                pre_annotations.update(raw.annotations)
                raw = raw.aggregation
            alias = f"agg_{index}"
            annotations[alias] = raw
            needs_total = needs_total or aggregation.with_total
            aggregations.append((item, field, aggregation, alias))
        if needs_total:
            annotations[TOTAL_ALIAS] = next(
                agg._get_aggregation_dict(
                    base, model._meta.get_field(f.db_column), f, include_agg_type=True
                )["total"]
                for _, f, agg, _ in aggregations
                if agg.with_total
            )
        if pre_annotations:
            base = base.annotate(**pre_annotations)

        try:
            if group_by is None:
                rows = [self._aggregate_all(base, annotations)]
                result_rows = self._build_rows(
                    service,
                    model,
                    None,
                    [(None, rows[0])],
                    aggregations,
                    names,
                    group_field=None,
                    mode=GroupByMode.COMPLETE,
                )
            else:
                result_rows = self._dispatch_grouped(
                    service,
                    model,
                    base,
                    group_by,
                    aggregations,
                    annotations,
                    names,
                    pre_annotations,
                )
        except IncompatibleField as exc:
            raise ServiceImproperlyConfiguredDispatchException(str(exc)) from exc

        if (
            dispatch_context.only_record_id is not None
            and dispatch_context.is_adhoc_refinable(service)
        ):
            wanted = str(dispatch_context.only_record_id)
            result_rows = [row for row in result_rows if str(row["id"]) == wanted]

        return {"results": result_rows, "has_next_page": False}

    def dispatch_transform(self, dispatch_data: Dict[str, Any]) -> DispatchResult:
        return DispatchResult(data=dispatch_data)

    def _aggregate_all(self, base, annotations) -> Dict[str, Any]:
        return base.order_by().aggregate(**annotations)

    def _apply_order(self, queryset, expression, direction, key):
        """Projects an expression in the grouped query to sort on it."""

        queryset = queryset.annotate(**{key: expression})
        if direction == "DESC":
            return queryset, F(key).desc(nulls_last=True)
        return queryset, F(key).asc(nulls_first=True)

    def _dispatch_grouped(
        self,
        service,
        model,
        base,
        group_by,
        aggregations,
        annotations,
        names,
        pre_annotations,
    ):
        field = None
        field_type = None
        mode = group_by.mode
        if group_by.field_id:
            field = group_by.field.specific
            field_type = field_type_registry.get_by_model(field)
            multi_valued = isinstance(field_type, ManyToManyGroupByMixin)
            if multi_valued and mode == GroupByMode.INDIVIDUAL:
                expression = F(field.db_column)
            else:
                expression = field_type.get_group_by_expression(
                    field, field.db_column, base
                )
        else:
            multi_valued = False
            expression = F("id")

        annotated = base.annotate(**{BUCKET_KEY: expression})

        # The orderings of the buckets.
        order_bys = []
        order_keys = []
        sorts = list(service.service_aggregation_sorts.all())
        agg_by_reference = {
            series_reference(item.field_id, item.aggregation_type): alias
            for item, _, _, alias in aggregations
        }

        def group_order(direction, index):
            nonlocal annotated
            if field is None:
                primary = get_table_primary_field(service.table_id)
                if primary is None:
                    return F("id").asc() if direction != "DESC" else F("id").desc()
                primary = primary.specific
                ordering = field_type_registry.get_by_model(primary).get_order(
                    primary,
                    primary.db_column,
                    direction,
                    DEFAULT_SORT_TYPE_KEY,
                    table_model=model,
                )
            elif multi_valued and mode == GroupByMode.INDIVIDUAL:
                expression = field_type.get_individual_group_by_sort_expression(
                    field, field.db_column, DEFAULT_SORT_TYPE_KEY, table_model=model
                )
                return self._project_order(expression, direction, f"ok_{index}")
            else:
                ordering = field_type.get_group_by_order(
                    field,
                    field.db_column,
                    direction,
                    DEFAULT_SORT_TYPE_KEY,
                    table_model=model,
                    group_by_expression=F(BUCKET_KEY),
                )
            if ordering.annotation:
                annotated = annotated.annotate(**ordering.annotation)
            results = []
            for sub, order_by in enumerate(ordering.order_bys):
                key = f"ok_{index}_{sub}"
                annotated = annotated.annotate(**{key: order_by.expression})
                order_keys.append(key)
                results.append(
                    F(key).desc(nulls_last=True)
                    if order_by.descending
                    else F(key).asc(nulls_first=True)
                )
            return results

        for index, sort in enumerate(sorts):
            if sort.sort_on == SortOn.SERIES:
                alias = agg_by_reference[sort.reference]
                order_bys.append(
                    F(alias).desc(nulls_last=True)
                    if sort.direction == "DESC"
                    else F(alias).asc(nulls_first=True)
                )
            else:
                produced = group_order(sort.direction, index)
                order_bys.extend(produced if isinstance(produced, list) else [produced])
        if not sorts:
            produced = group_order("ASC", 0)
            order_bys.extend(produced if isinstance(produced, list) else [produced])
        order_bys.append(F(BUCKET_KEY).asc(nulls_first=True))

        limit = self._get_bucket_limit(service)
        grouped = (
            annotated.values(BUCKET_KEY, *order_keys)
            .annotate(**annotations)
            .order_by(*order_bys)
        )
        fetched = list(grouped[: limit + 1])
        has_overflow = len(fetched) > limit
        kept = fetched[: limit - 1] if has_overflow else fetched

        buckets = [(row[BUCKET_KEY], row) for row in kept]
        overflow_row = None
        if has_overflow:
            kept_q = Q()
            has_null = False
            for key, _ in buckets:
                if key is None:
                    has_null = True
                    kept_q |= Q(**{f"{BUCKET_KEY}__isnull": True})
                else:
                    kept_q |= Q(**{BUCKET_KEY: key})
            remaining = annotated
            if buckets:
                if has_null:
                    remaining = remaining.exclude(kept_q)
                else:
                    remaining = remaining.filter(
                        Q(**{f"{BUCKET_KEY}__isnull": True}) | ~kept_q
                    )
            overflow_row = self._aggregate_all(remaining, annotations)

        result_rows = self._build_rows(
            service,
            model,
            field,
            buckets,
            aggregations,
            names,
            group_field=field,
            mode=mode,
            overflow_row=overflow_row,
            group_by=group_by,
        )

        return result_rows

    def _project_order(self, expression, direction, key):
        if direction == "DESC":
            return expression.desc(nulls_last=True)
        return expression.asc(nulls_first=True)

    def _series_key(self, aggregation, names) -> str:
        item = aggregation[0]
        return names[series_reference(item.field_id, item.aggregation_type)]

    def _aggregation_value(self, aggregation, row):
        item, field, agg, alias = aggregation
        raw = row.get(alias)
        if raw is None:
            return None
        value = agg._compute_final_aggregation(raw, row.get(TOTAL_ALIAS))
        if value is None:
            return None
        return agg.get_result_serializer_field(field).to_representation(value)

    def _build_rows(
        self,
        service,
        model,
        field,
        buckets,
        aggregations,
        names,
        group_field,
        mode,
        overflow_row=None,
        group_by=None,
    ) -> List[Dict[str, Any]]:
        """
        Turns the aggregated buckets in the rows of the result, with the name of
        every bucket and the value of the group by.
        """

        if group_by is None:
            # Not grouped at all: one row with the aggregated values.
            row = buckets[0][1]
            result = {names["id"]: NO_GROUP_LABEL}
            for aggregation in aggregations:
                result[self._series_key(aggregation, names)] = self._aggregation_value(
                    aggregation, row
                )
            return [result]

        keys = [key for key, _ in buckets]
        group_name, labels, values = self._describe_buckets(
            service, model, field, keys, mode, names
        )

        rows = []
        used_labels = set()

        def unique(label):
            label = label or "-"
            candidate, n = label, 1
            while candidate in used_labels:
                n += 1
                candidate = f"{label} ({n})"
            used_labels.add(candidate)
            return candidate

        for index, (_, row) in enumerate(buckets):
            result = {names["id"]: unique(labels[index])}
            if group_name is not None:
                result[group_name] = values[index]
            for aggregation in aggregations:
                result[self._series_key(aggregation, names)] = self._aggregation_value(
                    aggregation, row
                )
            rows.append(result)

        if overflow_row is not None:
            result = {names["id"]: unique(OTHER_VALUES)}
            if group_name is not None:
                result[group_name] = OTHER_VALUES
            for aggregation in aggregations:
                result[self._series_key(aggregation, names)] = self._aggregation_value(
                    aggregation, overflow_row
                )
            rows.append(result)
        return rows

    def _describe_buckets(self, service, model, field, keys, mode, names):
        """
        :return: The name of the key that holds the value of the group by, and the
            labels and values of the buckets.
        """

        if field is None:
            # Grouped by the id of the rows, named after the primary field.
            primary = get_table_primary_field(service.table_id)
            if primary is None:
                return None, [str(key) for key in keys], [None] * len(keys)
            primary = primary.specific
            field_object = model._field_objects[primary.id]
            rows = {row.id: row for row in model.objects.filter(id__in=keys)}
            serializer = get_row_serializer_class(
                model, RowSerializer, is_response=True, field_ids=[primary.id]
            )
            labels, values = [], []
            for key in keys:
                row = rows.get(key)
                if row is None:
                    labels.append("")
                    values.append(None)
                    continue
                labels.append(
                    self._safe_label(
                        field_object["type"],
                        getattr(row, field_object["name"]),
                        field_object,
                        primary,
                    )
                )
                values.append(serializer(row).data.get(primary.db_column))
            return names[primary.db_column], labels, values

        field_type = field_type_registry.get_by_model(field)
        field_object = model._field_objects[field.id]
        raw_values = list(keys)
        if isinstance(field_type, ManyToManyGroupByMixin) and (
            mode == GroupByMode.INDIVIDUAL
        ):
            raw_values = [None if key is None else [key] for key in keys]
        display = field_type.get_group_by_display_values(
            field, field.db_column, raw_values
        )
        serialize = field_type.get_query_value_serializer(field)
        labels, values = [], []
        for index, raw in enumerate(raw_values):
            if display is not None:
                labels.append(_display_label(display[index]))
            elif raw is None:
                labels.append("")
            else:
                labels.append(self._safe_label(field_type, raw, field_object, field))
            values.append(serialize(raw))
        return names[field.db_column], labels, values

    def _safe_label(self, field_type, value, field_object, field) -> str:
        if value is None:
            return ""
        try:
            return str(field_type.get_group_by_label(value, field_object))
        except Exception:  # noqa: BLE001
            return str(value)
