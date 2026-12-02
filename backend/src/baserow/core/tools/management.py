"""
Helpers shared by the management and administration tools: pagination, plain JSON
output and translating handler exceptions into messages for the client.
"""

import json
from contextlib import contextmanager
from typing import Annotated, Any, Iterator

from django.db.models import QuerySet

from pydantic import Field

from baserow.core.tools.errors import ToolFailedError

MAX_PAGE_SIZE = 100

Page = Annotated[int, Field(ge=1, description="The page to return.")]
PageSize = Annotated[
    int, Field(ge=1, le=MAX_PAGE_SIZE, description="The number of items a page.")
]
SearchText = Annotated[
    str | None,
    Field(max_length=200, description="Only return items matching this text."),
]


def plain(value: Any) -> Any:
    """
    Converts serializer output (datetimes, decimals, UUIDs, ordered dicts) to plain
    JSON types, so the tool result can always be serialized.
    """

    return json.loads(json.dumps(value, default=str))


def paginate(queryset: QuerySet, page: int, size: int, serialize) -> dict[str, Any]:
    """
    One page of a queryset, with the total count and whether there are more.

    :param serialize: Called with the page's objects, returns a list of dicts.
    """

    size = min(size, MAX_PAGE_SIZE)
    count = queryset.count()
    offset = (page - 1) * size
    items = list(queryset[offset : offset + size])
    return {
        "count": count,
        "page": page,
        "size": size,
        "has_more": offset + size < count,
        "results": plain(serialize(items)),
    }


@contextmanager
def translate_errors(
    messages: dict[type[Exception], str | None],
) -> Iterator[None]:
    """
    Turns the listed exceptions into a failure the client can read.

    :param messages: The message to show per exception class, None to use the
        exception's own text.
    """

    try:
        yield
    except tuple(messages) as exc:
        message = next(messages[cls] for cls in type(exc).__mro__ if cls in messages)
        raise ToolFailedError(message or str(exc) or type(exc).__name__) from exc
