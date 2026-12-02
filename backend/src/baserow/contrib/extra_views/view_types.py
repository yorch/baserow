from typing import Any, Dict, List, Optional, Set
from zipfile import ZipFile

from django.contrib.auth.models import AbstractUser
from django.core.files.storage import Storage
from django.db.models import Q
from django.urls import include, path

from rest_framework import serializers

from baserow.contrib.database.api.fields.errors import (
    ERROR_FIELD_NOT_IN_TABLE,
    ERROR_INCOMPATIBLE_FIELD,
)
from baserow.contrib.database.fields.exceptions import FieldNotInTable, IncompatibleField
from baserow.contrib.database.fields.models import (
    Field,
    FileField,
    SingleSelectField,
)
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.registries import ViewType
from baserow.core.registries import ImportExportConfig
from baserow.core.storage import ExportZipFile

from .api.errors import (
    ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE,
    ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS,
)
from .api.serializers import (
    CalendarViewFieldOptionsSerializer,
    KanbanViewFieldOptionsSerializer,
    TimelineViewFieldOptionsSerializer,
)
from .constants import TIMESCALE_CHOICES
from .exceptions import (
    KanbanViewFieldDoesNotBelongToSameTable,
    TimelineViewHasInvalidDateSettings,
)
from .models import (
    CalendarView,
    CalendarViewFieldOptions,
    KanbanView,
    KanbanViewFieldOptions,
    TimelineView,
    TimelineViewFieldOptions,
)
from .utils import date_fields_are_compatible


class _FieldOptionsViewTypeMixin:
    """
    Behaviour shared by the three views: they all have `hidden`/`order` field options
    that decide which fields are shown on the cards/bars/events and have a handful of
    "required" fields (e.g. the date field) which are always visible.
    """

    field_options_allowed_fields = ["hidden", "order"]
    can_decorate = True
    can_share = True
    has_public_info = True

    # The name of the field options set on the view model, e.g.
    # `kanbanviewfieldoptions_set`.
    field_options_related_name: str = ""
    # The number of fields that are made visible when a view is created.
    initially_visible_fields: int = 1
    # The serialized key of the exported field options mapping.
    id_mapping_key: str = ""

    def get_required_field_ids(self, view) -> List[Optional[int]]:
        """
        The ids of the fields that must always be exposed (they are needed to render
        the view), even if their field options say they are hidden.
        """

        return []

    def get_api_urls_module(self):
        raise NotImplementedError

    def get_api_urls(self):
        return [
            path(
                f"{self.type}/",
                include(self.get_api_urls_module(), namespace=self.type),
            ),
        ]

    def view_created(self, view):
        field_options = view.get_field_options(create_if_missing=True).order_by(
            "-field__primary", "field__id"
        )
        ids_to_update = [
            f.id for f in field_options[0 : self.initially_visible_fields]
        ]
        if ids_to_update:
            self.field_options_model_class.objects.filter(id__in=ids_to_update).update(
                hidden=False
            )

    def export_serialized(
        self,
        view,
        import_export_config: ImportExportConfig,
        cache: Dict,
        files_zip: Optional[ExportZipFile] = None,
        storage: Optional[Storage] = None,
    ):
        serialized = super().export_serialized(
            view, import_export_config, cache, files_zip, storage
        )
        serialized["field_options"] = [
            {
                "id": field_option.id,
                "field_id": field_option.field_id,
                "hidden": field_option.hidden,
                "order": field_option.order,
            }
            for field_option in view.get_field_options()
        ]
        return serialized

    def remap_serialized_field_ids(self, serialized: Dict[str, Any], id_mapping):
        """Maps the exported field ids of the view type to the imported ones."""

    def _map_field_id(self, serialized: Dict[str, Any], key: str, id_mapping, strict):
        old_id = serialized.get(key)
        if old_id:
            mapping = id_mapping["database_fields"]
            if strict:
                serialized[key] = mapping[old_id]
            else:
                serialized[key] = mapping.get(old_id, None)

    def import_serialized(
        self,
        table: Table,
        serialized_values: Dict[str, Any],
        import_export_config: ImportExportConfig,
        id_mapping: Dict[str, Any],
        cache: Dict,
        files_zip: Optional[ZipFile] = None,
        storage: Optional[Storage] = None,
    ):
        serialized_copy = serialized_values.copy()
        field_options = serialized_copy.pop("field_options", [])
        self.remap_serialized_field_ids(serialized_copy, id_mapping)

        view = super().import_serialized(
            table,
            serialized_copy,
            import_export_config,
            id_mapping,
            cache,
            files_zip,
            storage,
        )

        if view is not None:
            id_mapping.setdefault(self.id_mapping_key, {})
            view_field_name = self.view_field_name
            for field_option in field_options:
                field_option_copy = field_option.copy()
                field_option_id = field_option_copy.pop("id")
                new_field_id = id_mapping["database_fields"].get(
                    field_option["field_id"]
                )
                if new_field_id is None:
                    continue
                field_option_copy["field_id"] = new_field_id
                created = self.field_options_model_class.objects.create(
                    **{view_field_name: view}, **field_option_copy
                )
                id_mapping[self.id_mapping_key][field_option_id] = created.id

        return view

    @property
    def view_field_name(self) -> str:
        return self.type + "_view"

    def get_visible_field_options_in_order(self, view):
        required = [i for i in self.get_required_field_ids(view) if i]
        return (
            view.get_field_options(create_if_missing=True)
            .filter(Q(hidden=False) | Q(field__id__in=required))
            .order_by("order", "field__id")
        )

    def get_hidden_fields(
        self, view, field_ids_to_check: Optional[List[int]] = None
    ) -> Set[int]:
        hidden_field_ids = set()
        required = {i for i in self.get_required_field_ids(view) if i}
        fields = view.table.field_set.all()
        field_options = getattr(view, self.field_options_related_name).all()
        options_by_field = {o.field_id: o for o in field_options}

        if field_ids_to_check is not None:
            fields = [f for f in fields if f.id in field_ids_to_check]

        for field in fields:
            if field.id in required:
                continue
            option = options_by_field.get(field.id)
            if option is None or option.hidden:
                hidden_field_ids.add(field.id)
        return hidden_field_ids

    def enhance_queryset(self, queryset, prefetch_field_options=True):
        if prefetch_field_options:
            queryset = queryset.prefetch_related(self.field_options_related_name)
        return queryset


