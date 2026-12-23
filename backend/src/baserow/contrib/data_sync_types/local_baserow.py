from copy import deepcopy
from typing import Any, Dict, List, Optional

from django.db import transaction

from rest_framework import serializers

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import (
    DataSyncProperty,
    DataSyncType,
)
from baserow.contrib.database.data_sync.utils import (
    SourceOption,
    compare_date,
    update_baserow_field_select_options,
)
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.rows.operations import ReadDatabaseRowOperationType
from baserow.contrib.database.table.cache import invalidate_table_in_model_cache
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.registries import view_type_registry
from baserow.core.db import specific_iterator
from baserow.core.deferred_callbacks import (
    is_deferred_callback_context_active,
    register_deferred_callback,
)
from baserow.core.exceptions import PermissionException
from baserow.core.handler import CoreHandler
from baserow.core.models import Template
from baserow.core.utils import ChildProgressBuilder

from .models import LocalBaserowTableDataSync
from .properties import NumberSyncProperty

SUPPORTED_SOURCE_FIELD_TYPES = (
    "text",
    "long_text",
    "url",
    "email",
    "number",
    "rating",
    "boolean",
    "date",
    "duration",
    "file",
    "phone_number",
    "created_on",
    "last_modified",
    "uuid",
    "autonumber",
    "ai",
    "single_select",
)

# Attributes of the source fields that are never copied to the target field.
EXCLUDED_ATTRIBUTES = {"select_options", "single_select_default"}


class LocalBaserowIDProperty(NumberSyncProperty):
    unique_primary = True


class LocalBaserowFieldProperty(DataSyncProperty):
    """
    Maps a field of the source table to a field of the synced table. The target field
    has the same type as the source field, except for the types that can't be
    reproduced as a field with the same behavior: created on and last modified become
    a plain date field, UUID becomes text, autonumber becomes a number, and an AI
    field becomes the field that stores its output.
    """

    immutable_properties = True

    def __init__(self, key: str, name: str, field: Field):
        super().__init__(key, name)
        self.field = field
        self.source_type = field_type_registry.get_by_model(field).type

    @property
    def has_select_options(self) -> bool:
        return self.source_type == "single_select" or (
            self.source_type == "ai" and self.field.ai_output_type == "choice"
        )

    def _get_target_type(self) -> str:
        if self.source_type in ("created_on", "last_modified"):
            return "date"
        if self.source_type == "uuid":
            return "text"
        if self.source_type == "autonumber":
            return "number"
        if self.source_type == "ai":
            return "single_select" if self.has_select_options else "long_text"
        return self.source_type

    def to_baserow_field(self) -> Field:
        source_type = field_type_registry.get(self.source_type)
        target_type = field_type_registry.get(self._get_target_type())
        target = target_type.model_class(name=self.name)

        if self.source_type == "autonumber":
            target.number_decimal_places = 0
            target.number_negative = False
            return target

        if self.source_type == "ai":
            if not self.has_select_options:
                target.long_text_enable_rich_text = bool(
                    self.field.long_text_enable_rich_text
                )
            return target

        if self.source_type == "uuid":
            return target

        if self.source_type in ("created_on", "last_modified"):
            attribute_names = [
                "date_format",
                "date_include_time",
                "date_time_format",
                "date_show_tzinfo",
                "date_force_timezone",
                "date_force_timezone_offset",
            ]
        else:
            attribute_names = [
                name
                for name in source_type.allowed_fields
                if name not in EXCLUDED_ATTRIBUTES
            ]
        for attribute_name in attribute_names:
            if attribute_name == "name" or not hasattr(self.field, attribute_name):
                continue
            if not hasattr(target, attribute_name):
                continue
            setattr(target, attribute_name, getattr(self.field, attribute_name))
        return target

    def get_metadata(
        self, baserow_field: Field, existing_metadata: Optional[dict] = None
    ) -> Optional[dict]:
        if not self.has_select_options:
            return None

        existing_mapping = (existing_metadata or {}).get("select_options_mapping", {})
        source_options = [
            SourceOption(
                id=option.id, value=option.value, color=option.color, order=option.order
            )
            for option in self.field.select_options.all()
        ]
        mapping = update_baserow_field_select_options(
            source_options, baserow_field, existing_mapping
        )

        if self.source_type == "single_select":
            default = mapping.get(str(self.field.single_select_default))
            if getattr(baserow_field, "single_select_default", None) != default:
                baserow_field.single_select_default = default
                baserow_field.save(update_fields=["single_select_default"])

        return {"select_options_mapping": mapping}

    def prepare_value(self, value: Any, metadata: Optional[dict]) -> Any:
        if value is None:
            return None
        if self.source_type == "ai":
            from baserow.contrib.ai_field.registries import ai_field_output_registry

            output_type = ai_field_output_registry.get(self.field.ai_output_type)
            return output_type.prepare_data_sync_value(value, self.field, metadata)
        if self.source_type == "single_select":
            mapping = (metadata or {}).get("select_options_mapping") or {}
            return mapping.get(str(value))
        if self.source_type == "uuid":
            return str(value)
        return value

    def is_equal(self, baserow_row_value: Any, data_sync_row_value: Any) -> bool:
        if self.source_type in ("created_on", "last_modified", "date"):
            return compare_date(baserow_row_value, data_sync_row_value)
        if self.source_type == "uuid":
            return str(baserow_row_value) == str(data_sync_row_value)
        return baserow_row_value == data_sync_row_value


