from baserow.core.generative_ai.exceptions import GenerativeAIPromptError


class AIFieldProviderError(GenerativeAIPromptError):
    """
    Raised at the end of a generation job when every failed row failed because of the
    AI provider or its settings, rather than because of the prompt.
    """


class GenerativeAITypeDoesNotSupportFileField(Exception):
    """Raised when a file field is selected for a provider that has no file support."""


class AIFieldEmptyPromptError(Exception):
    """Raised when the prompt of a row resolves to an empty text."""


class AIFieldPromptInvalidError(Exception):
    """Raised when the prompt of an AI field can't be resolved because it's broken."""


class AIFieldReadOnlyError(Exception):
    """Raised when generation is requested for an AI field that is read-only."""
