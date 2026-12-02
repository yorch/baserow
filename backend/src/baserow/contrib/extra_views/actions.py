import dataclasses

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.contrib.database.action.scopes import ViewActionScopeType
from baserow.contrib.database.views.actions import VIEW_ACTION_CONTEXT
from baserow.contrib.database.views.handler import ViewHandler
from baserow.core.action.models import Action
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionTypeDescription,
    UndoableActionType,
)

from .models import CalendarView


class RotateCalendarIcalSlugActionType(UndoableActionType):
    type = "rotate_calendar_ical_view_slug"
    description = ActionTypeDescription(
        _("Calendar View ICal feed slug URL updated"),
        _("View changed public ICal feed slug URL"),
        VIEW_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        view_id: int
        view_name: str
        table_id: int
        table_name: str
        database_id: int
        database_name: str
        slug: str
        original_slug: str

    @classmethod
    def do(cls, user: AbstractUser, view: CalendarView) -> CalendarView:
        """
        Replaces the slug of the iCal feed with a new random one. Undoing restores the
        original slug, redoing sets the new one again.
        """

        original_slug = view.ical_slug

        ViewHandler().rotate_view_slug(user, view, "ical_slug")

        cls.register_action(
            user=user,
            params=cls.Params(
                view.id,
                view.name,
                view.table.id,
                view.table.name,
                view.table.database.id,
                view.table.database.name,
                view.ical_slug,
                original_slug,
            ),
            scope=cls.scope(view.id),
            workspace=view.table.database.workspace,
        )
        return view

    @classmethod
    def scope(cls, view_id: int) -> ActionScopeStr:
        return ViewActionScopeType.value(view_id)

    @classmethod
    def undo(cls, user: AbstractUser, params: Params, action_to_undo: Action):
        handler = ViewHandler()
        view = handler.get_view_for_update(user, params.view_id).specific
        handler.update_view_slug(user, view, params.original_slug, "ical_slug")

    @classmethod
    def redo(cls, user: AbstractUser, params: Params, action_to_redo: Action):
        handler = ViewHandler()
        view = handler.get_view_for_update(user, params.view_id).specific
        handler.update_view_slug(user, view, params.slug, "ical_slug")