class LocalBaserowTableDataSyncType(DataSyncType):
    type = "local_baserow_table"
    model_class = LocalBaserowTableDataSync
    allowed_fields = ["source_table_id", "source_table_view_id", "authorized_user_id"]
    request_serializer_field_names = ["source_table_id", "source_table_view_id"]
    serializer_field_names = ["source_table_id", "source_table_view_id"]
    serializer_field_overrides = {
        "source_table_id": serializers.IntegerField(
            required=True,
            allow_null=False,
            help_text="The id of the Baserow table that must be synced.",
        ),
        "source_table_view_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            default=None,
            help_text="If provided, then only the visible fields and rows matching "
            "the filters of this view are synced.",
        ),
    }

    def get_connection_fields(self) -> List[str]:
        # The source table is not a secret or a credential of the author, so nothing
        # has to be blanked in a user template.
        return []

    def prepare_values(self, user, values, instance=None, extends_sync=False):
        # The user must never be provided by the client. Whoever creates or changes
        # the source authorizes the sync with their own permissions.
        values = dict(values)
        source_changed = any(
            key in values for key in ("source_table_id", "source_table_view_id")
        )
        if "authorized_user_id" in values or source_changed:
            values["authorized_user_id"] = user.id

        # Changing the source or extending what is synced exposes more of the
        # source table, so the acting user must be allowed to read it.
        if source_changed or extends_sync:
            source_table_id = values.get(
                "source_table_id",
                instance.source_table_id if instance is not None else None,
            )
            if source_table_id is not None:
                table = (
                    Table.objects.select_related("database__workspace")
                    .filter(id=source_table_id)
                    .first()
                )
                if table is None:
                    raise SyncError("The source table doesn't exist.")
                CoreHandler().check_permissions(
                    user,
                    ReadDatabaseRowOperationType.type,
                    workspace=table.database.workspace,
                    context=table,
                )
                view_id = values.get(
                    "source_table_view_id",
                    instance.source_table_view_id if instance is not None else None,
                )
                if view_id is not None:
                    try:
                        ViewHandler().get_view_as_user(
                            user, view_id, table_id=table.id
                        )
                    except (ViewDoesNotExist, PermissionException):
                        raise SyncError(
                            f"The view with id {view_id} does not exist."
                        )
        return values

    def before_sync_table(self, user, instance):
        if instance.authorized_user_id is None:
            instance.authorized_user = user
            instance.save(update_fields=["authorized_user"])

    def _get_source(self, instance: LocalBaserowTableDataSync):
        """
        Resolves and checks the source table, the authorized user and the optional
        view.

        :raises SyncError: When the source can't be used.
        :return: Tuple containing the table, the view or None, and the user.
        """

        user = instance.authorized_user
        table = None
        if instance.source_table_id:
            table = (
                Table.objects.select_related("database__workspace")
                .filter(id=instance.source_table_id)
                .first()
            )
        if table is None:
            raise SyncError("The source table doesn't exist.")

        has_access = False
        if user is not None:
            try:
                has_access = CoreHandler().check_permissions(
                    user,
                    ReadDatabaseRowOperationType.type,
                    workspace=table.database.workspace,
                    context=table,
                )
            except PermissionException:
                has_access = False
        if not has_access:
            raise SyncError("The authorized user doesn't have access to the table.")

        if Template.Type.USER in table.database.workspace.get_template_types():
            raise SyncError("A table of a user template can't be synced.")

        view = None
        if instance.source_table_view_id:
            try:
                view = ViewHandler().get_view_as_user(
                    user, instance.source_table_view_id, table_id=table.id
                )
            except (ViewDoesNotExist, PermissionException):
                raise SyncError(
                    f"The view with id {instance.source_table_view_id} does not exist."
                )
        return table, view, user

    def _get_source_fields(self, table: Table, view) -> List[Field]:
        fields = list(
            specific_iterator(
                Field.objects.filter(table=table, trashed=False).order_by(
                    "-primary", "order", "id"
                )
            )
        )
        if view is not None:
            view_type = view_type_registry.get_by_model(view.specific_class)
            try:
                visible_field_ids = list(
                    view_type.get_visible_field_options_in_order(
                        view.specific
                    ).values_list("field_id", flat=True)
                )
            except NotImplementedError:
                raise SyncError(
                    "The type of the selected view can't be used to sync the table."
                )
            by_id = {field.id: field for field in fields}
            fields = [by_id[i] for i in visible_field_ids if i in by_id]
        return [
            field
            for field in fields
            if field_type_registry.get_by_model(field).type
            in SUPPORTED_SOURCE_FIELD_TYPES
        ]

    def get_properties(self, instance) -> List[DataSyncProperty]:
        table, view, user = self._get_source(instance)
        properties: List[DataSyncProperty] = [
            LocalBaserowIDProperty("id", "Row ID"),
        ]
        for field in self._get_source_fields(table, view):
            properties.append(
                LocalBaserowFieldProperty(f"field_{field.id}", field.name, field)
            )
        return properties

    def get_all_rows(
        self,
        instance,
        progress_builder: Optional[ChildProgressBuilder] = None,
    ) -> List[Dict]:
        progress = ChildProgressBuilder.build(progress_builder, child_total=10)

        table, view, user = self._get_source(instance)
        properties = {p.key: p for p in self.get_properties(instance)}
        enabled = {
            p.key: p.metadata
            for p in DataSyncSyncedProperty.objects.filter(data_sync=instance)
            if p.key in properties
        }
        enabled_keys = [key for key in properties if key in enabled and key != "id"]
        progress.increment(by=1)

        model = table.get_model()
        if view is not None:
            queryset = ViewHandler().get_queryset(user, view, model=model)
        else:
            queryset = model.objects.all().order_by("id")
        records = list(queryset.values("id", *enabled_keys))
        progress.increment(by=7)

        rows = []
        for record in records:
            row = {"id": record["id"]}
            for key in enabled_keys:
                row[key] = properties[key].prepare_value(record[key], enabled[key])
            rows.append(row)
        progress.increment(by=2)
        return rows

    # Import and export

    def import_serialized(
        self,
        table,
        serialized_values,
        id_mapping,
        import_export_config,
    ):
        def do_import():
            return self._import_serialized(
                table, serialized_values, id_mapping, import_export_config
            )

        if is_deferred_callback_context_active():
            # The source table could be part of a later imported application, so the
            # decision can only be made when everything has been imported.
            def deferred():
                with transaction.atomic():
                    do_import()

            register_deferred_callback(deferred)
            return None
        return do_import()

    def _import_serialized(self, table, serialized_values, id_mapping, config):
        table_mapping = id_mapping.get("database_tables", {})
        view_mapping = id_mapping.get("database_views", {})
        source_table_id = serialized_values.get("source_table_id")
        source_view_id = serialized_values.get("source_table_view_id")

        new_table_id = None
        source_in_import = False
        if source_table_id is not None:
            if source_table_id in table_mapping:
                new_table_id = table_mapping[source_table_id]
                source_in_import = True
            elif config.keeps_unmapped_references:
                new_table_id = source_table_id

        new_view_id = None
        if new_table_id is not None and source_view_id is not None:
            if source_view_id in view_mapping:
                new_view_id = view_mapping[source_view_id]
            elif config.keeps_unmapped_references:
                new_view_id = source_view_id
            else:
                new_table_id = None

        if new_table_id is None:
            self._unlock_table(table, serialized_values, id_mapping)
            return None

        values = deepcopy(serialized_values)
        values["source_table_id"] = new_table_id
        values["source_table_view_id"] = new_view_id
        values["authorized_user_id"] = None

        if source_in_import:
            field_mapping = id_mapping.get("database_fields", {})
            option_mapping = id_mapping.get("database_field_select_options", {})
            for serialized_property in values.get("properties", []):
                key = serialized_property["key"]
                if key.startswith("field_"):
                    try:
                        old_field_id = int(key[len("field_") :])
                    except ValueError:
                        old_field_id = None
                    if old_field_id in field_mapping:
                        serialized_property["key"] = (
                            f"field_{field_mapping[old_field_id]}"
                        )
                metadata = serialized_property.get("metadata") or {}
                source_mapping = metadata.get("select_options_mapping")
                if source_mapping:
                    metadata["select_options_mapping"] = {
                        str(option_mapping[int(source_id)]): target
                        for source_id, target in source_mapping.items()
                        if int(source_id) in option_mapping
                    }
                    serialized_property["metadata"] = metadata

        return super().import_serialized(table, values, id_mapping, config)

    def _unlock_table(self, table, serialized_values, id_mapping):
        """
        The source isn't available, so the table can't be synced. It becomes a
        regular table of which the fields can be edited.
        """

        field_mapping = id_mapping.get("database_fields", {})
        field_ids = [
            field_mapping[p["field_id"]]
            for p in serialized_values.get("properties", [])
            if p["field_id"] in field_mapping
        ]
        Field.objects.filter(table=table).filter(id__in=field_ids).update(
            read_only=False, immutable_type=False, immutable_properties=False
        )
        invalidate_table_in_model_cache(table.id)
