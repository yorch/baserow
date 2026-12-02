from django.dispatch import receiver

from baserow.contrib.database.views.models import View
from baserow.core.signals import user_permanently_deleted

from .models import OWNERSHIP_TYPE_PERSONAL


@receiver(user_permanently_deleted)
def delete_orphaned_personal_views(sender, **kwargs):
    """
    Deletes the personal views whose owner no longer exists. The foreign key to the
    owner is cleared when the user row is deleted, which leaves personal views that
    nobody can ever see again. Trashed personal views are removed as well.
    """

    View.objects_and_trash.filter(
        ownership_type=OWNERSHIP_TYPE_PERSONAL, owned_by__isnull=True
    ).delete()
