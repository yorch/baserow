from typing import Any, Dict, List, Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser

from rest_framework import serializers
from rest_framework.exceptions import ValidationError as DRFValidationError

from baserow.contrib.database.api.rows.serializers import (
    RowSerializer,
    get_row_serializer_class,
)
from baserow.contrib.database.api.utils import extract_field_ids_from_list
from baserow.contrib.database.fields.models import Field
from baserow.contrib.integrations.local_baserow.mixins import (
    LocalBaserowTableServiceFilterableMixin,
    import_refinement_field_id,
)
from baserow.contrib.integrations.local_baserow.service_types import (
    LocalBaserowSubjectReadableTablesMixin,
    LocalBaserowTableRowsListServiceTypeMixin,
    LocalBaserowViewServiceType,
)
from baserow.core.embeddings import EmbeddingsServiceError, vector_search_available
from baserow.core.formula.serializers import FormulaSerializerField
from baserow.core.formula.validator import ensure_string
from baserow.core.models import Workspace
from baserow.core.services.dispatch_context import DispatchContext
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
    UnexpectedDispatchException,
)
from baserow.core.services.models import Service
from baserow.core.services.registries import DispatchTypes
from baserow.core.services.types import (
    DispatchResult,
    FormulaToResolve,
    ServiceSubClass,
)

from .exceptions import SemanticSearchNotAvailable
from .handler import SemanticSearchHandler
from .models import LocalBaserowSemanticSearch, SemanticSearchField

Status = SemanticSearchField.Status

SEARCH_FIELDS_INVALID = (
    "One or more fields to search in aren't fields with semantic search enabled of "
    "the given table."
)
INCLUDED_FIELDS_INVALID = (
    "One or more included fields are not related to the given table."
)
RESULT_PROPERTIES = ("id", "score", "similarity", "matched_field")


def get_max_results() -> int:
    """
    :return: The most rows a semantic search can return on this instance.
    """

    return settings.BASEROW_SEMANTIC_SEARCH_MAX_RESULTS


def _get_through_field_ids(service: LocalBaserowSemanticSearch, name: str) -> list[int]:
    """
    :param service: The service.
    :param name: The name of the many to many relation.
    :return: The ids of the linked fields, including the trashed ones.
    """

    through = getattr(LocalBaserowSemanticSearch, name).through
    return sorted(
        through.objects.filter(localbaserowsemanticsearch_id=service.pk).values_list(
            "field_id", flat=True
        )
    )


def _replace_links(
    service: LocalBaserowSemanticSearch, name: str, field_ids: list[int]
):
    """
    Replaces the links to fields, the ones to trashed fields included, so that a
    restored field isn't chosen again without anyone choosing it.

    :param service: The service.
    :param name: The name of the many to many relation.
    :param field_ids: The ids of the fields that are linked from now on.
    """

    through = getattr(LocalBaserowSemanticSearch, name).through
    through.objects.filter(localbaserowsemanticsearch_id=service.pk).delete()
    through.objects.bulk_create(
        [
            through(localbaserowsemanticsearch_id=service.pk, field_id=field_id)
            for field_id in field_ids
        ]
    )
    # Drop what was prefetched, so that the next read sees the new links.
    prefetched = getattr(service, "_prefetched_objects_cache", None)
    if prefetched:
        prefetched.pop(name, None)


