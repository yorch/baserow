class AssistantException(Exception):
    """Base class of the assistant's exceptions."""


class AssistantChatDoesNotExist(AssistantException):
    """The chat doesn't exist, or belongs to someone else."""


class AssistantModelNotSupportedError(AssistantException):
    """The assistant has no model that can serve it."""


class AssistantModelDisabledError(AssistantModelNotSupportedError):
    """The assistant is turned off for the workspace."""


class AssistantConfiguredModelNotAvailableError(AssistantModelNotSupportedError):
    """The selected model can't serve the workspace."""


class AssistantChatMessagePredictionDoesNotExist(AssistantException):
    """The message isn't an answer that can be rated."""
