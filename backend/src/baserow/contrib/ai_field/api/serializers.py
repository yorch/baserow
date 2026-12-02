from django.conf import settings

from rest_framework import serializers

from baserow.contrib.ai_field.constants import (
    AI_FORMULA_PROMPT_MAX_LENGTH,
    GENERATE_AI_VALUES_JOB_TYPE,
)


class GenerateAIFieldValuesSerializer(serializers.Serializer):
    row_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=settings.BATCH_ROWS_SIZE_LIMIT,
        help_text="The ids of the rows to generate a new value for.",
    )


class GenerateAIFormulaSerializer(serializers.Serializer):
    ai_type = serializers.CharField(
        help_text="The type of the generative AI provider that is prompted."
    )
    ai_model = serializers.CharField(help_text="The model of the provider to prompt.")
    ai_temperature = serializers.FloatField(
        required=False,
        allow_null=True,
        min_value=0,
        max_value=2,
        help_text="The temperature of the model, between 0 and 2.",
    )
    ai_prompt = serializers.CharField(
        max_length=AI_FORMULA_PROMPT_MAX_LENGTH,
        help_text="A description of the formula to generate.",
    )


class GenerateAIFormulaResponseSerializer(serializers.Serializer):
    formula = serializers.CharField(help_text="The generated formula.")


class GenerateAIValuesJobFiltersSerializer(serializers.Serializer):
    """Adds the ability to filter the jobs by the AI field they generate for."""

    generate_ai_values_field_id = serializers.IntegerField(
        min_value=1,
        required=False,
        help_text=f"Only the `{GENERATE_AI_VALUES_JOB_TYPE}` jobs of this field.",
    )
