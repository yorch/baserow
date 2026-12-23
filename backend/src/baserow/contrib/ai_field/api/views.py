from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.generative_ai.errors import (
    ERROR_GENERATIVE_AI_DOES_NOT_EXIST,
    ERROR_GENERATIVE_AI_PROMPT,
    ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE,
)
from baserow.api.jobs.errors import ERROR_MAX_JOB_COUNT_EXCEEDED
from baserow.api.jobs.serializers import JobSerializer
from baserow.api.schemas import get_error_schema
from baserow.contrib.ai_field.actions import GenerateFormulaWithAIActionType
from baserow.contrib.ai_field.constants import GENERATE_AI_VALUES_JOB_TYPE
from baserow.contrib.ai_field.exceptions import (
    AIFieldPromptInvalidError,
    AIFieldReadOnlyError,
)
from baserow.contrib.ai_field.models import AIField
from baserow.contrib.database.api.fields.errors import ERROR_FIELD_DOES_NOT_EXIST
from baserow.contrib.database.api.rows.errors import ERROR_ROW_DOES_NOT_EXIST
from baserow.contrib.database.api.tables.errors import ERROR_TABLE_DOES_NOT_EXIST
from baserow.contrib.database.api.views.errors import ERROR_VIEW_DOES_NOT_EXIST
from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.operations import ListFieldsOperationType
from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.table.exceptions import TableDoesNotExist
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.core.exceptions import UserNotInWorkspace
from baserow.core.generative_ai.exceptions import (
    GenerativeAIPromptError,
    GenerativeAITypeDoesNotExist,
    ModelDoesNotBelongToType,
)
from baserow.core.handler import CoreHandler
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry

from ..permissions import check_can_generate_ai_values
from .errors import ERROR_AI_FIELD_PROMPT_INVALID, ERROR_AI_FIELD_READ_ONLY
from .serializers import (
    GenerateAIFieldValuesSerializer,
    GenerateAIFormulaResponseSerializer,
    GenerateAIFormulaSerializer,
)


class GenerateAIFieldValuesView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="field_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The AI field to generate the values of.",
            ),
        ],
        tags=["Database table fields"],
        operation_id="generate_table_ai_field_value",
        description=(
            "Generates the values of the AI field for the provided rows. The values "
            "are generated asynchronously in a job, which is returned."
        ),
        request=GenerateAIFieldValuesSerializer,
        responses={
            202: JobSerializer,
            400: get_error_schema(
                [
                    "ERROR_GENERATIVE_AI_DOES_NOT_EXIST",
                    "ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE",
                    "ERROR_AI_FIELD_PROMPT_INVALID",
                    "ERROR_AI_FIELD_READ_ONLY",
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_MAX_JOB_COUNT_EXCEEDED",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_FIELD_DOES_NOT_EXIST",
                    "ERROR_ROW_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(
        {
            FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
            RowDoesNotExist: ERROR_ROW_DOES_NOT_EXIST,
            ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
            MaxJobCountExceeded: ERROR_MAX_JOB_COUNT_EXCEEDED,
            GenerativeAITypeDoesNotExist: ERROR_GENERATIVE_AI_DOES_NOT_EXIST,
            ModelDoesNotBelongToType: ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE,
            AIFieldPromptInvalidError: ERROR_AI_FIELD_PROMPT_INVALID,
            AIFieldReadOnlyError: ERROR_AI_FIELD_READ_ONLY,
        }
    )
    @validate_body(GenerateAIFieldValuesSerializer)
    def post(self, request, data, field_id: int):
        """Starts a job that generates the values of the rows."""

        try:
            field = AIField.objects.select_related("table__database__workspace").get(
                id=field_id
            )
        except AIField.DoesNotExist:
            raise FieldDoesNotExist(field_id)

        check_can_generate_ai_values(request.user, field)

        job = JobHandler().create_and_start_job(
            request.user,
            GENERATE_AI_VALUES_JOB_TYPE,
            field_id=field_id,
            row_ids=data["row_ids"],
        )
        serializer = job_type_registry.get_serializer(job, JobSerializer)
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)


class GenerateAIFormulaView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="table_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The table the formula is generated for.",
            ),
        ],
        tags=["Database table fields"],
        operation_id="generate_formula_with_ai",
        description=(
            "Asks an AI model for a formula that does what the prompt describes, "
            "knowing the fields of the table."
        ),
        request=GenerateAIFormulaSerializer,
        responses={
            200: GenerateAIFormulaResponseSerializer,
            400: get_error_schema(
                [
                    "ERROR_GENERATIVE_AI_DOES_NOT_EXIST",
                    "ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE",
                    "ERROR_GENERATIVE_AI_PROMPT",
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                ]
            ),
            404: get_error_schema(["ERROR_TABLE_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(
        {
            TableDoesNotExist: ERROR_TABLE_DOES_NOT_EXIST,
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
            GenerativeAITypeDoesNotExist: ERROR_GENERATIVE_AI_DOES_NOT_EXIST,
            ModelDoesNotBelongToType: ERROR_MODEL_DOES_NOT_BELONG_TO_TYPE,
            GenerativeAIPromptError: ERROR_GENERATIVE_AI_PROMPT,
        }
    )
    @validate_body(GenerateAIFormulaSerializer)
    def post(self, request, data, table_id: int):
        """Generates a formula for the table."""

        table = TableHandler().get_table(table_id)
        CoreHandler().check_permissions(
            request.user,
            ListFieldsOperationType.type,
            workspace=table.database.workspace,
            context=table,
        )

        formula = GenerateFormulaWithAIActionType.do(
            request.user,
            table,
            data["ai_type"],
            data["ai_model"],
            data["ai_prompt"],
            ai_temperature=data.get("ai_temperature"),
        )
        return Response({"formula": formula})
