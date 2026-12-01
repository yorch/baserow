"""
Drop-in counterparts of the `requests` entry points that refuse to talk to
destinations their validator doesn't allow.
"""

from collections import OrderedDict

import requests

from .adapters import ValidatingHTTPAdapter
from .exceptions import MountDisabledException


class Session(requests.Session):
    """
    A `requests.Session` whose adapters are validating ones. Replacing them
    afterwards is refused, since that would be a way round the protection.
    """

    __attrs__ = requests.Session.__attrs__ + ["validator"]

    DEFAULT_VALIDATOR = None
    """Used by sessions that aren't given a validator. Replaceable."""

    def __init__(self, *args, validator=None, **kwargs):
        self.validator = validator or self.DEFAULT_VALIDATOR
        # `requests.Session.__init__` mounts its own adapters.
        self._mount_open = True
        try:
            super().__init__(*args, **kwargs)
            self.adapters = OrderedDict()
            for prefix in ("http://", "https://"):
                self.mount(prefix, ValidatingHTTPAdapter(validator=self.validator))
        finally:
            self._mount_open = False

    def mount(self, prefix, adapter):
        if not getattr(self, "_mount_open", False):
            raise MountDisabledException(
                "mount() is disabled to prevent protection bypasses"
            )
        super().mount(prefix, adapter)


def session(*args, **kwargs):
    return Session(*args, **kwargs)


def request(method, url, **kwargs):
    """`requests.request`, with an optional `validator` keyword."""

    validator = kwargs.pop("validator", None)
    with Session(validator=validator) as sess:
        return sess.request(method=method, url=url, **kwargs)


def get(url, **kwargs):
    kwargs.setdefault("allow_redirects", True)
    return request("get", url, **kwargs)


def options(url, **kwargs):
    kwargs.setdefault("allow_redirects", True)
    return request("options", url, **kwargs)


def head(url, **kwargs):
    kwargs.setdefault("allow_redirects", False)
    return request("head", url, **kwargs)


def post(url, data=None, json=None, **kwargs):
    return request("post", url, data=data, json=json, **kwargs)


def put(url, data=None, **kwargs):
    return request("put", url, data=data, **kwargs)


def patch(url, data=None, **kwargs):
    return request("patch", url, data=data, **kwargs)


def delete(url, **kwargs):
    return request("delete", url, **kwargs)


class RequestsAPIWrapper:
    """
    A `requests`-like namespace bound to one validator. Its functions and its
    `Session` class all use that validator unless told otherwise.
    """

    def __init__(self, validator):
        self.validator = validator

        class BoundSession(Session):
            DEFAULT_VALIDATOR = validator

        self.Session = BoundSession
        for function in (request, get, options, head, post, put, patch, delete):
            setattr(self, function.__name__, self._bind(function))
        self.session = self._bind(session)

    def _bind(self, function):
        def bound(*args, **kwargs):
            kwargs.setdefault("validator", self.validator)
            return function(*args, **kwargs)

        bound.__name__ = function.__name__
        return bound

    def __getattr__(self, name):
        # Anything else (exceptions, `Request`, ...) is what `requests` has.
        return getattr(requests, name)


__all__ = (
    "delete",
    "get",
    "head",
    "options",
    "patch",
    "post",
    "put",
    "request",
    "session",
    "Session",
    "RequestsAPIWrapper",
)
