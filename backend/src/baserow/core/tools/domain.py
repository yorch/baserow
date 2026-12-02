"""
Turns the exceptions Baserow's domain layer raises for a bad request into input
errors, so an MCP client reads what to fix instead of a generic internal error.
"""

import re
from contextlib import contextmanager

from baserow.core.exceptions import InstanceTypeDoesNotExist
from baserow.core.tools.errors import (
    ToolFailedError,
    ToolInputError,
    classify_tool_error,
)


def _humanize(exc: Exception) -> str:
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", type(exc).__name__).lower()
    return words[:1].upper() + words[1:] + "."


@contextmanager
def domain_errors():
    """
    Re-raises a Baserow exception the shared error classification doesn't know as
    a ``ToolInputError`` carrying its message. Programming errors (attribute
    errors, type lookups of a registry) and other libraries' exceptions still
    reach the caller untouched, to be logged and hidden.
    """

    try:
        yield
    except (ToolInputError, ToolFailedError):
        raise
    except Exception as exc:
        if classify_tool_error(exc).message is not None:
            raise
        if isinstance(exc, (AttributeError, InstanceTypeDoesNotExist)) or not type(
            exc
        ).__module__.startswith("baserow"):
            raise
        raise ToolInputError(str(exc) or _humanize(exc)) from exc
