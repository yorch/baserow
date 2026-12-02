from rest_framework import serializers

from baserow.contrib.extra_views.models import (
    CalendarViewFieldOptions,
    KanbanViewFieldOptions,
    TimelineViewFieldOptions,
)


class KanbanViewFieldOptionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = KanbanViewFieldOptions
        fields = ("hidden", "order")


class CalendarViewFieldOptionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CalendarViewFieldOptions
        fields = ("hidden", "order")


class TimelineViewFieldOptionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimelineViewFieldOptions
        fields = ("hidden", "order")
