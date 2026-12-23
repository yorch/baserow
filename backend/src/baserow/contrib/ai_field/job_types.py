from typing import Any, Dict

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import DEFAULT_DB_ALIAS
from django.utils import timezone

from rest_framework import serializers

from baserow.api.errors import (
    ERROR_GROUP_DOES_NOT_EXIST,
    ERROR_PERMISSION_DENIED,
    ERROR_USER_NOT_IN_GROUP,
)
from baserow.api.generative_ai.errors import (
    ERROR_GENERATIVE_AI_DOES_NOT_EXIST,
    ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE,
)
from baserow.config.db_routers import set_db_alias
from baserow.contrib.database.api.fields.errors import ERROR_FIELD_DOES_NOT_EXIST
from baserow.contrib.database.api.rows.errors import ERROR_ROW_DOES_NOT_EXIST
from baserow.contrib.database.api.views.errors import ERROR_VIEW_DOES_NOT_EXIST
from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.rows.signals import rows_ai_values_generation_error
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.contrib.database.views.handler import ViewHandler
from baserow.core.ai_provider.resolution import (
    clear_ai_provider_state_cache,
    get_ai_provider_state,
)
from baserow.core.exceptions import (
    PermissionException,
    UserNotInWorkspace,
    WorkspaceDoesNotExist,
)
from baserow.core.generative_ai.exceptions import (
    GenerativeAITypeDoesNotExist,
    ModelDoesNotBelongToType,
    get_user_friendly_error_message,
)
from baserow.core.generative_ai.usage import (
    AIUsageLimitExceeded,
    get_ai_usage_plugin_data,
    notify_ai_usage_preparing,
)
from baserow.core.job_types import _empty_transaction_context
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.jobs.models import JobQuerySet
from baserow.core.jobs.registries import JobType

from .api.errors import ERROR_AI_FIELD_PROMPT_INVALID, ERROR_AI_FIELD_READ_ONLY
from .api.serializers import GenerateAIValuesJobFiltersSerializer
from .constants import (
    AI_FIELD_USAGE_FEATURE,
    GENERATE_AI_VALUES_JOB_TYPE,
    GENERATE_AI_VALUES_JOB_USAGE_REFERENCE_TYPE,
)
from .exceptions import (
    AIFieldPromptInvalidError,
    AIFieldProviderError,
    AIFieldReadOnlyError,
)
from .generator import AIValueGenerator
from .handler import AIFieldHandler
from .models import AIField, AIFieldScheduledUpdate, GenerateAIValuesJob
from .permissions import check_can_generate_ai_values
from .validation import get_ai_prompt_error

# How many rows are read from the database at once.
ROWS_CHUNK_SIZE = 50


class GenerateAIValuesPluginDataMixin(serializers.Serializer):
    """
    Adds what the plugins know about the AI usage of the job, like its cost. It's
    loaded once for all the jobs that are serialized together.
    """

    plugin_data = serializers.SerializerMethodField(
        help_text="Additional data about the AI usage of the job, by plugin."
    )

    def get_plugin_data(self, instance: GenerateAIValuesJob) -> dict:
        cache = self.context.setdefault("_ai_field_plugin_data", {})
        if "data" not in cache:
            jobs = self.context.get("jobs") or [instance]
            cache["data"] = get_ai_usage_plugin_data(
                GENERATE_AI_VALUES_JOB_USAGE_REFERENCE_TYPE,
                [job.id for job in jobs],
            )
        return cache["data"].get(str(instance.id), {})


