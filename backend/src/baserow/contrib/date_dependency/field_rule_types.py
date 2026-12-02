from datetime import timedelta

from django.db import transaction
from django.db.models import BooleanField, Case, F, Q, QuerySet, Value, When
from django.db.models import DurationField as DurationModelField
from django.db.models.expressions import ExpressionWrapper

from loguru import logger
from rest_framework import serializers

from baserow.contrib.database.field_rules.collector import FieldRuleCollector
from baserow.contrib.database.field_rules.exceptions import FieldRuleAlreadyExistsError
from baserow.contrib.database.field_rules.handlers import FieldRuleHandler
from baserow.contrib.database.field_rules.registries import (
    FieldRuleType,
    FieldRuleValidity,
    RowRuleChanges,
    RowRuleValidity,
)
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.table.models import GeneratedTableModel, Table
from baserow.core.db import specific_iterator

from .calculators import (
    DateDependencyCalculator,
    DateValues,
    DependencyGraph,
    calculate_row_values,
    fetch_dependency_edges,
)
from .constants import (
    BUFFER_TYPE_FIXED,
    DATE_DEPENDENCY_RULE_TYPE,
    DURATION_FORMAT,
)
from .models import DateDependency

START_FIELD = "start_date_field_id"
END_FIELD = "end_date_field_id"
DURATION_FIELD = "duration_field_id"
LINKROW_FIELD = "dependency_linkrow_field_id"
FIELD_ID_KEYS = (START_FIELD, END_FIELD, DURATION_FIELD, LINKROW_FIELD)
FIELD_LABELS = {
    START_FIELD: "Start date",
    END_FIELD: "End date",
    DURATION_FIELD: "Duration",
    LINKROW_FIELD: "Predecessors",
}
# Settings that are not exposed via the API, they are only used when a rule is
# imported. Without a value the defaults of `prepare_values_for_create` apply.
ADVANCED_KEYS = (
    "dependency_linkrow_role",
    "dependency_connection_type",
    "dependency_buffer_type",
    "dependency_buffer",
    "include_weekends",
)


def validate_rule_fields(
    table: Table, field_ids: dict[str, int | None], required: bool
) -> dict[str, str]:
    """
    Checks the fields referenced by a rule.

    :param table: the table of the rule.
    :param field_ids: the field ids by key.
    :param required: whether the start, end and duration fields must be provided.
    :return: an error message per key that is invalid.
    """

    errors: dict[str, str] = {}
    ids = {v for v in field_ids.values() if v is not None}
    fields = {
        f.id: f
        for f in specific_iterator(Field.objects.filter(id__in=ids, trashed=False))
    }

    for key in FIELD_ID_KEYS:
        field_id = field_ids.get(key)
        if field_id is None:
            if required and key != LINKROW_FIELD:
                errors[key] = "This field is required"
            continue

        field = fields.get(field_id)
        if field is None:
            errors[key] = "Field doesn't exist"
            continue
        if field.table_id != table.id:
            errors[key] = "Field belongs to another table"
            continue

        field_type = field.get_type().type
        expected_type = {
            START_FIELD: "date",
            END_FIELD: "date",
            DURATION_FIELD: "duration",
            LINKROW_FIELD: "link_row",
        }[key]
        if field_type != expected_type:
            errors[key] = "Invalid field type"
        elif field.get_type().read_only:
            errors[key] = "Field cannot be read-only"
        elif key in (START_FIELD, END_FIELD) and field.date_include_time:
            errors[key] = "Date field must not include time"
        elif key == DURATION_FIELD and field.duration_format != DURATION_FORMAT:
            errors[key] = "Duration format must be 'd h'"
        elif key == LINKROW_FIELD and field.link_row_table_id != table.id:
            errors[key] = "Link row field should be self referencing"

    start_id, end_id = field_ids.get(START_FIELD), field_ids.get(END_FIELD)
    if start_id is not None and start_id == end_id and END_FIELD not in errors:
        errors[END_FIELD] = "Start and end date fields must be different"
    return errors


class DateDependencyValidationMixin:
    """
    Serializer mixin that validates the payload of a date dependency rule. If the
    rule is disabled all the other values are ignored.
    """

    # `validate` is overridden by the dynamically generated serializer class, so the
    # checks run on the validated result instead.
    def run_validation(self, data=serializers.empty):
        attrs = super().run_validation(data)
        if not attrs.get("is_active", True):
            return {"is_active": False}

        attrs["is_active"] = True
        table = self.context["table"]
        errors = validate_rule_fields(
            table, {key: attrs.get(key) for key in FIELD_ID_KEYS}, required=True
        )
        if errors:
            raise serializers.ValidationError(
                {key: [message] for key, message in errors.items()}
            )
        return attrs


