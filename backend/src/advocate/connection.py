"""
Opening of sockets, and the urllib3 connections built on it.

The destination is resolved exactly once per connection attempt. The records
are filtered with the validator and the socket connects to one of the records
that passed, never to the name again, so a DNS answer that changes between a
check and a connect can't redirect the request. urllib3 still hands the
original hostname to the HTTP layer, which is what keeps the Host header, SNI
and certificate verification pointing at the name the caller used.
"""

import socket
import sys
import time

from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.exceptions import (
    ConnectTimeoutError,
    NameResolutionError,
    NewConnectionError,
)
from urllib3.util.connection import _set_socket_options

from .addrvalidator import AddrValidator
from .exceptions import UnacceptableAddressException

__all__ = (
    "UnacceptableAddressException",
    "attempt_timeout",
    "validating_create_connection",
    "ValidatingHTTPConnection",
    "ValidatingHTTPSConnection",
)


def attempt_timeout(timeout, deadline):
    """
    The timeout for one connect attempt: `timeout`, cut down to what is left
    until `deadline` (a `time.monotonic()` value). Hosts can have several
    addresses that are tried in turn, so each one only gets what remains.

    :raises socket.timeout: When the deadline has already passed.
    """

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise socket.timeout("The connection deadline has passed.")
    if isinstance(timeout, (int, float)) and timeout < remaining:
        return timeout
    return remaining


def _resolve(host, port, with_canonical_name):
    flags = socket.AI_CANONNAME if with_canonical_name else 0
    try:
        records = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM, 0, flags)
    except (UnicodeError, ValueError) as exc:
        # Embedded NULs and labels that can't be encoded never name a host
        # that was meant.
        raise UnacceptableAddressException(host) from exc
    if not records:
        raise OSError("getaddrinfo returned no records")
    # Only the first record carries the canonical name.
    canonical_name = records[0][3]
    return [
        (family, kind, proto, canonical_name, sockaddr)
        for family, kind, proto, _, sockaddr in records
    ]


def validating_create_connection(
    address,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address=None,
    socket_options=None,
    validator=None,
    deadline=None,
):
    """
    `socket.create_connection` that only ever connects to addresses the
    validator accepts.

    :param address: A `(host, port)` tuple.
    :param timeout: The socket timeout of each attempt.
    :param source_address: Optional `(host, port)` to bind to first.
    :param socket_options: Options to set on the socket before connecting.
    :param validator: The `AddrValidator` to apply, a default one if omitted.
    :param deadline: A `time.monotonic()` value no attempt may wait past.
    :return: The connected socket.
    :raises UnacceptableAddressException: If no address of the host is allowed.
    :raises OSError: If every allowed address failed, the last error.
    """

    host, port = address
    validator = validator or AddrValidator()

    check_names = bool(validator.hostname_blacklist)
    # Both the requested and the canonical name are checked, to catch a
    # CNAME pointing in either direction.
    if check_names and not validator.is_hostname_allowed(host):
        raise UnacceptableAddressException(host)

    records = _resolve(host, port, check_names)
    local_addresses = validator.current_local_addresses()
    allowed = [r for r in records if validator.is_addrinfo_allowed(r, local_addresses)]
    if not allowed:
        raise UnacceptableAddressException(address)

    last_error = None
    for family, kind, proto, _name, sockaddr in allowed:
        sock = None
        try:
            sock = socket.socket(family, kind, proto)
            _set_socket_options(sock, socket_options)
            if deadline is not None:
                sock.settimeout(attempt_timeout(timeout, deadline))
            elif timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            if sock is not None:
                sock.close()
    raise last_error


class _ValidatedConnectionMixin:
    """Swaps urllib3's socket creation for the validating one."""

    def __init__(self, *args, validator=None, **kwargs):
        self._validator = validator
        super().__init__(*args, **kwargs)

    def _new_conn(self):
        try:
            sock = validating_create_connection(
                (self._dns_host, self.port),
                self.timeout,
                source_address=self.source_address,
                socket_options=self.socket_options,
                validator=self._validator,
                deadline=getattr(self, "connect_deadline", None),
            )
        except socket.gaierror as exc:
            raise NameResolutionError(self.host, self, exc) from exc
        except socket.timeout as exc:
            raise ConnectTimeoutError(
                self,
                f"Connection to {self.host} timed out. "
                f"(connect timeout={self.timeout})",
            ) from exc
        except UnacceptableAddressException:
            raise
        except OSError as exc:
            raise NewConnectionError(
                self, f"Failed to establish a new connection: {exc}"
            ) from exc
        sys.audit("http.client.connect", self, self.host, self.port)
        return sock


class ValidatingHTTPConnection(_ValidatedConnectionMixin, HTTPConnection):
    pass


class ValidatingHTTPSConnection(_ValidatedConnectionMixin, HTTPSConnection):
    pass
