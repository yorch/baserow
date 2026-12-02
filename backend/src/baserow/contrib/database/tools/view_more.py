"""
View tools shared by the clients that act for a user, beyond creating views and
their basic filters and sorts: update, duplicate and share a view, edit single
filters and filter groups, group rows, and set field options like the width.
"""

from typing import Annotated, Any, Literal

from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext as _

from pydantic import BaseModel, ConfigDict, Field

from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.models import Field as BaserowField
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.tools.views import get_view
from baserow.contrib.database.views.actions import (
    CreateViewFilterActionType,
    CreateViewFilterGroupActionType,
    CreateViewGroupByActionType,
    DeleteViewFilterGroupActionType,
    DeleteViewGroupByActionType,
    DuplicateViewActionType,
    RotateViewSlugActionType,
    UpdateViewActionType,
    UpdateViewFieldOptionsActionType,
    UpdateViewFilterActionType,
    UpdateViewFilterGroupActionType,
    UpdateViewGroupByActionType,
)
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import (
    ViewFilter,
    ViewFilterGroup,
    ViewGroupBy,
)
from baserow.contrib.database.views.registries import view_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError


class ViewGroupByItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_id: int = Field(..., description="The ID of the field to group by.")
    order: Literal["ASC", "DESC"] = Field(
        "ASC", description="ASC for A to Z and oldest first, DESC for the reverse."
    )


class FieldOptionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_id: int = Field(..., description="The ID of the field.")
    options: dict[str, Any] = Field(
        ...,
        description="The options to change, like {'width': 250}, {'hidden': true} "
        "or {'order': 2} for a grid view, or {'aggregation_raw_type': "
        "'empty_count'} for its footer. Which options exist depends on the view "
        "type.",
    )


def _public_url(view) -> str | None:
    """The address a publicly shared view is reachable at."""

    if not getattr(view, "public", False):
        return None
    view_type = view_type_registry.get_by_model(view.specific_class)
    if not view_type.can_share:
        return None
    base = settings.PUBLIC_WEB_FRONTEND_URL.rstrip("/")
    path = "form" if view_type.type == "form" else f"public/{view_type.type}"
    return f"{base}/{path}/{view.slug}"


def _describe_view(view) -> dict[str, Any]:
    view = view.specific
    return {
        "id": view.id,
        "name": view.name,
        "type": view_type_registry.get_by_model(view.specific_class).type,
        "public": view.public,
        "filter_type": view.filter_type,
        "filters_disabled": view.filters_disabled,
        "public_url": _public_url(view),
    }


def _workspace_tables(ctx: ToolContext):
    return TableHandler().list_workspace_tables(ctx.user, ctx.workspace)


@tool_execution
def update_view(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view.")],
    name: Annotated[
        str | None, Field(min_length=1, max_length=255, description="The new name.")
    ] = None,
    public: Annotated[
        bool | None,
        Field(
            description="True to share the view with anyone who has its link, false "
            "to stop sharing."
        ),
    ] = None,
    filter_type: Annotated[
        Literal["AND", "OR"] | None,
        Field(description="Whether rows must match all filters (AND) or any (OR)."),
    ] = None,
    filters_disabled: Annotated[
        bool | None, Field(description="True to turn the view's filters off.")
    ] = None,
    rotate_public_link: Annotated[
        bool,
        Field(
            description="True to give the shared view a new link, so the old one "
            "stops working."
        ),
    ] = False,
) -> dict[str, Any]:
    """
    Update a view: rename it, share it publicly or stop sharing it, choose how its
    filters combine, turn the filters off, or rotate its public link. Returns the
    view, with public_url when it is shared. Sharing makes the rows visible to
    anyone with the link.
    """

    view = get_view(ctx, view_id)
    ctx.update_status(_("Updating %(view_name)s...") % {"view_name": view.name})
    changes = {
        key: value
        for key, value in {
            "name": name,
            "public": public,
            "filter_type": filter_type,
            "filters_disabled": filters_disabled,
        }.items()
        if value is not None
    }
    with transaction.atomic():
        specific = view.specific
        if changes:
            specific = UpdateViewActionType.do(ctx.user, specific, **changes)
        if rotate_public_link:
            specific = RotateViewSlugActionType.do(ctx.user, specific)
    return {"updated_view": _describe_view(specific)}


