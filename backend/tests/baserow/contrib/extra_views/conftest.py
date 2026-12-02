import pytest

from baserow.contrib.extra_views.models import (
    CalendarView,
    CalendarViewFieldOptions,
    KanbanView,
    KanbanViewFieldOptions,
    TimelineView,
    TimelineViewFieldOptions,
)


class ExtraViewFixtures:
    """Small factory helpers to create the views of this app in the tests."""

    def __init__(self, data_fixture):
        self.data_fixture = data_fixture

    def _create(self, model, options_model, view_field, create_options, **kwargs):
        if "table" not in kwargs:
            kwargs["table"] = self.data_fixture.create_database_table(
                user=kwargs.pop("user", None)
            )
        kwargs.setdefault("name", self.data_fixture.fake.name())
        kwargs.setdefault("order", 0)
        kwargs.pop("user", None)
        view = model.objects.create(**kwargs)
        if create_options:
            for field in view.table.field_set.all():
                options_model.objects.update_or_create(
                    **{view_field: view, "field": field}, defaults={"hidden": False}
                )
        return view

    def create_kanban_view(self, create_options=True, **kwargs):
        return self._create(
            KanbanView, KanbanViewFieldOptions, "kanban_view", create_options, **kwargs
        )

    def create_calendar_view(self, create_options=True, **kwargs):
        return self._create(
            CalendarView,
            CalendarViewFieldOptions,
            "calendar_view",
            create_options,
            **kwargs,
        )

    def create_timeline_view(self, create_options=True, **kwargs):
        return self._create(
            TimelineView,
            TimelineViewFieldOptions,
            "timeline_view",
            create_options,
            **kwargs,
        )


@pytest.fixture
def extra(data_fixture):
    return ExtraViewFixtures(data_fixture)