class GenerateAIValuesJobType(JobType):
    type = GENERATE_AI_VALUES_JOB_TYPE
    model_class = GenerateAIValuesJob
    max_count = 3

    api_exceptions_map = {
        UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
        WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
        FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
        RowDoesNotExist: ERROR_ROW_DOES_NOT_EXIST,
        ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
        GenerativeAITypeDoesNotExist: ERROR_GENERATIVE_AI_DOES_NOT_EXIST,
        ModelDoesNotBelongToType: ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE,
        AIFieldPromptInvalidError: ERROR_AI_FIELD_PROMPT_INVALID,
        AIFieldReadOnlyError: ERROR_AI_FIELD_READ_ONLY,
    }
    # The messages of these are meant for the user, the other ones are generic.
    job_exceptions_map = {
        AIUsageLimitExceeded: "{e}",
        AIFieldProviderError: "{e}",
        PermissionException: ERROR_PERMISSION_DENIED[2],
        AIFieldReadOnlyError: ERROR_AI_FIELD_READ_ONLY[2],
        ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST[2],
    }

    request_serializer_field_names = ["field_id", "row_ids", "view_id", "only_empty"]
    request_serializer_field_overrides = {
        "field_id": serializers.IntegerField(
            min_value=1, help_text="The AI field to generate the values of."
        ),
        "row_ids": serializers.ListField(
            child=serializers.IntegerField(min_value=1),
            required=False,
            allow_null=True,
            allow_empty=False,
            max_length=settings.BATCH_ROWS_SIZE_LIMIT,
            help_text="Only these rows get a new value. All the rows when omitted.",
        ),
        "view_id": serializers.IntegerField(
            min_value=1,
            required=False,
            allow_null=True,
            help_text="Only the rows that the view shows get a new value.",
        ),
        "only_empty": serializers.BooleanField(
            required=False,
            default=False,
            help_text="Whether only the empty cells get a new value.",
        ),
    }
    serializer_field_names = [
        "field_id",
        "row_ids",
        "view_id",
        "only_empty",
        "is_auto_update",
        "plugin_data",
    ]
    serializer_field_overrides = {
        "field_id": serializers.IntegerField(read_only=True),
        "is_auto_update": serializers.BooleanField(read_only=True),
    }
    serializer_mixins = [GenerateAIValuesPluginDataMixin]

    def get_filters_serializer(self):
        return GenerateAIValuesJobFiltersSerializer

    # The values are committed row by row, so that the user sees them as they come.
    def transaction_atomic_context(self, job: GenerateAIValuesJob):
        return _empty_transaction_context()

    def _get_running_jobs(self, job: GenerateAIValuesJob) -> JobQuerySet:
        # Only the jobs that generate for a whole field, or a view of it, are limited.
        return (
            super()
            ._get_running_jobs(job)
            .filter(row_ids__isnull=True)
            .exclude(is_auto_update=True)
        )

    def _can_schedule_or_raise(
        self, running_jobs: JobQuerySet, new_job: GenerateAIValuesJob
    ) -> None:
        # The jobs for specific rows and the automatic updates are never limited.
        if new_job.row_ids is not None or new_job.is_auto_update:
            return

        super()._can_schedule_or_raise(running_jobs, new_job)

        if running_jobs.filter(field_id=new_job.field_id).exists():
            raise MaxJobCountExceeded(
                f"You can only launch 1 {self.type} job(s) at the same time for the "
                "same field."
            )

    def enhance_queryset(self, queryset: JobQuerySet) -> JobQuerySet:
        return queryset.select_related("user")

    def prepare_values(
        self, values: Dict[str, Any], user: AbstractUser
    ) -> Dict[str, Any]:
        try:
            field = (
                AIField.objects.select_related("table__database__workspace")
                .prefetch_related("select_options")
                .get(id=values["field_id"])
            )
        except AIField.DoesNotExist:
            raise FieldDoesNotExist(values["field_id"])

        table = field.table
        workspace = table.database.workspace

        # A view selects the rows, and then the permissions on the view apply.
        view = None
        if values.get("view_id") is not None:
            view = ViewHandler().get_view_as_user(
                user, values["view_id"], table_id=table.id
            )
        check_can_generate_ai_values(user, field, view)

        # The model check comes before the prompt check, because an unavailable model
        # is something the user can't fix in the prompt.
        AIFieldHandler.get_supported_generative_model(
            workspace, field.ai_generative_ai_type, field.ai_generative_ai_model
        )
        prompt_error = get_ai_prompt_error(field.ai_prompt, table.id)
        if prompt_error:
            raise AIFieldPromptInvalidError(prompt_error)

        prepared = {"field": field}
        if values.get("is_auto_update"):
            if not AIFieldScheduledUpdate.objects.filter(field_id=field.id).exists():
                raise ValueError("No rows scheduled for AI field auto update.")
            prepared["is_auto_update"] = True
        elif values.get("row_ids") is not None:
            row_ids = sorted(set(values["row_ids"]))
            model = table.get_model()
            existing = set(
                model.objects.filter(id__in=row_ids).values_list("id", flat=True)
            )
            missing = [row_id for row_id in row_ids if row_id not in existing]
            if missing:
                raise RowDoesNotExist(missing)
            prepared["row_ids"] = row_ids
        elif view is not None:
            prepared["view_id"] = view.id

        prepared["only_empty"] = bool(values.get("only_empty", False))
        return prepared

    def _get_rows_queryset(self, job: GenerateAIValuesJob, field: AIField, model):
        user = job.user
        if job.mode == GenerateAIValuesJob.MODE_VIEW:
            view = ViewHandler().get_view_as_user(
                user, job.view_id, table_id=field.table_id
            )
            queryset = ViewHandler().get_queryset(user, view, model=model)
        elif job.mode == GenerateAIValuesJob.MODE_AUTO_UPDATE:
            queryset = model.objects.filter(
                id__in=AIFieldScheduledUpdate.objects.filter(field_id=field.id).values(
                    "row_id"
                )
            )
        elif job.mode == GenerateAIValuesJob.MODE_ROWS:
            queryset = model.objects.filter(id__in=job.row_ids)
        else:
            queryset = model.objects.all()

        if job.only_empty:
            field_type = field_type_registry.get_by_model(field)
            model_field = model._meta.get_field(field.db_column)
            queryset = queryset.filter(
                field_type.empty_query(field.db_column, model_field, field)
            )
        return queryset

    def run(self, job: GenerateAIValuesJob, progress):
        set_db_alias(DEFAULT_DB_ALIAS)
        clear_ai_provider_state_cache()

        user = job.user
        try:
            field = (
                AIField.objects.select_related(
                    "table__database__workspace", "ai_file_field"
                )
                .prefetch_related("select_options")
                .get(id=job.field_id)
            )
        except AIField.DoesNotExist:
            raise FieldDoesNotExist(job.field_id)
        table = field.table
        workspace = table.database.workspace

        view = None
        if job.mode == GenerateAIValuesJob.MODE_VIEW:
            view = ViewHandler().get_view_as_user(user, job.view_id, table_id=table.id)
        check_can_generate_ai_values(user, field, view)

        try:
            AIFieldHandler.get_supported_generative_model(
                workspace, field.ai_generative_ai_type, field.ai_generative_ai_model
            )
        except (GenerativeAITypeDoesNotExist, ModelDoesNotBelongToType) as exc:
            # The clients have to clear the cells they show as being generated.
            rows_ai_values_generation_error.send(
                self,
                user=user,
                rows=[],
                field=field,
                table=table,
                error_message=get_user_friendly_error_message(exc),
            )
            raise

        model = table.get_model()
        queryset = self._get_rows_queryset(job, field, model)
        row_ids = list(queryset.order_by("id").values_list("id", flat=True))

        child_progress = progress.create_child(progress.total, max(len(row_ids), 1))
        if not row_ids:
            return

        notify_ai_usage_preparing(workspace, AI_FIELD_USAGE_FEATURE)
        state = get_ai_provider_state(workspace)
        usage_reference = (GENERATE_AI_VALUES_JOB_USAGE_REFERENCE_TYPE, job.id)
        is_auto_update = job.mode == GenerateAIValuesJob.MODE_AUTO_UPDATE

        def generate(row):
            return AIFieldHandler.generate_value_with_ai(
                field, row, state=state, usage_reference=usage_reference
            )

        def on_result(row, started_at, value, skip) -> bool:
            if is_auto_update:
                deleted, _ = AIFieldScheduledUpdate.objects.filter(
                    field_id=field.id, row_id=row.id, updated_on__lte=started_at
                ).delete()
                if not deleted:
                    # A referenced value changed while the model was working, so the
                    # value is outdated. The newer change schedules the row again.
                    from .tasks import schedule_ai_field_generation

                    schedule_ai_field_generation.delay(field.id, [row.id])
                    child_progress.increment()
                    return True
            if skip:
                child_progress.increment()
                return True
            try:
                accepted = AIFieldHandler.update_generated_value(
                    user, field, row.id, value, model, view=view
                )
            except RowDoesNotExist:
                accepted = True
            # Count the row only once the value was accepted. A refusal (permission,
            # read only, view) propagates to the generator, which reports it through
            # on_error that increments the progress itself.
            child_progress.increment()
            return accepted

        def on_error(row, error: Exception):
            child_progress.increment()
            rows_ai_values_generation_error.send(
                self,
                user=user,
                rows=[row],
                field=field,
                table=table,
                error_message=get_user_friendly_error_message(error),
            )

        generator = AIValueGenerator(
            generate=generate,
            max_concurrency=field.ai_max_concurrent_generations,
            on_result=on_result,
            on_error=on_error,
            clock=timezone.now,
        )
        generator.run(self._iterate_rows(model, row_ids))
        generator.raise_if_failed()

    @staticmethod
    def _iterate_rows(model, row_ids: list[int]):
        for start in range(0, len(row_ids), ROWS_CHUNK_SIZE):
            chunk = row_ids[start : start + ROWS_CHUNK_SIZE]
            rows = model.objects.filter(id__in=chunk).enhance_by_fields().order_by("id")
            yield from rows
