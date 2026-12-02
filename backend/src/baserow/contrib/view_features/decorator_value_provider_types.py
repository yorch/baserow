import copy
import logging
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import ViewDecoration
from baserow.contrib.database.views.registries import (
    DecoratorValueProviderType,
    view_filter_type_registry,
)

from .decorator_types import BackgroundColorDecoratorType, LeftBorderColorDecoratorType
from .serializers import (
    ConditionalColorValueProviderConfColorsSerializer,
    SelectColorValueProviderConfSerializer,
)

logger = logging.getLogger(__name__)


def _table_decorations(table_id: int, value_provider_type: str):
    return ViewDecoration.objects.filter(
        view__table_id=table_id, value_provider_type=value_provider_type
    )


def _update_conf(decoration: ViewDecoration, conf: Dict[str, Any]):
    ViewHandler().update_decoration(decoration, value_provider_conf=conf)


class SingleSelectColorValueProviderType(DecoratorValueProviderType):
    """
    Colors a row with the color of the select option that the row has in a single
    select field.
    """

    type = "single_select_color"
    value_provider_conf_serializer_class = SelectColorValueProviderConfSerializer
    compatible_decorator_types = [
        LeftBorderColorDecoratorType.type,
        BackgroundColorDecoratorType.type,
    ]

    def set_import_serialized_value(self, value, id_mapping, fields_by_id=None):
        value = copy.deepcopy(value)
        conf = value.get("value_provider_conf") or {}
        field_id = conf.get("field_id")
        if field_id is not None:
            conf["field_id"] = id_mapping.get("database_fields", {}).get(field_id)
        value["value_provider_conf"] = conf
        return value

    def _unset_field(self, decorations, field_ids):
        for decoration in decorations:
            conf = decoration.value_provider_conf or {}
            if conf.get("field_id") in field_ids:
                _update_conf(decoration, {**conf, "field_id": None})

    def after_field_delete(self, deleted_field: Field):
        self._unset_field(
            _table_decorations(deleted_field.table_id, self.type), {deleted_field.id}
        )

    def after_fields_type_change(self, fields: List[Field]):
        no_longer_single_select = {
            field.id
            for field in fields
            if field_type_registry.get_by_model(field.specific_class).type
            != "single_select"
        }
        if not no_longer_single_select:
            return

        table_ids = {field.table_id for field in fields}
        for table_id in table_ids:
            self._unset_field(
                _table_decorations(table_id, self.type), no_longer_single_select
            )


class ConditionalColorValueProviderType(DecoratorValueProviderType):
    """
    Colors a row with the first color of an ordered list for which the row matches
    the conditions.
    """

    type = "conditional_color"
    value_provider_conf_serializer_class = (
        ConditionalColorValueProviderConfColorsSerializer
    )
    compatible_decorator_types = [
        LeftBorderColorDecoratorType.type,
        BackgroundColorDecoratorType.type,
    ]

    def set_import_serialized_value(self, value, id_mapping, fields_by_id=None):
        value = copy.deepcopy(value)
        conf = value.get("value_provider_conf") or {}
        field_mapping = id_mapping.get("database_fields", {})
        fields_by_id = fields_by_id or {}

        colors = []
        for color in conf.get("colors", []):
            # Templates don't contain the id of the colors.
            color.setdefault("id", str(uuid4()))

            filters = []
            for view_filter in color.get("filters", []):
                old_field_id = view_filter.get("field")
                new_field_id = field_mapping.get(old_field_id)
                if old_field_id is not None and new_field_id is None:
                    # The field isn't part of the import, so the filter can't work.
                    continue
                try:
                    if new_field_id is not None and view_filter.get("type"):
                        filter_type = view_filter_type_registry.get(view_filter["type"])
                        view_filter["value"] = filter_type.set_import_serialized_value(
                            view_filter.get("value"),
                            id_mapping,
                            fields_by_id.get(new_field_id),
                        )
                except Exception:
                    logger.warning(
                        "Dropping the conditional color filter %s because its value "
                        "couldn't be imported.",
                        view_filter.get("id"),
                        exc_info=True,
                    )
                    continue
                view_filter["field"] = new_field_id
                filters.append(view_filter)
            color["filters"] = filters
            colors.append(color)

        value["value_provider_conf"] = {**conf, "colors": colors}
        return value

    @staticmethod
    def _remove_filters(
        conf: Dict[str, Any], should_remove: Callable[[Dict[str, Any]], bool]
    ) -> Optional[Dict[str, Any]]:
        """
        Removes the filters of every color for which the callable returns True, and
        the filter groups that are left without any filter. Nothing is changed in
        the given configuration.

        :return: The new configuration, or None if no filter has been removed.
        """

        new_conf = copy.deepcopy(conf)
        modified = False

        for color in new_conf.get("colors", []):
            filters = color.get("filters", [])
            remaining = [f for f in filters if not should_remove(f)]
            if len(remaining) == len(filters):
                continue

            modified = True
            color["filters"] = remaining

            groups = color.get("filter_groups") or []
            groups_by_id = {group["id"]: group for group in groups}
            # The groups that still contain a filter are kept, together with the
            # groups they are nested in.
            used_group_ids = set()
            for remaining_filter in remaining:
                group_id = remaining_filter.get("group")
                while group_id is not None and group_id not in used_group_ids:
                    used_group_ids.add(group_id)
                    group_id = groups_by_id.get(group_id, {}).get("parent_group")
            color["filter_groups"] = [g for g in groups if g["id"] in used_group_ids]

        return new_conf if modified else None

    def _remove_filters_of_decorations(self, table_id: int, should_remove):
        for decoration in _table_decorations(table_id, self.type):
            new_conf = self._remove_filters(
                decoration.value_provider_conf or {}, should_remove
            )
            if new_conf is not None:
                _update_conf(decoration, new_conf)

    def after_field_delete(self, deleted_field: Field):
        self._remove_filters_of_decorations(
            deleted_field.table_id, lambda f: f.get("field") == deleted_field.id
        )

    def after_fields_type_change(self, fields: List[Field]):
        fields_by_id = {field.id: field for field in fields}

        def is_incompatible(view_filter: Dict[str, Any]) -> bool:
            field = fields_by_id.get(view_filter.get("field"))
            if field is None or not view_filter.get("type"):
                return False
            try:
                filter_type = view_filter_type_registry.get(view_filter["type"])
            except view_filter_type_registry.does_not_exist_exception_class:
                return True
            return not filter_type.field_is_compatible(field)

        for table_id in {field.table_id for field in fields}:
            self._remove_filters_of_decorations(table_id, is_incompatible)
