from rest_framework import serializers

from baserow.contrib.integrations.core.constants import PERIODIC_INTERVAL_CHOICES
from baserow.contrib.workspace_automation.models import (
    AutomaticSnapshotLastRun,
    AutomaticSnapshotSchedule,
)
from baserow.contrib.workspace_automation.snapshots.constants import (
    BULK_ACTIONS,
    MAX_BULK_APPLICATIONS,
    SCHEDULE_STATES,
)

INTERVALS = [choice[0] for choice in PERIODIC_INTERVAL_CHOICES]


class AutomaticSnapshotScheduleSerializer(serializers.ModelSerializer):
    application_id = serializers.IntegerField(allow_null=True, read_only=True)

    class Meta:
        model = AutomaticSnapshotSchedule
        fields = (
            "id",
            "application_id",
            "enabled",
            "interval",
            "timezone",
            "minute",
            "hour",
            "day_of_week",
            "day_of_month",
            "next_run_at",
            "paused_reason",
        )
        read_only_fields = fields


class AutomaticSnapshotScheduleCreateSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    interval = serializers.ChoiceField(choices=INTERVALS)
    timezone = serializers.CharField(required=False, max_length=255)
    minute = serializers.IntegerField(required=False, min_value=-1, max_value=32767)
    hour = serializers.IntegerField(required=False, min_value=-1, max_value=32767)
    day_of_week = serializers.IntegerField(
        required=False, min_value=-1, max_value=32767
    )
    day_of_month = serializers.IntegerField(
        required=False, min_value=-1, max_value=32767
    )


class AutomaticSnapshotScheduleUpdateSerializer(
    AutomaticSnapshotScheduleCreateSerializer
):
    interval = serializers.ChoiceField(choices=INTERVALS, required=False)


class AutomaticSnapshotLastRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutomaticSnapshotLastRun
        fields = ("finished_at", "error")
        read_only_fields = fields


class AutomaticSnapshotOverviewSerializer(serializers.Serializer):
    last_run = AutomaticSnapshotLastRunSerializer(allow_null=True)
    state = serializers.ChoiceField(choices=SCHEDULE_STATES)
    schedule = AutomaticSnapshotScheduleSerializer(allow_null=True)
    workspace_default = AutomaticSnapshotScheduleSerializer(allow_null=True)
    min_interval_minutes = serializers.IntegerField()


class AutomaticSnapshotWorkspaceSchedulesSerializer(serializers.Serializer):
    workspace_default = AutomaticSnapshotScheduleSerializer(allow_null=True)
    application_schedules = AutomaticSnapshotScheduleSerializer(many=True)
    min_interval_minutes = serializers.IntegerField()


class AutomaticSnapshotBulkSerializer(serializers.Serializer):
    application_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        max_length=MAX_BULK_APPLICATIONS,
    )
    action = serializers.ChoiceField(choices=BULK_ACTIONS)
    schedule = AutomaticSnapshotScheduleCreateSerializer(required=False)

    def validate(self, attrs):
        if attrs["action"] == "apply" and "schedule" not in attrs:
            raise serializers.ValidationError(
                {"schedule": "The schedule is required to apply it."}
            )
        return attrs
