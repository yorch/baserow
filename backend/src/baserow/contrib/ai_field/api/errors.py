from rest_framework.status import HTTP_400_BAD_REQUEST

ERROR_AI_FIELD_PROMPT_INVALID = (
    "ERROR_AI_FIELD_PROMPT_INVALID",
    HTTP_400_BAD_REQUEST,
    "The AI field's prompt is broken: {e}",
)
ERROR_GENERATIVE_AI_DOES_NOT_SUPPORT_FILE_FIELD = (
    "ERROR_GENERATIVE_AI_DOES_NOT_SUPPORT_FILE_FIELD",
    HTTP_400_BAD_REQUEST,
    "File field is not supported for the particular generative AI model type.",
)
ERROR_AI_FIELD_READ_ONLY = (
    "ERROR_AI_FIELD_READ_ONLY",
    HTTP_400_BAD_REQUEST,
    "Values cannot be generated for an AI field marked as read-only.",
)