class KanbanViewType(_FieldOptionsViewTypeMixin, ViewType):
    type = "kanban"
    model_class = KanbanView
    field_options_model_class = KanbanViewFieldOptions
    field_options_serializer_class = KanbanViewFieldOptionsSerializer
    field_options_related_name = "kanbanviewfieldoptions_set"
    id_mapping_key = "database_kanban_view_field_options"
    initially_visible_fields = 3
    allowed_fields = ["single_select_field", "card_cover_image_field"]
    serializer_field_names = ["single_select_field", "card_cover_image_field"]
    serializer_field_overrides = {
        "single_select_field": serializers.PrimaryKeyRelatedField(
            queryset=SingleSelectField.objects.all(),
            required=False,
            default=None,
            allow_null=True,
            help_text="References a single select field of which the values are "
            "used as stacks.",
        ),
        "card_cover_image_field": serializers.PrimaryKeyRelatedField(
            queryset=FileField.objects.all(),
            required=False,
            default=None,
            allow_null=True,
            help_text="References a file field of which the first image must be "
            "shown as card cover image.",
        ),
    }
    api_exceptions_map = {
        FieldNotInTable: ERROR_FIELD_NOT_IN_TABLE,
        IncompatibleField: ERROR_INCOMPATIBLE_FIELD,
        KanbanViewFieldDoesNotBelongToSameTable: (
            ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE
        ),
    }

    def get_api_urls_module(self):
        from .api import kanban_urls

        return kanban_urls

    def get_required_field_ids(self, view):
        return [view.single_select_field_id, view.card_cover_image_field_id]

    def prepare_values(self, values, table, user):
        name = "single_select_field"
        if values.get(name, None) is not None:
            if isinstance(values[name], int):
                values[name] = SingleSelectField.objects.get(pk=values[name])
            if values[name].table_id != table.id:
                raise KanbanViewFieldDoesNotBelongToSameTable(
                    "The provided single select field does not belong to the "
                    "kanban view's table."
                )

        name = "card_cover_image_field"
        if values.get(name, None) is not None:
            if isinstance(values[name], int):
                values[name] = FileField.objects.get(pk=values[name])
            if values[name].table_id != table.id:
                raise FieldNotInTable(
                    "The provided file field does not belong to the kanban view's "
                    "table."
                )
        return super().prepare_values(values, table, user)

    def export_serialized(self, view, *args, **kwargs):
        serialized = super().export_serialized(view, *args, **kwargs)
        if view.single_select_field_id:
            serialized["single_select_field_id"] = view.single_select_field_id
        if view.card_cover_image_field_id:
            serialized["card_cover_image_field_id"] = view.card_cover_image_field_id
        return serialized

    def remap_serialized_field_ids(self, serialized, id_mapping):
        for key in ("single_select_field_id", "card_cover_image_field_id"):
            self._map_field_id(serialized, key, id_mapping, strict=False)

    def export_prepared_values(self, view):
        values = super().export_prepared_values(view)
        values["single_select_field"] = view.single_select_field_id
        values["card_cover_image_field"] = view.card_cover_image_field_id
        return values

    def after_field_delete(self, field: Field) -> None:
        if isinstance(field, FileField):
            KanbanView.objects.filter(card_cover_image_field_id=field.id).update(
                card_cover_image_field_id=None
            )
        if isinstance(field, SingleSelectField):
            KanbanView.objects.filter(single_select_field_id=field.id).update(
                single_select_field_id=None
            )

    def after_fields_type_change(self, fields):
        for field in fields:
            specific_type = field_type_registry.get_by_model(field.specific_class)
            if not specific_type.can_represent_files(field):
                KanbanView.objects.filter(card_cover_image_field_id=field.id).update(
                    card_cover_image_field_id=None
                )
            if not specific_type.can_represent_select_options(field):
                KanbanView.objects.filter(single_select_field_id=field.id).update(
                    single_select_field_id=None
                )


