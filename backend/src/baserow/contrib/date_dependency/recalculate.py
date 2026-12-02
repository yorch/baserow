from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import DurationField, ExpressionWrapper, F, Q

from baserow.contrib.database.field_rules.handlers import FieldRuleHandler
from baserow.contrib.database.rows.signals import before_rows_update, rows_updated
from baserow.contrib.database.search.handler import SearchHandler
from baserow.contrib.database.table.signals import table_updated

from .models import DateDependency


def recalculate_table(rule: DateDependency):
    """
    Recalculates the duration of every row of the table of the rule that has a start
    and end date, but a duration that doesn't match. Rows that stay invalid are
    flagged. The start and end dates are never moved.

    :return: the number of rows with a changed duration.
    """

    if not (rule.is_active and rule.is_valid):
        return 0
    if not (rule.start_date_field_id and rule.end_date_field_id):
        return 0
    if not rule.duration_field_id:
        return 0

    table = rule.table
    model = table.get_model()
    start = f"field_{rule.start_date_field_id}"
    end = f"field_{rule.end_date_field_id}"
    duration = f"field_{rule.duration_field_id}"
    one_day = timedelta(days=1)

    expected = ExpressionWrapper(
        F(end) - F(start) + one_day, output_field=DurationField()
    )
    mismatch = (
        Q(**{f"{start}__isnull": False, f"{end}__isnull": False})
        & Q(**{f"{end}__gte": F(start)})
        & (Q(**{f"{duration}__isnull": True}) | ~Q(**{duration: expected}))
    )

    duration_field = model._field_objects[rule.duration_field_id]["field"]
    notify_rows = False

    with transaction.atomic():
        changed_ids = list(model.objects.filter(mismatch).values_list("id", flat=True))
        before_return = []
        if changed_ids:
            notify_rows = len(changed_ids) <= settings.FIELD_RULE_ROWS_LIMIT
            if notify_rows:
                rows_before = list(
                    model.objects.filter(id__in=changed_ids).enhance_by_fields()
                )
                before_return = before_rows_update.send(
                    None,
                    rows=rows_before,
                    user=None,
                    table=table,
                    model=model,
                    updated_field_ids=[duration_field.id],
                    serialize_only_updated_fields=True,
                    updated_rows_values=None,
                )
            model.objects.filter(id__in=changed_ids).update(**{duration: expected})

        FieldRuleHandler(table).validate_rows_for_rule(rule)

    if not changed_ids:
        return 0

    if notify_rows:
        rows = list(model.objects.filter(id__in=changed_ids).enhance_by_fields())
        rows_updated.send(
            None,
            rows=rows,
            user=None,
            table=table,
            model=model,
            before_return=before_return,
            updated_field_ids=[duration_field.id],
            serialize_only_updated_fields=True,
            send_realtime_update=True,
            send_webhook_events=True,
            fields=[duration_field],
            dependant_fields=[],
        )
    else:
        table_updated.send(None, table=table, user=None, force_table_refresh=True)

    SearchHandler.schedule_update_search_data(table, fields=[duration_field])
    return len(changed_ids)
