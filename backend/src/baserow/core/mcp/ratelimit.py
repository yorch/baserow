"""
A fixed-window call counter for the ``/mcp`` endpoint, kept in the Django cache
(Redis in production). It doesn't use DRF, because ``/mcp`` is a plain ASGI app.
"""

import time

from django.conf import settings
from django.core.cache import cache

from baserow.throttling.types import RateLimit


def _bucket_key(endpoint_id: int, limit: RateLimit, window: int) -> str:
    return f"baserow_mcp_calls:{endpoint_id}:{limit.period_in_seconds}:{window}"


def check_rate_limit(endpoint_id: int, now: float | None = None) -> int | None:
    """
    Counts one call of an MCP endpoint against ``settings.BASEROW_MCP_RATE_LIMITS``.

    :param endpoint_id: The endpoint, or OAuth grant, the call is made with.
    :param now: The current time in seconds, for tests.
    :return: None when the call is allowed, else the seconds until it may retry.
    """

    limits: tuple[RateLimit, ...] = settings.BASEROW_MCP_RATE_LIMITS
    if not limits:
        return None
    now = time.time() if now is None else now
    retry_after = None
    for limit in limits:
        window = int(now // limit.period_in_seconds)
        key = _bucket_key(endpoint_id, limit, window)
        # The key lives a bit longer than its window so a late increment still
        # lands on the same counter.
        cache.add(key, 0, timeout=limit.period_in_seconds * 2)
        try:
            count = cache.incr(key)
        except ValueError:
            # The key expired between the two calls.
            cache.set(key, 1, timeout=limit.period_in_seconds * 2)
            count = 1
        if count > limit.number_of_calls:
            wait = int((window + 1) * limit.period_in_seconds - now) + 1
            retry_after = max(retry_after or 0, wait)
    return retry_after