def _validate_date_field(field, table: Table, view_name: str):
    """
    Resolves and validates that the field is a date capable field of the table.
    """

    if isinstance(field, int):
        field = Field.objects.get(pk=field)
    if field.table_id != table.id:
        raise FieldNotInTable(
            f"The provided date field does not belong to the {view_name} view's table."
        )
    field_type = field_type_registry.get_by_model(field.specific_class)
    if not field_type.can_represent_date(field.specific):
        raise IncompatibleField("The provided field cannot be used as a date field.")
    return field


class CalendarViewType(_FieldOptionsViewTypeMixin, ViewType):
    type = "calendar"
    model_class = CalendarView
    field_options_model_class = CalendarViewFieldOptions
    field_options_serializer_class = CalendarViewFieldOptionsSerializer
    field_options_related_name = "calendarviewfieldoptions_set"
    id_mapping_key = "database_calendar_view_field_options"
    initially_visible_fields = 1
    allowed_fields = ["date_field", "ical_public"]
    serializer_field_names = ["date_field", "ical_public", "ical_feed_url"]
    serializer_field_overrides = {
        "date_field": serializers.PrimaryKeyRelatedField(
            queryset=Field.objects.all(),
            required=False,
            default=None,
            allow_null=True,
            help_text="References a date field used to place the rows.",
        ),
        "ical_public": serializers.BooleanField(
            required=False,
            allow_null=True,
            default=None,
            help_text="Whether the iCal feed of the view is publicly accessible.",
        ),
        "ical_feed_url": serializers.SerializerMethodField(
            help_text="The URL of the iCal feed. It is only active when "
            "`ical_public` is true."
        ),
    }
    api_exceptions_map = {
        FieldNotInTable: ERROR_FIELD_NOT_IN_TABLE,
        IncompatibleField: ERROR_INCOMPATIBLE_FIELD,
    }

    def get_api_urls_module(self):
        from .api import calendar_urls

        return calendar_urls

    def get_required_field_ids(self, view):
        return [view.date_field_id]

    def prepare_values(self, values, table, user):
        if values.get("date_field", None) is not None:
            values["date_field"] = _validate_date_field(
                values["date_field"], table, "calendar"
            )
        return super().prepare_values(values, table, user)

    def before_view_create(self, values: dict, table: Table, user: AbstractUser):
        if values.get("ical_public"):
            values["ical_slug"] = CalendarView.create_new_ical_slug()

    def before_view_update(self, values: dict, view, user: AbstractUser):
        if values.get("ical_public") and not view.ical_slug:
            values["ical_slug"] = CalendarView.create_new_ical_slug()

    def export_serialized(self, view, *args, **kwargs):
        serialized = super().export_serialized(view, *args, **kwargs)
        if view.date_field_id:
            serialized["date_field_id"] = view.date_field_id
        return serialized

    def remap_serialized_field_ids(self, serialized, id_mapping):
        self._map_field_id(serialized, "date_field_id", id_mapping, strict=False)

    def export_prepared_values(self, view):
        values = super().export_prepared_values(view)
        values["date_field"] = view.date_field_id
        return values

    def after_field_delete(self, field: Field) -> None:
        CalendarView.objects.filter(date_field_id=field.id).update(date_field_id=None)

    def after_fields_type_change(self, fields):
        for field in fields:
            field_type = field_type_registry.get_by_model(field.specific_class)
            if not field_type.can_represent_date(field.specific):
                CalendarView.objects.filter(date_field_id=field.id).update(
                    date_field_id=None
                )


