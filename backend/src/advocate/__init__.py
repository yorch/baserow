"""
SSRF-safe HTTP requests.

`advocate.get()` and friends behave like their `requests` counterparts, except
that they refuse to connect to private, loopback, link-local and other internal
addresses (see `AddrValidator`). The check is applied to the addresses the
hostname resolves to, at the moment of connecting, and again for every redirect.
"""

from requests import utils  # noqa: F401
from requests.exceptions import (  # noqa: F401
    ConnectionError,
    HTTPError,
    RequestException,
    Timeout,
    TooManyRedirects,
    URLRequired,
)
from requests.models import PreparedRequest, Request, Response  # noqa: F401
from requests.status_codes import codes  # noqa: F401

from .adapters import ValidatingHTTPAdapter  # noqa: F401
from .addrvalidator import AddrValidator  # noqa: F401
from .api import *  # noqa: F403
from .exceptions import UnacceptableAddressException  # noqa: F401
