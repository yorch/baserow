from django.apps import AppConfig


class ExtraViewsConfig(AppConfig):
    name = "baserow.contrib.extra_views"
    label = "extra_views"

    def ready(self):
        from baserow.contrib.database.views.registries import view_type_registry
        from baserow.core.action.registries import action_type_registry

        from .actions import RotateCalendarIcalSlugActionType
        from .view_types import CalendarViewType, KanbanViewType, TimelineViewType

        view_type_registry.register(KanbanViewType())
        view_type_registry.register(CalendarViewType())
        view_type_registry.register(TimelineViewType())

        action_type_registry.register(RotateCalendarIcalSlugActionType())
