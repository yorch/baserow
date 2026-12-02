from rest_framework import serializers

from ..constants import (
    DATA_SYNC_INTERVAL_DAILY,
    DATA_SYNC_INTERVAL_HOURLY,
    DATA_SYNC_INTERVAL_MANUAL,
)


class PeriodicDataSyncIntervalSerializer(serializers.Serializer):
    interval = serializers.ChoiceField(
        choices=[
            DATA_SYNC_INTERVAL_MANUAL,
            DATA_SYNC_INTERVAL_DAILY,
            DATA_SYNC_INTERVAL_HOURLY,
        ],
        help_text="The interval at which the data sync is synced automatically.",
    )
    when = serializers.TimeField(
        required=False,
        allow_null=True,
        default=None,
        help_text="The UTC time of the day (daily) or the minute and second of the "
        "hour (hourly) at which the data sync is synced. Optional for `MANUAL`.",
    )
    automatically_deactivated = serializers.BooleanField(
        read_only=True,
        help_text="Indicates whether the periodic sync was deactivated because it "
        "failed too many times consecutively. Saving the interval activates it again.",
    )