@tool_execution
def duplicate_view(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view to copy.")],
) -> dict[str, Any]:
    """
    Copy a view with its filters, sorts, grouping and field options, right after the
    original. A public view is not shared again. Returns the copy.
    """

    view = get_view(ctx, view_id)
    ctx.update_status(_("Duplicating %(view_name)s...") % {"view_name": view.name})
    with transaction.atomic():
        copy = DuplicateViewActionType.do(ctx.user, view.specific)
    return {"duplicated_view": _describe_view(copy)}


def _get_filter(ctx: ToolContext, filter_id: int) -> ViewFilter:
    return ViewHandler().get_filter(
        ctx.user,
        filter_id,
        base_queryset=ViewFilter.objects.filter(view__table__in=_workspace_tables(ctx)),
    )


def _get_filter_group(ctx: ToolContext, group_id: int) -> ViewFilterGroup:
    return ViewHandler().get_filter_group(
        ctx.user,
        group_id,
        base_queryset=ViewFilterGroup.objects.filter(
            view__table__in=_workspace_tables(ctx)
        ),
    )


def _describe_filter(view_filter: ViewFilter) -> dict[str, Any]:
    return {
        "id": view_filter.id,
        "field_id": view_filter.field_id,
        "type": view_filter.type,
        "value": view_filter.value,
        "group_id": view_filter.group_id,
    }


@tool_execution
def add_view_filter(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view.")],
    field_id: Annotated[int, Field(description="The ID of the field to filter on.")],
    type: Annotated[
        str,
        Field(
            description="The filter type of the UI and REST API, like equal, "
            "not_equal, contains, contains_not, higher_than, lower_than, empty, "
            "not_empty, boolean, single_select_is_any_of, link_row_has or date_is."
        ),
    ],
    value: Annotated[
        str, Field(description="The value, as the REST API takes it. '' for none.")
    ] = "",
    group_id: Annotated[
        int | None,
        Field(description="Put the filter in this filter group, from the view."),
    ] = None,
) -> dict[str, Any]:
    """
    Add one filter to a view with the filter types of the REST API, optionally
    inside a filter group made with create_view_filter_group. For typed values with
    friendly labels use create_view_filters instead.
    """

    view = get_view(ctx, view_id)
    field = FieldHandler().get_field(
        field_id, base_queryset=BaserowField.objects.filter(table=view.table)
    )
    with transaction.atomic():
        view_filter = CreateViewFilterActionType.do(
            ctx.user, view.specific, field, type, value, filter_group_id=group_id
        )
    return {"created_filter": _describe_filter(view_filter)}


@tool_execution
def update_view_filter(
    ctx: ToolContext,
    filter_id: Annotated[
        int, Field(description="The ID of the filter, from list_views.")
    ],
    field_id: Annotated[
        int | None, Field(description="A new field to filter on.")
    ] = None,
    type: Annotated[
        str | None, Field(description="A new filter type, like contains.")
    ] = None,
    value: Annotated[str | None, Field(description="A new value.")] = None,
) -> dict[str, Any]:
    """
    Change a filter of a view: its field, type or value. Only what is passed changes.
    """

    view_filter = _get_filter(ctx, filter_id)
    field = None
    if field_id is not None:
        field = FieldHandler().get_field(
            field_id,
            base_queryset=BaserowField.objects.filter(table=view_filter.view.table),
        )
    with transaction.atomic():
        updated = UpdateViewFilterActionType.do(
            ctx.user, view_filter, field=field, filter_type=type, filter_value=value
        )
    return {"updated_filter": _describe_filter(updated)}


@tool_execution
def create_view_filter_group(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view.")],
    filter_type: Annotated[
        Literal["AND", "OR"],
        Field(
            description="Whether the rows must match all filters of the group or any."
        ),
    ] = "AND",
    parent_group_id: Annotated[
        int | None, Field(description="Nest the group in this filter group.")
    ] = None,
) -> dict[str, Any]:
    """
    Create a filter group in a view, to combine some filters with AND or OR next to
    the others. Add filters to it with add_view_filter and its group_id.
    """

    view = get_view(ctx, view_id)
    with transaction.atomic():
        group = CreateViewFilterGroupActionType.do(
            ctx.user, view.specific, filter_type, parent_group_id
        )
    return {
        "created_filter_group": {
            "id": group.id,
            "filter_type": group.filter_type,
            "parent_group_id": group.parent_group_id,
        }
    }


