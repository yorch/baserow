from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet

from rest_framework import serializers

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import FieldExtensionType
from baserow.core.registries import ImportExportConfig

from .exceptions import SemanticSearchNotAvailable, SemanticSearchNotSupported
from .handler import SemanticSearchHandler
from .models import SemanticSearchField

Status = SemanticSearchField.Status


class SemanticSearchEnabledSerializerField(serializers.BooleanField):
    """Whether semantic search is enabled, read from the setting of the field."""

    def __init__(self, **kwargs):
        kwargs["read_only"] = True
        super().__init__(**kwargs)

    def get_attribute(self, instance: Field) -> bool:
        return SemanticSearchHandler.is_enabled(instance)


class SemanticSearchStatusSerializerField(serializers.CharField):
    """The status of the indexing, null when semantic search is disabled."""

    def __init__(self, **kwargs):
        kwargs["read_only"] = True
        kwargs["allow_null"] = True
        super().__init__(**kwargs)

    def get_attribute(self, instance: Field) -> Optional[str]:
        return SemanticSearchHandler.get_status(instance)


class SemanticSearchFieldExtensionType(FieldExtensionType):
    """
    Lets the people who can update a field switch semantic search on or off, and shows
    its status.
    """

    type = "semantic_search"
    request_serializer_field_names = ["semantic_search_enabled"]
    serializer_field_names = ["semantic_search_enabled", "semantic_search_status"]

    def get_request_serializer_field_overrides(self) -> Dict[str, serializers.Field]:
        return {
            "semantic_search_enabled": serializers.BooleanField(
                required=False,
                help_text="Whether the values of the field are indexed so that rows "
                "can be found by their meaning. It requires pgvector and an "
                "embeddings service, and a field that contains text.",
            )
        }

    def get_serializer_field_overrides(self) -> Dict[str, serializers.Field]:
        return {
            "semantic_search_enabled": SemanticSearchEnabledSerializerField(
                help_text="Whether semantic search is enabled for the field."
            ),
            "semantic_search_status": SemanticSearchStatusSerializerField(
                help_text="Null when semantic search is disabled, `unavailable` when "
                "this instance can't index, otherwise `indexing`, `ready`, `error` "
                "or `incompatible`."
            ),
        }

    def enhance_fields_queryset(self, queryset: QuerySet) -> QuerySet:
        return queryset.select_related("semantic_search")

    def prefetch_fields(self, fields: List[Field]):
        relation = Field._meta.get_field("semantic_search")
        missing = [field for field in fields if not relation.is_cached(field)]
        if not missing:
            return
        settings_by_field_id = {
            setting.field_id: setting
            for setting in SemanticSearchField.objects.filter(
                field_id__in=[field.id for field in missing]
            )
        }
        for field in missing:
            relation.set_cached_value(field, settings_by_field_id.get(field.id))

    def after_create(self, user: AbstractUser, field: Field, values: Dict[str, Any]):
        if values.get("semantic_search_enabled"):
            SemanticSearchHandler.enable(field)

    def after_update(
        self,
        user: AbstractUser,
        field: Field,
        old_field: Field,
        values: Dict[str, Any],
    ):
        requested = values.get("semantic_search_enabled")
        setting = SemanticSearchHandler.refresh_setting(field)
        if setting is None:
            if requested:
                SemanticSearchHandler.enable(field)
            return
        if requested is False:
            SemanticSearchHandler.disable(field)
            return
        if not SemanticSearchHandler.is_compatible(field):
            # The person changed the field itself, so the setting is dropped. When a
            # field it depends on changed, the setting is kept.
            SemanticSearchHandler.disable(field)
        elif setting.status == Status.INCOMPATIBLE:
            SemanticSearchHandler.reindex(field)

    def after_duplicate(
        self,
        user: AbstractUser,
        original_field: Field,
        new_field: Field,
        duplicate_data: bool,
    ):
        setting = SemanticSearchHandler.get_setting(original_field)
        if setting is None:
            return
        can_index = (
            setting.status != Status.INCOMPATIBLE
            and SemanticSearchHandler.is_available()
            and SemanticSearchHandler.is_compatible(new_field)
        )
        if not can_index:
            SemanticSearchHandler.create_setting(
                new_field,
                Status.INCOMPATIBLE
                if setting.status == Status.INCOMPATIBLE
                else Status.INDEXING,
            )
            return
        try:
            SemanticSearchHandler.enable(
                new_field,
                copy_vectors_from_field_id=original_field.id
                if duplicate_data
                else None,
            )
        except (SemanticSearchNotAvailable, SemanticSearchNotSupported):
            SemanticSearchHandler.create_setting(new_field)

    def export_prepared_values(self, field: Field) -> Dict[str, Any]:
        return {"semantic_search_enabled": SemanticSearchHandler.is_enabled(field)}

    def export_serialized(
        self, field: Field, import_export_config: Optional[ImportExportConfig]
    ) -> Dict[str, Any]:
        # A field that isn't saved yet, like one of an Airtable import, has no setting.
        if field.pk is None or not SemanticSearchHandler.is_enabled(field):
            return {}
        return {"enabled": True}

    def import_serialized(
        self,
        field: Field,
        values: Dict[str, Any],
        serialized_values: Dict[str, Any],
        id_mapping: Dict[str, Any],
        import_export_config: ImportExportConfig,
    ):
        if not values.get("enabled"):
            return

        SemanticSearchHandler.create_setting(field)
        # The database of a snapshot has no workspace, so it only remembers the flag.
        if SemanticSearchHandler.get_workspace_id(field) is None:
            return
        # A template is indexed when it's installed, and the rows aren't imported
        # yet, so the indexing starts when their search data is updated.
        if import_export_config.reduce_disk_space_usage:
            return

        copy_from = None
        if (
            import_export_config.is_duplicate
            and not import_export_config.is_template
            and not import_export_config.only_structure
        ):
            copy_from = serialized_values.get("id")
        SemanticSearchHandler.queue_full_update(field, copy_from, start_indexing=False)
