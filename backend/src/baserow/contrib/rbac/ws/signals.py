from django.db import transaction
from django.dispatch import receiver

from baserow.contrib.database.api.fields.serializers import FieldSerializer
from baserow.contrib.database.api.formula.serializers import (
    get_formula_select_options,
)
from baserow.contrib.database.api.views.serializers import ViewSerializer
from baserow.contrib.database.fields import signals as field_signals
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.views import signals as view_signals
from baserow.contrib.database.views.models import View
from baserow.contrib.database.views.registries import (
    view_type_registry,
)
from baserow.contrib.rbac.constants import RESTRICTED_VIEW_OWNERSHIP_TYPE
from baserow.core.db import specific_iterator
from baserow.ws.registries import page_registry


def _is_restricted(view) -> bool:
    return view is not None and view.ownership_type == RESTRICTED_VIEW_OWNERSHIP_TYPE


def _broadcast_restricted(view, payload, ignore_web_socket_id=None):
    restricted_page = page_registry.get("restricted_view")
    transaction.on_commit(
        lambda: restricted_page.broadcast(
            payload,
            ignore_web_socket_id,
            restricted_view_id=view.id,
            table_id=view.table_id,
        )
    )


def _serialize_restricted_view_info(view: View):
    view = view.specific
    view_type = view_type_registry.get_by_model(view.specific_class)
    hidden_field_ids = view_type.get_hidden_fields(view)

    view_serialized = view_type_registry.get_serializer(
        view,
        ViewSerializer,
        filters=False,
        sortings=True,
        decorations=False,
        group_bys=True,
        default_row_values=False,
    ).data
    for name, field_id_name in (("sortings", "field"), ("group_bys", "field")):
        if name in view_serialized:
            view_serialized[name] = [
                item
                for item in view_serialized[name]
                if item.get(field_id_name) not in hidden_field_ids
            ]

    fields = list(
        specific_iterator(
            Field.objects.filter(table=view.table, trashed=False)
            .exclude(id__in=hidden_field_ids)
            .select_related("content_type"),
            per_content_type_queryset_hook=(
                lambda field, queryset: field_type_registry.get_by_model(
                    field
                ).enhance_field_queryset_for_serialization(queryset, field)
            ),
        )
    )
    context = {"formula_select_options": get_formula_select_options(fields)}
    serialized_fields = [
        field_type_registry.get_serializer(field, FieldSerializer, context).data
        for field in fields
    ]
    return {
        "type": "force_view_refresh",
        "view_id": view.id,
        "view": view_serialized,
        "fields": serialized_fields,
    }


def _broadcast_restricted_view_refresh(view, ignore_web_socket_id=None):
    if not _is_restricted(view):
        return
    payload = _serialize_restricted_view_info(view)
    _broadcast_restricted(view, payload, ignore_web_socket_id)


def _broadcast_restricted_refresh_to_table_views(table, ignore_web_socket_id=None):
    views = View.objects.filter(
        table=table, ownership_type=RESTRICTED_VIEW_OWNERSHIP_TYPE, trashed=False
    )
    for view in views:
        _broadcast_restricted_view_refresh(view, ignore_web_socket_id)


@receiver(view_signals.view_updated)
def restricted_view_updated(sender, view, old_view, user, **kwargs):
    # A restricted view that became restricted is handled by its creation event.
    if _is_restricted(old_view) or _is_restricted(view):
        _broadcast_restricted_view_refresh(view, getattr(user, "web_socket_id", None))


@receiver(view_signals.view_deleted)
def restricted_view_deleted(sender, view_id, view, user, **kwargs):
    if not _is_restricted(view):
        return
    _broadcast_restricted(
        view,
        {
            "type": "view_deleted",
            "table_id": view.table_id,
            "view_id": view_id,
        },
        getattr(user, "web_socket_id", None),
    )


@receiver(view_signals.view_filter_created)
@receiver(view_signals.view_filter_updated)
@receiver(view_signals.view_filter_deleted)
@receiver(view_signals.view_filter_group_created)
@receiver(view_signals.view_filter_group_updated)
@receiver(view_signals.view_filter_group_deleted)
@receiver(view_signals.view_sort_created)
@receiver(view_signals.view_sort_updated)
@receiver(view_signals.view_sort_deleted)
@receiver(view_signals.view_sortings_prioritized)
@receiver(view_signals.view_group_by_created)
@receiver(view_signals.view_group_by_updated)
@receiver(view_signals.view_group_by_deleted)
@receiver(view_signals.view_group_bys_prioritized)
@receiver(view_signals.view_decoration_created)
@receiver(view_signals.view_decoration_updated)
@receiver(view_signals.view_decoration_deleted)
@receiver(view_signals.view_configuration_changed)
@receiver(view_signals.view_field_options_updated)
@receiver(view_signals.view_default_values_changed)
def restricted_view_configuration_changed(sender, **kwargs):
    view = kwargs.get("view")
    if view is None and "view_filter" in kwargs:
        view = kwargs["view_filter"].view
    if view is None and "view_sort" in kwargs:
        view = kwargs["view_sort"].view
    if view is None and "view_group_by" in kwargs:
        view = kwargs["view_group_by"].view
    if view is None and "view_decoration" in kwargs:
        view = kwargs["view_decoration"].view
    if view is None:
        return
    user = kwargs.get("user")
    ignore_web_socket_id = getattr(user, "web_socket_id", None)
    _broadcast_restricted_view_refresh(view, ignore_web_socket_id)


@receiver(field_signals.field_created)
@receiver(field_signals.field_restored)
@receiver(field_signals.field_updated)
@receiver(field_signals.field_deleted)
def restricted_view_fields_changed(sender, **kwargs):
    field = kwargs.get("field")
    if field is None:
        return
    user = kwargs.get("user")
    _broadcast_restricted_refresh_to_table_views(
        field.table, getattr(user, "web_socket_id", None)
    )
