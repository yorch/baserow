from django.db import transaction
from django.dispatch import receiver

from baserow.contrib.database.ws.fields.signals import RealtimeFieldMessages
from baserow.core.ai_provider.signals import ai_provider_updated
from baserow.ws.registries import page_registry

from .models import AIField


@receiver(ai_provider_updated)
def refresh_ai_fields_after_provider_update(
    sender,
    workspace=None,
    provider_type=None,
    model_availability_updated=False,
    model_identifiers=None,
    **kwargs,
):
    """
    The `error` of an AI field tells whether its model is available, so when that
    changes the fields are sent to the clients again.
    """

    if not model_availability_updated or workspace is None or provider_type is None:
        return

    fields = AIField.objects.filter(
        table__database__workspace=workspace,
        ai_generative_ai_type=provider_type,
    ).select_related("table__database__workspace")
    if model_identifiers is not None:
        fields = fields.filter(ai_generative_ai_model__in=model_identifiers)

    table_page_type = page_registry.get("table")
    for field in fields:
        transaction.on_commit(
            lambda field=field: table_page_type.broadcast(
                RealtimeFieldMessages.field_updated(field, []),
                None,
                table_id=field.table_id,
            )
        )