@tool_execution
def update_view_filter_group(
    ctx: ToolContext,
    group_id: Annotated[int, Field(description="The ID of the filter group.")],
    filter_type: Annotated[
        Literal["AND", "OR"],
        Field(
            description="Whether the rows must match all filters of the group or any."
        ),
    ],
) -> dict[str, Any]:
    """Change whether a filter group matches all of its filters or any of them."""

    group = _get_filter_group(ctx, group_id)
    with transaction.atomic():
        updated = UpdateViewFilterGroupActionType.do(
            ctx.user, group, filter_type=filter_type
        )
    return {
        "updated_filter_group": {"id": updated.id, "filter_type": updated.filter_type}
    }


@tool_execution
def delete_view_filter_group(
    ctx: ToolContext,
    group_id: Annotated[int, Field(description="The ID of the filter group.")],
) -> dict[str, Any]:
    """Delete a filter group of a view with the filters inside it."""

    group = _get_filter_group(ctx, group_id)
    with transaction.atomic():
        DeleteViewFilterGroupActionType.do(ctx.user, group)
    return {"deleted_filter_group_id": group_id}


@tool_execution
def set_view_group_bys(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view.")],
    group_bys: Annotated[
        list[ViewGroupByItem],
        Field(
            max_length=10,
            description="The fields to group by, outermost first. Empty removes the "
            "grouping.",
        ),
    ],
) -> dict[str, Any]:
    """
    Replace how a view groups its rows: the view ends up grouped by exactly this
    list. Only grid views group rows.
    """

    view = get_view(ctx, view_id)
    ids = [item.field_id for item in group_bys]
    if len(set(ids)) != len(ids):
        raise ToolInputError("A view can only be grouped once by the same field.")
    fields = {field.id: field for field in view.table.field_set.all()}
    for field_id in ids:
        if field_id not in fields:
            raise FieldDoesNotExist(f"The field {field_id} isn't in the view's table.")

    result = []
    with transaction.atomic():
        existing = list(
            ViewGroupBy.objects.filter(view=view).order_by("priority", "id")
        )
        keep = 0
        while (
            keep < min(len(existing), len(group_bys))
            and existing[keep].field_id == group_bys[keep].field_id
        ):
            keep += 1
        for group_by in existing[keep:]:
            DeleteViewGroupByActionType.do(ctx.user, group_by)
        for group_by, item in zip(existing[:keep], group_bys):
            if group_by.order != item.order:
                group_by = UpdateViewGroupByActionType.do(
                    ctx.user, group_by, order=item.order
                )
            result.append(
                {
                    "id": group_by.id,
                    "field_id": group_by.field_id,
                    "order": group_by.order,
                }
            )
        for item in group_bys[keep:]:
            group_by = CreateViewGroupByActionType.do(
                ctx.user,
                view.specific,
                fields[item.field_id],
                item.order,
                200,
                "default",
            )
            result.append(
                {
                    "id": group_by.id,
                    "field_id": group_by.field_id,
                    "order": group_by.order,
                }
            )
    return {"group_bys": result}


@tool_execution
def update_view_field_options(
    ctx: ToolContext,
    view_id: Annotated[int, Field(description="The ID of the view.")],
    field_options: Annotated[
        list[FieldOptionChange],
        Field(min_length=1, max_length=200, description="The changes per field."),
    ],
) -> dict[str, Any]:
    """
    Change how a view shows fields: width, order, hidden state and footer
    aggregation for a grid view, or the equivalents of the other view types. Use
    set_field_visibility to only hide or show fields.
    """

    view = get_view(ctx, view_id).specific
    view_type = view_type_registry.get_by_model(view.specific_class)
    allowed = set(view_type.field_options_allowed_fields)
    if not allowed:
        raise ToolInputError("This type of view has no field options.")
    table_field_ids = set(view.table.field_set.values_list("id", flat=True))
    changes = {}
    for change in field_options:
        if change.field_id not in table_field_ids:
            raise FieldDoesNotExist(
                f"The field {change.field_id} isn't in the view's table."
            )
        unknown = sorted(set(change.options) - allowed)
        if unknown:
            raise ToolInputError(
                f"Unknown options {unknown} for this view.",
                hint=f"The options of this view type are: {sorted(allowed)}.",
            )
        changes.setdefault(change.field_id, {}).update(change.options)
    with transaction.atomic():
        UpdateViewFieldOptionsActionType.do(ctx.user, view, changes)
    return {"updated_fields": list(changes)}