class DateDependencyFieldRuleType(FieldRuleType):
    type = DATE_DEPENDENCY_RULE_TYPE
    model_class = DateDependency

    allowed_fields = ["is_active", "type", *FIELD_ID_KEYS]
    serializer_field_names = [
        "is_active",
        "error_text",
        "is_valid",
        "type",
        *FIELD_ID_KEYS,
    ]
    request_serializer_field_names = ["is_active", "type", *FIELD_ID_KEYS]
    serializer_field_overrides = {
        key: serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text=(
                f"The id of the {FIELD_LABELS[key].lower()} field. Required when "
                "`is_active` is true."
                if key != LINKROW_FIELD
                else "The id of an optional self referencing link row field that "
                "contains the predecessors of a row."
            ),
        )
        for key in FIELD_ID_KEYS
    }
    serializer_mixins = [DateDependencyValidationMixin]
    serializer_field_extra_kwargs = {
        "is_valid": {"read_only": True},
        "error_text": {"read_only": True},
        "is_active": {
            "help_text": "If set to false, all other values in the payload will be "
            "ignored."
        },
    }

    # ------------------------------------------------------------------ rule life cycle

    def before_rule_created(self, table: Table, in_data: dict):
        if DateDependency.objects.filter(table=table).exists():
            raise FieldRuleAlreadyExistsError()

    def prepare_values_for_create(self, table: Table, in_data: dict) -> dict:
        data = {key: in_data.get(key) for key in FIELD_ID_KEYS}
        data["is_active"] = in_data.get("is_active", True)
        # Rules created via the API always reschedule with a fixed gap.
        data["dependency_buffer_type"] = BUFFER_TYPE_FIXED
        for key in ADVANCED_KEYS:
            if key in in_data:
                data[key] = in_data[key]
        return data

    def prepare_values_for_update(self, rule: DateDependency, in_data: dict) -> dict:
        return {key: in_data.get(key) for key in FIELD_ID_KEYS}

    def after_rule_created(self, rule: DateDependency):
        self._schedule_recalculation(rule)

    def after_rule_updated(self, rule: DateDependency):
        self._schedule_recalculation(rule)

    def _schedule_recalculation(self, rule: DateDependency):
        # Tables of snapshots and trashed applications don't belong to a workspace.
        if not (
            rule.is_active
            and rule.is_valid
            and rule.start_date_field_id
            and rule.end_date_field_id
            and rule.duration_field_id
            and rule.table.database.workspace_id
        ):
            return

        from .tasks import date_dependency_recalculate_rows

        rule_id, table_id = rule.id, rule.table_id
        transaction.on_commit(
            lambda: date_dependency_recalculate_rows.delay(rule_id, table_id)
        )

    # --------------------------------------------------------------- import / export

    def prepare_values_for_export(self, rule_data: dict) -> dict:
        return rule_data

    def prepare_values_for_import(self, rule_data: dict, id_mapping: dict) -> dict:
        data = dict(rule_data)
        for key in FIELD_ID_KEYS:
            field_id = data.get(key)
            data[key] = None if field_id is None else id_mapping.get(field_id)

        buffer = data.get("dependency_buffer")
        # The buffer is exported as a number of seconds, the model needs a timedelta.
        if buffer is None:
            data.pop("dependency_buffer", None)
        elif not isinstance(buffer, timedelta):
            data["dependency_buffer"] = timedelta(seconds=float(buffer))
        return data

    # ------------------------------------------------------------------ validation

    def validate_rule(self, rule: DateDependency) -> FieldRuleValidity:
        field_ids = {key: getattr(rule, key) for key in FIELD_ID_KEYS}
        errors = validate_rule_fields(rule.table, field_ids, required=True)
        error_text = "; ".join(
            f"{FIELD_LABELS[key]}: {message}" for key, message in errors.items()
        )
        return FieldRuleValidity(
            table_id=rule.table_id,
            rule_id=rule.id,
            is_valid=not errors,
            error_text=error_text,
        )

    @staticmethod
    def _values_from_row(row: GeneratedTableModel, rule: DateDependency) -> DateValues:
        return DateValues(
            getattr(row, f"field_{rule.start_date_field_id}", None),
            getattr(row, f"field_{rule.end_date_field_id}", None),
            getattr(row, f"field_{rule.duration_field_id}", None),
        )

    def validate_row(
        self, row: GeneratedTableModel, rule: DateDependency
    ) -> RowRuleValidity:
        return RowRuleValidity(
            row_id=row.id,
            rule_id=rule.id,
            is_valid=self._values_from_row(row, rule).is_valid,
        )

    def validate_rows(
        self, table: Table, rule: DateDependency, queryset: QuerySet | None = None
    ):
        model = table.get_model()
        if queryset is None:
            queryset = model.objects.all()

        start = f"field_{rule.start_date_field_id}"
        end = f"field_{rule.end_date_field_id}"
        duration = f"field_{rule.duration_field_id}"
        expected = ExpressionWrapper(
            F(end) - F(start) + timedelta(days=1), output_field=DurationModelField()
        )
        is_valid = (
            Q(**{f"{start}__isnull": False, f"{end}__isnull": False})
            & Q(**{f"{duration}__isnull": False, f"{duration}__gte": timedelta(days=1)})
            & Q(**{duration: expected})
        )
        queryset.update(
            **{
                FieldRuleHandler.STATE_COLUMN_NAME: Case(
                    When(is_valid, then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField(),
                )
            }
        )

    # ------------------------------------------------------------------- row hooks

    def before_row_created(
        self,
        model: type[GeneratedTableModel],
        row_data: dict,
        rule: DateDependency,
        collector: FieldRuleCollector,
    ) -> list[RowRuleChanges] | None:
        keys = self._keys(rule)
        incoming = {
            name: row_data[column]
            for name, column in keys.items()
            if column in row_data
        }
        result = calculate_row_values(DateValues(), incoming)
        if result is None:
            return None
        return [self._change(None, result, rule)]

    def before_row_updated(
        self,
        row: GeneratedTableModel,
        rule: DateDependency,
        updated_values: dict,
        collector: FieldRuleCollector,
    ) -> list[RowRuleChanges] | None:
        keys = self._keys(rule)
        previous = self._values_from_row(row, rule)
        incoming = {
            name: updated_values[column]
            for name, column in keys.items()
            if column in updated_values
        }
        result = calculate_row_values(previous, incoming)
        link_column = (
            f"field_{rule.dependency_linkrow_field_id}"
            if rule.dependency_linkrow_field_id
            else None
        )
        links_changed = link_column is not None and link_column in updated_values
        if result is None and not links_changed:
            return None

        new_values = result if result is not None else previous
        changes = [self._change(row.id, new_values, rule)]
        if link_column is None or (new_values == previous and not links_changed):
            return changes

        try:
            changes.extend(
                self._reschedule_neighbours(
                    row, rule, new_values, updated_values, collector
                )
            )
        except Exception as exc:  # Never block a row write because of a neighbour.
            logger.error(f"Date dependency rescheduling failed: {exc}")
        return changes

    @staticmethod
    def _keys(rule: DateDependency) -> dict[str, str]:
        return {
            "start": f"field_{rule.start_date_field_id}",
            "end": f"field_{rule.end_date_field_id}",
            "duration": f"field_{rule.duration_field_id}",
        }

    def _change(
        self, row_id: int | None, values: DateValues, rule: DateDependency
    ) -> RowRuleChanges:
        keys = self._keys(rule)
        return RowRuleChanges(
            row_id=row_id,
            updated_values={
                keys[name]: value for name, value in values.as_dict().items()
            },
            updated_field_ids={
                rule.start_date_field_id,
                rule.end_date_field_id,
                rule.duration_field_id,
            },
        )

    def _reschedule_neighbours(
        self,
        row: GeneratedTableModel,
        rule: DateDependency,
        new_values: DateValues,
        updated_values: dict,
        collector: FieldRuleCollector,
    ) -> list[RowRuleChanges]:
        model = type(row)
        link_field = rule.dependency_linkrow_field
        link_column = f"field_{link_field.id}"

        new_parent_ids = None
        extra_seeds: list[int] = []
        if link_column in updated_values:
            new_parent_ids = [
                int(getattr(p, "id", p)) for p in (updated_values[link_column] or [])
            ]
            extra_seeds = new_parent_ids

        graph = DependencyGraph(
            fetch_dependency_edges(model, link_field, row.id, extra_seeds)
        )
        if new_parent_ids is not None:
            graph.remove_parents(row.id)
            for parent_id in new_parent_ids:
                graph.add_edge(row.id, parent_id)

        node_ids = graph.node_ids - {row.id}
        if not node_ids:
            return []

        keys = self._keys(rule)
        values = {
            r.id: DateValues(
                getattr(r, keys["start"]),
                getattr(r, keys["end"]),
                getattr(r, keys["duration"]),
            )
            for r in model.objects.filter(id__in=node_ids).only(*keys.values())
        }
        # Rows that have been changed by an earlier row of the same request.
        for change in [*collector.starting_rows_changed, *collector.processed_rows]:
            if change.row_id in values:
                values[change.row_id] = DateValues(
                    change.updated_values.get(keys["start"]),
                    change.updated_values.get(keys["end"]),
                    change.updated_values.get(keys["duration"]),
                )
        values[row.id] = new_values

        calculator = DateDependencyCalculator(
            graph,
            values,
            rule.dependency_buffer_type,
            rule.dependency_buffer,
            visited=collector.visited,
        )
        moved = calculator.reschedule(row.id)
        return [
            self._change(row_id, moved_values, rule)
            for row_id, moved_values in moved.items()
        ]
