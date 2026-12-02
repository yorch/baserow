from django.db import models

from django_cte import CTEManager

from baserow.contrib.automation.nodes.models import AutomationActionNode
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.search.models import AbstractPendingSearchDataUpdate
from baserow.contrib.integrations.local_baserow.models import (
    LocalBaserowFilterableServiceMixin,
    LocalBaserowViewService,
)
from baserow.core.formula.field import FormulaField


class SemanticSearchField(models.Model):
    """
    Marks a field as indexed for semantic search. The existence of the row means
    that semantic search is enabled for the field.
    """

    class Status(models.TextChoices):
        INDEXING = "indexing", "Indexing"
        READY = "ready", "Ready"
        ERROR = "error", "Error"
        # A field it depends on changed so that its value isn't text anymore. The
        # setting is kept, but the vectors are deleted until it's text again.
        INCOMPATIBLE = "incompatible", "Incompatible"

    field = models.OneToOneField(
        Field,
        on_delete=models.CASCADE,
        related_name="semantic_search",
        help_text="The field of which the values are indexed.",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.INDEXING,
        db_default=Status.INDEXING,
        help_text="Whether the values of the field are indexed.",
    )


class SemanticSearchPendingUpdateManager(CTEManager):
    def get_queryset(self):
        """
        Hides the entries that mark vectors for deletion, which are not updates.
        """

        return super().get_queryset().filter(deletion_workspace_id=None)


class SemanticSearchPendingUpdate(AbstractPendingSearchDataUpdate):
    """
    The queue of the cells of which the vectors must be updated, and the marks of
    the vectors that must be deleted.
    """

    copy_vectors_from_field_id = models.PositiveIntegerField(
        null=True,
        help_text="The field of which the vectors are copied before the rows are "
        "indexed, used by a duplicate of a field.",
    )
    processed_until_row_id = models.PositiveIntegerField(
        null=True,
        help_text="The rows up to this id were indexed by an update of all rows, "
        "so that it continues after it in the next run.",
    )
    deletion_workspace_id = models.IntegerField(
        null=True,
        help_text="The workspace of the vectors of the field and row that must be "
        "deleted. An entry with a value isn't an update.",
    )

    objects = SemanticSearchPendingUpdateManager()
    objects_and_trash = CTEManager()

    class Meta(AbstractPendingSearchDataUpdate.Meta):
        indexes = [
            models.Index(
                fields=["deletion_workspace_id", "field_id", "row_id"],
                name="semanticsearchdeletion_idx",
                condition=models.Q(deletion_workspace_id__isnull=False),
            ),
        ]


class LocalBaserowSemanticSearch(
    LocalBaserowViewService, LocalBaserowFilterableServiceMixin
):
    """
    The configuration of the service that finds the rows of a table that best match
    the meaning of a search query.
    """

    search_all_fields = models.BooleanField(
        default=True,
        db_default=True,
        help_text="Whether no fields to search in were chosen, so that every field "
        "with semantic search is searched.",
    )
    search_fields = models.ManyToManyField(
        Field,
        related_name="+",
        help_text="The fields to search in, when they were chosen.",
    )
    include_all_fields = models.BooleanField(
        default=True,
        db_default=True,
        help_text="Whether no fields to return were chosen, so that every field is "
        "returned.",
    )
    included_fields = models.ManyToManyField(
        Field,
        related_name="+",
        help_text="The fields that are returned, when they were chosen.",
    )
    search_query = FormulaField(
        help_text="The text of which the meaning is searched.",
    )
    max_results = models.PositiveSmallIntegerField(
        default=10,
        db_default=10,
        help_text="The most rows that are returned.",
    )
    min_similarity = models.FloatField(
        null=True,
        blank=True,
        default=None,
        help_text="Rows that are less similar than this, between 0 and 1, are left "
        "out.",
    )

    @property
    def search_field_ids(self) -> list[int]:
        """The ids of the chosen fields to search in that aren't trashed."""

        return sorted(field.id for field in self.search_fields.all())

    @property
    def included_field_ids(self) -> list[int]:
        """The ids of the chosen fields to return that aren't trashed."""

        return sorted(field.id for field in self.included_fields.all())


class LocalBaserowSemanticSearchActionNode(AutomationActionNode): ...
