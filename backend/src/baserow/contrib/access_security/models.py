from django.conf import settings
from django.db import models

from baserow.contrib.database.fields.models import Field
from baserow.core.jobs.models import Job
from baserow.core.mixins import CreatedAndUpdatedOnMixin

from .audit_log.constants import ACTOR_TYPE_DEFAULT, COMMAND_TYPE_CHOICES
from .field_permissions.constants import ROLE_CHOICES

User = settings.AUTH_USER_MODEL


class FieldPermissions(CreatedAndUpdatedOnMixin, models.Model):
    """
    Restricts who can write the values of a field. Only restricted fields have a row,
    a field without one can be written by everybody who can edit the table.
    """

    field = models.OneToOneField(
        Field, on_delete=models.CASCADE, related_name="permission"
    )
    role = models.TextField(choices=ROLE_CHOICES)
    allow_in_forms = models.BooleanField(
        default=False,
        help_text="Whether visitors of a form can fill in the field.",
    )


class FieldPermissionsSubject(models.Model):
    """
    A person selected by a field with the custom role. The selection alone doesn't
    grant anything, the subject must also be allowed to edit the table.
    """

    field = models.ForeignKey(
        Field, on_delete=models.CASCADE, related_name="permission_subjects"
    )
    subject_type = models.CharField(max_length=64)
    subject_id = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["field", "subject_type", "subject_id"],
                name="access_security_unique_field_subject",
            )
        ]
        indexes = [models.Index(fields=["subject_type", "subject_id"])]


class AuditLogEntry(CreatedAndUpdatedOnMixin, models.Model):
    """
    One immutable record of an action. The workspace isn't a foreign key, so the
    entries outlive it, and the actor and descriptions are snapshots.
    """

    actor_id = models.PositiveIntegerField(null=True, blank=True)
    actor_type = models.CharField(
        max_length=255, default=ACTOR_TYPE_DEFAULT, db_default=ACTOR_TYPE_DEFAULT
    )
    actor_user_type = models.CharField(max_length=8, null=True, blank=True)
    actor_name = models.CharField(max_length=254, null=True, blank=True)
    workspace_id = models.PositiveIntegerField(null=True, blank=True)
    workspace_name = models.CharField(max_length=165, null=True, blank=True)
    action_uuid = models.CharField(max_length=36, null=True, blank=True)
    action_type = models.TextField()
    action_timestamp = models.DateTimeField()
    action_params = models.JSONField(null=True, blank=True)
    action_command_type = models.CharField(
        max_length=5, choices=COMMAND_TYPE_CHOICES, default="DO", db_default="DO"
    )
    original_action_short_descr = models.TextField(null=True, blank=True)
    original_action_long_descr = models.TextField(null=True, blank=True)
    original_action_context_descr = models.TextField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-action_timestamp"]
        indexes = [
            models.Index(fields=["-action_timestamp"], name="audit_ts_idx"),
            models.Index(
                fields=["actor_id", "-action_timestamp"], name="audit_actor_idx"
            ),
            models.Index(
                fields=["workspace_id", "-action_timestamp"], name="audit_ws_idx"
            ),
            models.Index(
                fields=["action_type", "-action_timestamp"], name="audit_type_idx"
            ),
            models.Index(
                fields=["actor_type", "actor_id", "-action_timestamp"],
                name="audit_actor_type_idx",
            ),
        ]


class AuditLogExportJob(Job):
    export_charset = models.CharField(max_length=32, default="utf-8")
    csv_column_separator = models.CharField(max_length=32, default=",")
    csv_first_row_header = models.BooleanField(default=True)
    filter_actor_id = models.PositiveIntegerField(null=True, blank=True)
    filter_actor_type = models.CharField(max_length=255, null=True, blank=True)
    filter_workspace_id = models.PositiveIntegerField(null=True, blank=True)
    filter_action_type = models.TextField(null=True, blank=True)
    filter_from_timestamp = models.DateTimeField(null=True, blank=True)
    filter_to_timestamp = models.DateTimeField(null=True, blank=True)
    exclude_columns = models.TextField(blank=True, default="")
    exported_file_name = models.TextField(null=True, blank=True)

    @property
    def workspace_id(self):
        """
        The workspace the exported file is served in. Staff exports span the
        instance, so their file isn't tied to a workspace.
        """

        if self.user.is_staff:
            return None
        return self.filter_workspace_id

    @property
    def url(self):
        from baserow.contrib.database.export.handler import ExportHandler
        from baserow.core.context import (
            clear_current_workspace_id,
            set_current_workspace_id,
        )
        from baserow.core.storage import get_default_storage

        if not self.exported_file_name:
            return None
        set_current_workspace_id(self.workspace_id)
        try:
            return get_default_storage().url(
                ExportHandler.export_file_path(self.exported_file_name)
            )
        finally:
            clear_current_workspace_id()