class TimelineViewType(_FieldOptionsViewTypeMixin, ViewType):
    type = "timeline"
    model_class = TimelineView
    field_options_model_class = TimelineViewFieldOptions
    field_options_serializer_class = TimelineViewFieldOptionsSerializer
    field_options_related_name = "timelineviewfieldoptions_set"
    id_mapping_key = "database_timeline_view_field_options"
    initially_visible_fields = 1
    allowed_fields = ["start_date_field", "end_date_field", "timescale"]
    serializer_field_names = ["start_date_field", "end_date_field", "timescale"]
    serializer_field_overrides = {
        "start_date_field": serializers.PrimaryKeyRelatedField(
            queryset=Field.objects.all(),
            required=False,
            default=None,
            allow_null=True,
            help_text="The date field where the bars start.",
        ),
        "end_date_field": serializers.PrimaryKeyRelatedField(
            queryset=Field.objects.all(),
            required=False,
            default=None,
            allow_null=True,
            help_text="The date field where the bars end.",
        ),
        "timescale": serializers.ChoiceField(
            choices=[c[0] for c in TIMESCALE_CHOICES],
            required=False,
            help_text="The unit of the time axis.",
        ),
    }
    api_exceptions_map = {
        FieldNotInTable: ERROR_FIELD_NOT_IN_TABLE,
        IncompatibleField: ERROR_INCOMPATIBLE_FIELD,
        TimelineViewHasInvalidDateSettings: (
            ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS
        ),
    }

    def get_api_urls_module(self):
        from .api import timeline_urls

        return timeline_urls

    def get_required_field_ids(self, view):
        return [view.start_date_field_id, view.end_date_field_id]

    def prepare_values(self, values, table, user):
        for name in ("start_date_field", "end_date_field"):
            if values.get(name, None) is not None:
                values[name] = _validate_date_field(values[name], table, "timeline")

        start = values.get("start_date_field")
        end = values.get("end_date_field")
        if start is not None and end is not None:
            if not date_fields_are_compatible(start.specific, end.specific):
                raise TimelineViewHasInvalidDateSettings(
                    "The start and end date fields are not compatible."
                )
        return super().prepare_values(values, table, user)

    def export_serialized(self, view, *args, **kwargs):
        serialized = super().export_serialized(view, *args, **kwargs)
        if view.start_date_field_id:
            serialized["start_date_field_id"] = view.start_date_field_id
        if view.end_date_field_id:
            serialized["end_date_field_id"] = view.end_date_field_id
        serialized["timescale"] = view.timescale
        return serialized

    def remap_serialized_field_ids(self, serialized, id_mapping):
        for key in ("start_date_field_id", "end_date_field_id"):
            self._map_field_id(serialized, key, id_mapping, strict=True)

    def export_prepared_values(self, view):
        values = super().export_prepared_values(view)
        values["start_date_field"] = view.start_date_field_id
        values["end_date_field"] = view.end_date_field_id
        return values

    def enhance_queryset(self, queryset, prefetch_field_options=True):
        queryset = super().enhance_queryset(queryset, prefetch_field_options)
        return queryset.select_related("start_date_field", "end_date_field")

    def after_field_delete(self, field: Field) -> None:
        TimelineView.objects.filter(start_date_field_id=field.id).update(
            start_date_field_id=None
        )
        TimelineView.objects.filter(end_date_field_id=field.id).update(
            end_date_field_id=None
        )

    def after_fields_type_change(self, fields):
        for field in fields:
            field_type = field_type_registry.get_by_model(field.specific_class)
            if not field_type.can_represent_date(field.specific):
                self.after_field_delete(field)
