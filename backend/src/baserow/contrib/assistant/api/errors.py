from rest_framework.status import HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST = (
    "ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST",
    HTTP_404_NOT_FOUND,
    "The requested chat does not exist.",
)

ERROR_ASSISTANT_MODEL_NOT_SUPPORTED = (
    "ERROR_ASSISTANT_MODEL_NOT_SUPPORTED",
    HTTP_400_BAD_REQUEST,
    "The AI model does not support what the assistant needs, like calling tools.",
)

ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE = (
    "ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE",
    HTTP_400_BAD_REQUEST,
    "The AI model selected for the assistant is not available in this workspace.",
)

ERROR_ASSISTANT_MODEL_DISABLED = (
    "ERROR_ASSISTANT_MODEL_DISABLED",
    HTTP_400_BAD_REQUEST,
    "The assistant is turned off for this workspace.",
)

ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK = (
    "ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK",
    HTTP_400_BAD_REQUEST,
    "Feedback can only be submitted on answers of the assistant.",
)