class LocalBaserowSemanticSearchServiceType(
    LocalBaserowSubjectReadableTablesMixin,
    LocalBaserowTableRowsListServiceTypeMixin,
    LocalBaserowTableServiceFilterableMixin,
    LocalBaserowViewServiceType,
):
    """
    Finds the rows of a table, or of a view, that best match the meaning of a text.
    The rows are ranked by how close the meaning of their fields with semantic search
    is to the text, together with how well their words match.
    """

    type = "local_baserow_semantic_search"
    form_choices_with_views = True
    model_class = LocalBaserowSemanticSearch
    dispatch_types = [DispatchTypes.DATA, DispatchTypes.ACTION]
    serializer_mixins = LocalBaserowTableServiceFilterableMixin.mixin_serializer_mixins

    @property
    def simple_formula_fields(self):
        return super().simple_formula_fields + ["search_query"]

    @property
    def allowed_fields(self):
        return (
            super().allowed_fields
            + LocalBaserowTableServiceFilterableMixin.mixin_allowed_fields
            + [
                "search_all_fields",
                "include_all_fields",
                "search_query",
                "max_results",
                "min_similarity",
            ]
        )

    @property
    def serializer_field_names(self):
        return (
            super().serializer_field_names
            + LocalBaserowTableServiceFilterableMixin.mixin_serializer_field_names
            + [
                "search_all_fields",
                "search_field_ids",
                "include_all_fields",
                "included_field_ids",
                "search_query",
                "max_results",
                "min_similarity",
            ]
        )

    @property
    def serializer_field_overrides(self):
        return {
            **super().serializer_field_overrides,
            **LocalBaserowTableServiceFilterableMixin.mixin_serializer_field_overrides,
            "search_all_fields": serializers.BooleanField(
                read_only=True,
                help_text="Whether no fields to search in were chosen, so that every "
                "field with semantic search is searched.",
            ),
            "search_field_ids": serializers.ListField(
                child=serializers.IntegerField(),
                required=False,
                help_text="The ids of the fields to search in. Empty searches every "
                "field with semantic search.",
            ),
            "include_all_fields": serializers.BooleanField(
                read_only=True,
                help_text="Whether no fields to return were chosen, so that every "
                "field is returned.",
            ),
            "included_field_ids": serializers.ListField(
                child=serializers.IntegerField(),
                required=False,
                help_text="The ids of the fields that are returned. Empty returns "
                "every field.",
            ),
            "search_query": FormulaSerializerField(
                help_text="The text of which the meaning is searched.",
            ),
            "max_results": serializers.IntegerField(
                min_value=1,
                max_value=get_max_results(),
                required=False,
                help_text="The most rows that are returned.",
            ),
            "min_similarity": serializers.FloatField(
                min_value=0,
                max_value=1,
                required=False,
                allow_null=True,
                help_text="Rows that are less similar than this are left out.",
            ),
        }

    class SerializedDict(
        LocalBaserowViewServiceType.SerializedDict,
        LocalBaserowTableServiceFilterableMixin.SerializedDict,
    ):
        search_all_fields: bool
        search_field_ids: List[int]
        include_all_fields: bool
        included_field_ids: List[int]
        search_query: str
        max_results: int
        min_similarity: Optional[float]

    # Availability and configuration

    def is_deactivated(self, workspace: Workspace) -> bool:
        return not vector_search_available()

    def get_max_result_limit(self, service: Service):
        return self._get_max_results(service)

    def get_default_result_limit(self, service: Service):
        return self._get_max_results(service)

    @staticmethod
    def _get_max_results(service: LocalBaserowSemanticSearch) -> int:
        return max(1, min(service.max_results, get_max_results()))

    def get_configuration_errors(self, service: ServiceSubClass) -> dict[str, str]:
        errors = super().get_configuration_errors(service)
        if service.table_id and not self._get_searchable_fields(
            service, raise_error=False
        ):
            errors["search_field_ids"] = "unavailable"
        return errors

    def enhance_queryset(self, queryset):
        return (
            super()
            .enhance_queryset(queryset)
            .prefetch_related("search_fields", "included_fields")
        )

    def outdates_sample_data(self, changes) -> bool:
        return (
            "search_all_fields" in changes
            or "include_all_fields" in changes
            or super().outdates_sample_data(changes)
        )

    # Fields

    def _get_searchable_fields(
        self, service: LocalBaserowSemanticSearch, raise_error: bool = True
    ) -> list[Field]:
        """
        :param service: The service.
        :param raise_error: Whether the reason that nothing can be searched is raised.
        :raises ServiceImproperlyConfiguredDispatchException: When there is no field
            to search in.
        :return: The fields to search in: the chosen ones, or all the ones of the
            table, that have semantic search and a value that is text.
        """

        enabled = list(
            Field.objects.filter(
                table_id=service.table_id, semantic_search__isnull=False
            )
            .select_related("semantic_search")
            .order_by("order", "id")
        )
        if not service.search_all_fields:
            chosen_ids = {field.id for field in service.search_fields.all()}
            enabled = [field for field in enabled if field.id in chosen_ids]
        searchable = [
            field
            for field in enabled
            if field.semantic_search.status != Status.INCOMPATIBLE
        ]
        if searchable or not raise_error:
            return searchable

        if enabled:
            message = (
                "The fields with semantic search can't be searched right now, "
                "because their values aren't text anymore."
            )
        elif service.search_all_fields:
            message = "The table has no fields with semantic search enabled."
        else:
            message = "None of the selected fields has semantic search enabled anymore."
        raise ServiceImproperlyConfiguredDispatchException(message)

    def _validate_field_ids(
        self,
        values: Dict[str, Any],
        instance: Optional[LocalBaserowSemanticSearch],
        ids_key: str,
        relation: str,
        must_have_semantic_search: bool,
    ) -> list[int]:
        """
        :param values: The prepared values, that hold the ids and maybe the table.
        :param instance: The current instance if it exists.
        :param ids_key: The key of the ids in the values.
        :param relation: The name of the relation the ids are stored in.
        :param must_have_semantic_search: Whether the fields must have semantic search.
        :raises DRFValidationError: When an id isn't valid.
        :return: The unique ids, in the order they were given.
        """

        message = INCLUDED_FIELDS_INVALID
        if must_have_semantic_search:
            message = SEARCH_FIELDS_INVALID

        field_ids = list(dict.fromkeys(values[ids_key] or []))
        if not field_ids:
            return []

        table = values.get("table", getattr(instance, "table", None))
        # Fields that were chosen before are kept even if they are trashed or lost
        # their setting, so that a service isn't broken by a change of a field.
        stored_ids = (
            set(_get_through_field_ids(instance, relation)) if instance else set()
        )
        queryset = Field.objects.filter(
            id__in=field_ids, table_id=table.id if table else None
        )
        if must_have_semantic_search:
            queryset = queryset.filter(semantic_search__isnull=False)
        valid_ids = set(queryset.values_list("id", flat=True)) | stored_ids
        if any(field_id not in valid_ids for field_id in field_ids):
            raise DRFValidationError(
                detail={"detail": message, "error": "invalid_field"},
                code="invalid_field",
            )
        return field_ids

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[LocalBaserowSemanticSearch] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        if "table" in values and instance is not None:
            new_table = values["table"]
            new_table_id = new_table.id if new_table else None
            if new_table_id != instance.table_id:
                # The fields belong to the previous table.
                values.setdefault("search_field_ids", [])
                values.setdefault("included_field_ids", [])

        for ids_key, flag_key, relation, must_have_semantic_search in (
            ("search_field_ids", "search_all_fields", "search_fields", True),
            ("included_field_ids", "include_all_fields", "included_fields", False),
        ):
            if ids_key not in values:
                continue
            values[ids_key] = self._validate_field_ids(
                values, instance, ids_key, relation, must_have_semantic_search
            )
            # Only decided when the fields are chosen, so that fields that are deleted
            # afterwards never widen what is searched or returned.
            values.setdefault(flag_key, len(values[ids_key]) == 0)

        return values

    def after_create(self, instance: LocalBaserowSemanticSearch, values: Dict):
        super().after_create(instance, values)
        self._set_field_links(instance, values)

    def after_update(
        self, instance: LocalBaserowSemanticSearch, values: Dict, changes: Dict
    ):
        super().after_update(instance, values, changes)
        self._set_field_links(instance, values)

    def _set_field_links(self, instance: LocalBaserowSemanticSearch, values: Dict):
        if "search_field_ids" in values:
            _replace_links(instance, "search_fields", values["search_field_ids"])
        if "included_field_ids" in values:
            _replace_links(instance, "included_fields", values["included_field_ids"])

    def export_prepared_values(self, instance: Service) -> dict[str, any]:
        values = super().export_prepared_values(instance)
        # Including the trashed fields, so that an undo restores the exact links.
        values["search_field_ids"] = _get_through_field_ids(instance, "search_fields")
        values["included_field_ids"] = _get_through_field_ids(
            instance, "included_fields"
        )
        return values

    # Import and export

    def serialize_property(
        self,
        service: LocalBaserowSemanticSearch,
        prop_name: str,
        import_export_config=None,
        files_zip=None,
        storage=None,
        cache=None,
    ):
        if prop_name == "search_field_ids":
            return service.search_field_ids
        if prop_name == "included_field_ids":
            return service.included_field_ids

        return super().serialize_property(
            service,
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
        id_mapping: Dict[str, Any],
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        if prop_name in ("search_field_ids", "included_field_ids"):
            mapped = (
                import_refinement_field_id(
                    field_id, id_mapping, kwargs.get("import_export_config")
                )
                for field_id in value or []
            )
            return [field_id for field_id in mapped if field_id is not None]

        if prop_name == "max_results":
            return max(1, min(value or 1, get_max_results()))

        return super().deserialize_property(
            prop_name,
            value,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )

    def create_instance_from_serialized(
        self,
        serialized_values,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        # The relations can only be set once the service exists.
        search_field_ids = serialized_values.pop("search_field_ids", [])
        included_field_ids = serialized_values.pop("included_field_ids", [])

        service = super().create_instance_from_serialized(
            serialized_values,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )
        _replace_links(service, "search_fields", search_field_ids)
        _replace_links(service, "included_fields", included_field_ids)
        return service

    # Formulas and paths

    def formulas_to_resolve(self, service: ServiceSubClass) -> list[FormulaToResolve]:
        return super().formulas_to_resolve(service) + [
            FormulaToResolve(
                "search_query",
                service.search_query,
                lambda value: ensure_string(value, allow_empty=True),
                'property "Search query"',
            )
        ]

    def import_path(self, path, id_mapping, **kwargs):
        # The row index, "row" and the field.
        if len(path) >= 3 and path[1] == "row":
            index, row, field_dbname, *rest = path
            if str(field_dbname).startswith("field_"):
                field_dbname = (
                    self.import_property_name(field_dbname, id_mapping) or field_dbname
                )
            return [index, row, field_dbname, *rest]
        return path

    def import_context_path(self, path, id_mapping, **kwargs):
        if len(path) >= 2 and path[0] == "row":
            row, field_dbname, *rest = path
            if str(field_dbname).startswith("field_"):
                field_dbname = (
                    self.import_property_name(field_dbname, id_mapping) or field_dbname
                )
            return [row, field_dbname, *rest]
        return path

    def extract_properties(
        self, service: Service, path: List[str], **kwargs
    ) -> List[str]:
        if not path:
            return super().extract_properties(service, path, **kwargs)
        if path[0] == "row":
            if len(path) == 1:
                return super().extract_properties(service, [], **kwargs)
            return super().extract_properties(service, path[1:], **kwargs)
        return ["id"]

    def prepare_value_path(self, service: Service, path: List[str]):
        if len(path) >= 2 and path[0] == "row":
            return ["row", *super().prepare_value_path(service, path[1:])]
        return path

    def sanitize_result(self, service, result, allowed_field_names):
        if result is None:
            return None

        allowed = self._convert_allowed_field_names(service, allowed_field_names)
        return {
            **result,
            "results": [
                {
                    **{
                        key: value
                        for key, value in item.items()
                        if key in RESULT_PROPERTIES
                    },
                    "row": {
                        key: value
                        for key, value in (item.get("row") or {}).items()
                        if key in allowed
                    },
                }
                for item in result["results"]
            ],
        }

    # Schema

    def generate_schema(
        self,
        service: LocalBaserowSemanticSearch,
        allowed_fields: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        if service.table_id is None:
            return None

        table_properties = self.get_table_properties(service) or {}
        included_ids = (
            None
            if service.include_all_fields
            else {field.id for field in service.included_fields.all()}
        )
        row_properties = {}
        for name, value in table_properties.items():
            if name != "id" and included_ids is not None:
                if extract_field_ids_from_list([name]) and not (
                    set(extract_field_ids_from_list([name])) & included_ids
                ):
                    continue
            row_properties[name] = {
                **value,
                "sortable": False,
                "filterable": False,
                "searchable": False,
            }

        properties = {
            "id": {
                "type": "number",
                "title": "Id",
                "sortable": False,
                "filterable": False,
                "searchable": False,
            },
            "row": {
                "type": "object",
                "title": "Row",
                "properties": row_properties,
                "sortable": False,
                "filterable": False,
                "searchable": False,
            },
            "score": {
                "type": "number",
                "title": "Score",
                "sortable": False,
                "filterable": False,
                "searchable": False,
            },
            "similarity": {
                "type": "number",
                "title": "Similarity",
                "sortable": False,
                "filterable": False,
                "searchable": False,
            },
            "matched_field": {
                "type": "string",
                "title": "Matched field",
                "sortable": False,
                "filterable": False,
                "searchable": False,
            },
        }
        if allowed_fields is not None:
            allowed = set(allowed_fields)
            properties = {
                name: value
                for name, value in properties.items()
                if name in allowed or name == "row"
            }
        return self.get_schema_for_return_type(service, properties)

    # Dispatch

    def _get_fields_to_load(
        self,
        service: LocalBaserowSemanticSearch,
        dispatch_context: DispatchContext,
    ) -> Optional[list[int]]:
        """
        :return: The ids of the fields that are loaded, the ones that are returned and
            used by the page, or None for all fields.
        """

        field_ids = None
        if not service.include_all_fields:
            field_ids = [field.id for field in service.included_fields.all()]
        used_names = self.get_used_field_names(service, dispatch_context)
        if isinstance(used_names, list):
            used_ids = extract_field_ids_from_list(used_names)
            field_ids = (
                used_ids
                if field_ids is None
                else [field_id for field_id in field_ids if field_id in used_ids]
            )
        return field_ids

    def dispatch_data(
        self,
        service: LocalBaserowSemanticSearch,
        resolved_values: Dict[str, Any],
        dispatch_context: DispatchContext,
    ) -> Dict[str, Any]:
        if not vector_search_available():
            raise SemanticSearchNotAvailable()

        offset, count = dispatch_context.range(service)
        max_results = self._get_max_results(service)
        if count is None:
            count = self.get_default_result_limit(service)
        count = min(count, max(max_results - offset, 0))

        query = (resolved_values.get("search_query") or "").strip()
        fields = self._get_searchable_fields(service)
        table = service.table
        model = self.get_table_model(service)
        loaded_field_ids = self._get_fields_to_load(service, dispatch_context)

        empty = {
            "matches": [],
            "rows": {},
            "has_next_page": False,
            "baserow_table_model": model,
            "field_names": {},
            "loaded_field_ids": loaded_field_ids,
        }
        if not query or count == 0:
            return empty

        queryset = self.build_queryset(service, table, dispatch_context, model=model)
        if (
            dispatch_context.only_record_id is not None
            and dispatch_context.is_adhoc_refinable(service)
        ):
            queryset = queryset.filter(id=dispatch_context.only_record_id)

        try:
            # Always up to the maximum and sliced afterwards, so that pages never
            # overlap.
            matches = SemanticSearchHandler.search(
                fields,
                query,
                queryset,
                limit=max_results,
                min_similarity=service.min_similarity,
            )
        except EmbeddingsServiceError as exc:
            raise UnexpectedDispatchException(str(exc)) from exc

        page = matches[offset : offset + count]
        rows = {
            row.id: row
            for row in queryset.filter(id__in=[match.row_id for match in page])
        }
        return {
            "matches": [match for match in page if match.row_id in rows],
            "rows": rows,
            "has_next_page": len(matches) > offset + count,
            "baserow_table_model": model,
            "field_names": {field.id: field.name for field in fields},
            "loaded_field_ids": loaded_field_ids,
        }

    def dispatch_transform(self, dispatch_data: Dict[str, Any]) -> DispatchResult:
        model = dispatch_data["baserow_table_model"]
        serializer = get_row_serializer_class(
            model,
            RowSerializer,
            is_response=True,
            field_ids=dispatch_data["loaded_field_ids"],
            user_field_names=True,
        )
        mapping = {
            field_object["field"].name: field_object
            for field_object in (model.get_field_objects() if model else [])
        }

        results = []
        for match in dispatch_data["matches"]:
            row = dict(serializer(dispatch_data["rows"][match.row_id]).data)
            row.pop("order", None)
            results.append(
                {
                    "id": match.row_id,
                    "row": self._prepare_one_row(mapping, row),
                    "score": match.relevance,
                    "similarity": match.similarity,
                    "matched_field": dispatch_data["field_names"].get(match.field_id),
                }
            )
        return DispatchResult(
            data={"results": results, "has_next_page": dispatch_data["has_next_page"]}
        )
