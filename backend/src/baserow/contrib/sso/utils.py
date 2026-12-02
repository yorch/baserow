from typing import Callable
from urllib.parse import urlparse, urlunparse

from django.conf import settings

import requests

import advocate
from advocate import AddrValidator, ValidatingHTTPAdapter

# The time we wait for identity providers.
SSO_REQUEST_TIMEOUT_SECONDS = 120


def get_sso_request_function() -> Callable:
    """
    Returns the function to use for requests to URLs an admin configured. Unless
    `BASEROW_SSO_ALLOW_PRIVATE_ADDRESS` is enabled, requests that resolve to private
    or internal addresses are refused.
    """

    if settings.BASEROW_SSO_ALLOW_PRIVATE_ADDRESS is True:
        return requests.request
    return advocate.request


def enforce_sso_ssrf_protection(session: requests.Session) -> requests.Session:
    """
    Makes the given session refuse private and internal addresses, unless
    `BASEROW_SSO_ALLOW_PRIVATE_ADDRESS` is enabled.

    :param session: The session that is used to talk to the identity provider.
    :return: The same session.
    """

    if settings.BASEROW_SSO_ALLOW_PRIVATE_ADDRESS is not True:
        for prefix in ("http://", "https://"):
            session.mount(prefix, ValidatingHTTPAdapter(validator=AddrValidator()))
    return session


def get_standardized_url(url: str) -> str:
    """
    Normalizes a URL so two spellings of the same location compare equal: the default
    port is dropped and the path always starts, but doesn't end, with a slash.

    :param url: The URL to normalize.
    :return: The normalized URL.
    """

    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    try:
        port = parsed.port
    except ValueError:
        port = None
    if port and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        hostname = f"{hostname}:{port}"
    stripped_path = parsed.path.strip("/")
    path = f"/{stripped_path}" if stripped_path else ""
    return urlunparse((scheme, hostname, path, parsed.params, parsed.query, ""))
