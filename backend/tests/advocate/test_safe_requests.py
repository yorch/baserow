import ipaddress
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
import requests

import advocate
import advocate.connection as connection_module
from advocate import AddrValidator, RequestsAPIWrapper, Session, ValidatingHTTPAdapter
from advocate.connection import (
    ValidatingHTTPConnection,
    ValidatingHTTPSConnection,
    attempt_timeout,
    validating_create_connection,
)
from advocate.connectionpool import (
    ValidatingHTTPConnectionPool,
    ValidatingHTTPSConnectionPool,
)
from advocate.exceptions import (
    MountDisabledException,
    ProxyDisabledException,
    UnacceptableAddressException,
)

REAL_GETADDRINFO = socket.getaddrinfo


class _Server(ThreadingHTTPServer):
    daemon_threads = True


@contextmanager
def local_server(routes):
    """
    Serves `routes` (path -> callable(handler)) on 127.0.0.1. Yields the port
    and the list of (path, Host header) it has been asked for.
    """

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Host")))
            routes[self.path](self)

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    server = _Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1], seen
    finally:
        server.shutdown()
        server.server_close()


def reply(body=b"ok", status=200, headers=None):
    def handle(handler):
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            handler.send_header(key, value)
        handler.end_headers()
        handler.wfile.write(body)

    return handle


def loopback_validator(port, **kwargs):
    return AddrValidator(
        ip_whitelist={ipaddress.ip_network("127.0.0.1/32")},
        port_whitelist={port},
        autodetect_local_addresses=False,
        **kwargs,
    )


def fake_dns(mapping, calls=None):
    """
    A getaddrinfo answering `mapping` (host -> an ip or a list of ips, all
    returned in one answer) and everything else for real. `calls` collects the
    names looked up.
    """

    def getaddrinfo(host, port, *args, **kwargs):
        if calls is not None:
            calls.append(host)
        if host not in mapping:
            return REAL_GETADDRINFO(host, port, *args, **kwargs)
        ips = mapping[host]
        ips = [ips] if isinstance(ips, str) else ips
        return [
            (
                socket.AF_INET6 if ":" in ip else socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                host,
                (ip, port, 0, 0) if ":" in ip else (ip, port),
            )
            for ip in ips
        ]

    return getaddrinfo


def rebinding_dns(answers, calls):
    """Answers a different single ip every time it is asked."""

    remaining = iter(answers)

    def getaddrinfo(host, port, *args, **kwargs):
        calls.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, host, (next(remaining), port))]

    return getaddrinfo


class RecordingSocket:
    """Stands in for `socket.socket`, never touches the network."""

    connected_to = []

    def __init__(self, *args, **kwargs):
        pass

    def settimeout(self, value):
        pass

    def setsockopt(self, *args):
        pass

    def connect(self, sockaddr):
        RecordingSocket.connected_to.append(sockaddr)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def _reset_recording_socket():
    RecordingSocket.connected_to = []


@pytest.fixture(autouse=True)
def _no_proxy_in_the_environment(monkeypatch):
    # Proxies are refused outright, so a developer's environment must not
    # leak into tests that aren't about them.
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)


# Plain requests against a real local server


def test_a_request_to_an_allowed_address_goes_through():
    with local_server({"/": reply(b"hello")}) as (port, seen):
        response = advocate.get(
            f"http://127.0.0.1:{port}/", validator=loopback_validator(port)
        )
    assert response.status_code == 200
    assert response.text == "hello"
    assert seen == [("/", f"127.0.0.1:{port}")]


def test_loopback_is_refused_by_default_and_nothing_is_sent():
    with local_server({"/": reply()}) as (port, seen):
        with pytest.raises(UnacceptableAddressException):
            advocate.get(
                f"http://127.0.0.1:{port}/",
                validator=AddrValidator(
                    port_whitelist={port}, autodetect_local_addresses=False
                ),
            )
    assert seen == []


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://[::1]/",
        "http://0.0.0.0/",
        "http://10.1.2.3/",
        "http://192.168.0.1:8080/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://2130706433/",  # 127.0.0.1 as an integer
        "http://0x7f.0.0.1/",
        "http://017700000001/",  # octal
        "http://127.1/",
        "http://[::ffff:127.0.0.1]/",
        "https://[::ffff:169.254.169.254]/",
    ],
)
def test_requests_to_internal_destinations_are_refused(url):
    with pytest.raises(UnacceptableAddressException):
        advocate.get(url, timeout=2)


def test_disallowed_ports_are_refused_even_on_public_addresses():
    with pytest.raises(UnacceptableAddressException):
        advocate.get("http://1.1.1.1:22/", timeout=2)


def test_the_default_validator_can_be_replaced_on_the_session_class():
    with local_server({"/": reply()}) as (port, _):
        with patch.object(Session, "DEFAULT_VALIDATOR", loopback_validator(port)):
            assert advocate.get(f"http://127.0.0.1:{port}/").status_code == 200
        with pytest.raises(UnacceptableAddressException):
            advocate.get(f"http://127.0.0.1:{port}/")


def test_a_hostname_resolving_to_a_private_address_is_refused():
    with local_server({"/": reply()}) as (port, seen):
        with patch("socket.getaddrinfo", fake_dns({"innocent.example": "127.0.0.1"})):
            with pytest.raises(UnacceptableAddressException):
                advocate.get(
                    f"http://innocent.example:{port}/",
                    validator=AddrValidator(
                        port_whitelist={port}, autodetect_local_addresses=False
                    ),
                )
    assert seen == []


def test_unacceptable_addresses_are_skipped_in_favour_of_acceptable_ones():
    dns = fake_dns({"mixed.example": ["10.0.0.1", "127.0.0.1"]})
    with local_server({"/": reply(b"fine")}) as (port, seen):
        with patch("socket.getaddrinfo", dns):
            response = advocate.get(
                f"http://mixed.example:{port}/",
                validator=AddrValidator(
                    ip_whitelist={ipaddress.ip_network("127.0.0.1/32")},
                    port_whitelist={port},
                    autodetect_local_addresses=False,
                ),
            )
    assert response.text == "fine"
    assert seen == [("/", f"mixed.example:{port}")]


def test_the_host_header_keeps_the_name_the_caller_used():
    with local_server({"/": reply()}) as (port, seen):
        with patch("socket.getaddrinfo", fake_dns({"app.example": "127.0.0.1"})):
            advocate.get(
                f"http://app.example:{port}/",
                validator=loopback_validator(port),
            )
    assert seen == [("/", f"app.example:{port}")]


# DNS rebinding


def test_the_name_is_resolved_once_and_the_validated_address_is_the_one_used():
    """
    A rebinding server answers a public address the first time and an internal
    one afterwards. A client that validated one answer and connected using a
    second lookup would reach the internal address. Here there is only one
    lookup, so the connection can only go to the address that was validated.
    """

    calls = []
    dns = rebinding_dns(["93.184.216.34", "127.0.0.1"], calls)
    with (
        patch("socket.getaddrinfo", dns),
        patch("socket.socket", RecordingSocket),
    ):
        sock = validating_create_connection(
            ("rebind.example", 80), validator=AddrValidator()
        )

    assert isinstance(sock, RecordingSocket)
    assert calls == ["rebind.example"]
    assert RecordingSocket.connected_to == [("93.184.216.34", 80)]


def test_a_connection_never_looks_the_name_up_again_after_validating():
    calls = []
    dns = rebinding_dns(["1.1.1.1", "127.0.0.1"], calls)
    conn = ValidatingHTTPConnection("rebind.example", 80, validator=AddrValidator())
    with patch("socket.getaddrinfo", dns), patch("socket.socket", RecordingSocket):
        conn._new_conn()
    assert calls == ["rebind.example"]
    assert RecordingSocket.connected_to == [("1.1.1.1", 80)]


def test_every_new_connection_is_validated_again():
    dns = rebinding_dns(["1.1.1.1", "127.0.0.1"], [])
    with patch("socket.getaddrinfo", dns), patch("socket.socket", RecordingSocket):
        validating_create_connection(("flip.example", 80), validator=AddrValidator())
        with pytest.raises(UnacceptableAddressException):
            validating_create_connection(
                ("flip.example", 80), validator=AddrValidator()
            )
    assert RecordingSocket.connected_to == [("1.1.1.1", 80)]


def test_the_connection_keeps_the_hostname_for_the_http_layer():
    """Host header, SNI and certificate checks use `conn.host`, not the IP."""

    for cls in (ValidatingHTTPConnection, ValidatingHTTPSConnection):
        conn = cls("sni.example.com", 443, validator=AddrValidator())
        with (
            patch.object(connection_module, "validating_create_connection") as create,
        ):
            create.return_value = RecordingSocket()
            conn._new_conn()
        assert conn.host == "sni.example.com"
        assert create.call_args.args[0] == ("sni.example.com", 443)
        assert create.call_args.kwargs["validator"] is conn._validator


# Redirects


def test_a_redirect_to_an_internal_address_is_refused():
    routes = {
        "/start": reply(
            status=302, headers={"Location": "http://169.254.169.254/latest/"}
        )
    }
    with local_server(routes) as (port, seen):
        with pytest.raises(UnacceptableAddressException):
            advocate.get(
                f"http://127.0.0.1:{port}/start",
                validator=AddrValidator(
                    ip_whitelist={ipaddress.ip_network("127.0.0.1/32")},
                    port_whitelist={port, 80},
                    autodetect_local_addresses=False,
                ),
                timeout=2,
            )
    assert [path for path, _ in seen] == ["/start"]


def test_a_redirect_to_a_name_that_resolves_internally_is_refused():
    with local_server({"/done": reply(b"secret")}) as (other_port, other_seen):
        routes = {
            "/start": reply(
                status=301,
                headers={"Location": f"http://sneaky.example:{other_port}/done"},
            )
        }
        validator = AddrValidator(
            ip_whitelist={ipaddress.ip_network("127.0.0.1/32")},
            autodetect_local_addresses=False,
            port_whitelist={other_port},
        )
        with local_server(routes) as (port, seen):
            validator.port_whitelist.add(port)
            # Whitelisting loopback lets the first hop through, so make the
            # second hop internal in a way the whitelist doesn't cover.
            with patch("socket.getaddrinfo", fake_dns({"sneaky.example": "10.0.0.8"})):
                with pytest.raises(UnacceptableAddressException):
                    advocate.get(
                        f"http://127.0.0.1:{port}/start",
                        validator=validator,
                        timeout=2,
                    )
    assert other_seen == []


def test_a_redirect_to_an_allowed_address_is_followed():
    routes = {}
    with local_server(routes) as (port, seen):
        routes["/start"] = reply(status=302, headers={"Location": "/done"})
        routes["/done"] = reply(b"arrived")
        response = advocate.get(
            f"http://127.0.0.1:{port}/start", validator=loopback_validator(port)
        )
    assert response.text == "arrived"
    assert [path for path, _ in seen] == ["/start", "/done"]
    assert [r.status_code for r in response.history] == [302]


def test_redirects_can_be_disabled():
    routes = {}
    with local_server(routes) as (port, seen):
        routes["/start"] = reply(status=302, headers={"Location": "/done"})
        response = advocate.get(
            f"http://127.0.0.1:{port}/start",
            validator=loopback_validator(port),
            allow_redirects=False,
        )
    assert response.status_code == 302
    assert [path for path, _ in seen] == ["/start"]


# Session / adapter / wrapper API


def test_sessions_have_validating_adapters_for_http_and_https():
    with Session() as session:
        for url in ("http://example.com", "https://example.com"):
            assert isinstance(session.get_adapter(url), ValidatingHTTPAdapter)


def test_mounting_an_adapter_is_refused_so_the_protection_cant_be_bypassed():
    with Session() as session:
        with pytest.raises(MountDisabledException):
            session.mount("http://", requests.adapters.HTTPAdapter())
    assert isinstance(session.get_adapter("http://example.com"), ValidatingHTTPAdapter)


def test_proxies_are_refused():
    with Session() as session:
        with pytest.raises(ProxyDisabledException):
            session.get("http://1.1.1.1/", proxies={"http": "http://127.0.0.1:3128"})


def test_proxies_from_the_environment_are_refused(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:3128")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    with pytest.raises(ProxyDisabledException):
        advocate.get("http://1.1.1.1/")


def test_the_adapter_can_be_mounted_on_a_plain_requests_session():
    session = requests.Session()
    session.mount("http://", ValidatingHTTPAdapter())
    session.mount("https://", ValidatingHTTPAdapter())
    with pytest.raises(UnacceptableAddressException):
        session.get("http://127.0.0.1/")


def test_the_wrapper_applies_its_validator_everywhere():
    with local_server({"/": reply(b"wrapped")}) as (port, _):
        wrapper = RequestsAPIWrapper(loopback_validator(port))
        url = f"http://127.0.0.1:{port}/"
        assert wrapper.request("get", url).text == "wrapped"
        assert wrapper.get(url).text == "wrapped"
        with wrapper.Session() as session:
            assert session.get(url).text == "wrapped"
        with wrapper.session() as session:
            assert session.get(url).text == "wrapped"
        assert wrapper.Timeout is requests.Timeout
        # Without the wrapper the same URL is refused.
        with pytest.raises(UnacceptableAddressException):
            advocate.get(url)


def test_the_wrapper_validator_can_still_be_overridden_per_call():
    with local_server({"/": reply()}) as (port, _):
        wrapper = RequestsAPIWrapper(AddrValidator())
        url = f"http://127.0.0.1:{port}/"
        with pytest.raises(UnacceptableAddressException):
            wrapper.get(url)
        assert wrapper.get(url, validator=loopback_validator(port)).status_code == 200


def test_head_does_not_follow_redirects_unless_asked():
    routes = {}
    with local_server(routes) as (port, _):
        routes["/"] = reply(status=302, headers={"Location": "/elsewhere"})
        response = advocate.head(
            f"http://127.0.0.1:{port}/", validator=loopback_validator(port)
        )
    assert response.status_code == 302


def test_pools_are_validating_and_carry_the_adapters_validator():
    validator = AddrValidator(port_whitelist={1234})
    adapter = ValidatingHTTPAdapter(validator=validator)
    http_pool = adapter.poolmanager.connection_from_url("http://example.com:1234/")
    https_pool = adapter.poolmanager.connection_from_url("https://example.com/")
    assert isinstance(http_pool, ValidatingHTTPConnectionPool)
    assert isinstance(https_pool, ValidatingHTTPSConnectionPool)
    assert http_pool.conn_kw["validator"] is validator
    assert https_pool.conn_kw["validator"] is validator
    assert http_pool._new_conn()._validator is validator


def test_pools_of_different_adapters_use_their_own_validator():
    first = AddrValidator(port_whitelist={80})
    second = AddrValidator(port_whitelist={81})
    a = ValidatingHTTPAdapter(validator=first).poolmanager.connection_from_url(
        "http://example.com/"
    )
    b = ValidatingHTTPAdapter(validator=second).poolmanager.connection_from_url(
        "http://example.com/"
    )
    assert a._new_conn()._validator is first
    assert b._new_conn()._validator is second


# Hostname blacklist at connection time


def test_a_blacklisted_hostname_is_refused_before_any_lookup():
    calls = []
    with patch("socket.getaddrinfo", fake_dns({}, calls)):
        with pytest.raises(UnacceptableAddressException):
            validating_create_connection(
                ("evil.internal.example", 80),
                validator=AddrValidator(hostname_blacklist=["*.internal.example"]),
            )
    assert calls == []


def test_a_cname_to_a_blacklisted_name_is_refused():
    def getaddrinfo(host, port, family, kind, proto, flags):
        assert flags & socket.AI_CANONNAME
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "db.internal.example",
                ("1.1.1.1", port),
            )
        ]

    with patch("socket.getaddrinfo", getaddrinfo):
        with pytest.raises(UnacceptableAddressException):
            validating_create_connection(
                ("innocent.example.org", 80),
                validator=AddrValidator(hostname_blacklist=["*.internal.example"]),
            )


def test_hostnames_that_cant_be_resolved_safely_are_refused():
    validator = AddrValidator()
    # Either the name is refused outright or the resolver rejects it; what
    # matters is that no connection is made.
    with patch("socket.socket", RecordingSocket):
        with pytest.raises((UnacceptableAddressException, socket.gaierror)):
            validating_create_connection(
                ("evil\x00.example.com", 80), validator=validator
            )
    assert RecordingSocket.connected_to == []


def test_dns_failures_surface_as_the_usual_errors():
    with pytest.raises(socket.gaierror):
        validating_create_connection(("does-not-exist.invalid", 80))
    with pytest.raises(requests.ConnectionError):
        advocate.get("http://does-not-exist.invalid/", timeout=2)


# Timeouts


def test_attempt_timeout_never_exceeds_what_is_left():
    deadline = time.monotonic() + 10
    assert attempt_timeout(3, deadline) == 3
    assert 9 < attempt_timeout(30, deadline) <= 10
    assert 9 < attempt_timeout(None, deadline) <= 10
    with pytest.raises(socket.timeout):
        attempt_timeout(3, time.monotonic() - 1)


def test_a_connection_deadline_stops_the_attempts():
    dns = fake_dns({"slow.example": ["1.1.1.1", "1.0.0.1"]})
    with patch("socket.getaddrinfo", dns), patch("socket.socket", RecordingSocket):
        with pytest.raises(socket.timeout):
            validating_create_connection(
                ("slow.example", 80), deadline=time.monotonic() - 1
            )
    assert RecordingSocket.connected_to == []


def test_the_next_address_is_tried_when_one_fails_to_connect():
    class FlakySocket(RecordingSocket):
        def connect(self, sockaddr):
            if sockaddr[0] == "1.1.1.1":
                raise ConnectionRefusedError("nope")
            super().connect(sockaddr)

    dns = fake_dns({"two.example": ["1.1.1.1", "1.0.0.1"]})
    with patch("socket.getaddrinfo", dns), patch("socket.socket", FlakySocket):
        validating_create_connection(("two.example", 80), validator=AddrValidator())
    assert RecordingSocket.connected_to == [("1.0.0.1", 80)]


def test_the_connection_timeout_becomes_a_requests_timeout():
    class Unanswered(RecordingSocket):
        def connect(self, sockaddr):
            raise socket.timeout("timed out")

    with patch("socket.socket", Unanswered):
        with pytest.raises(requests.ConnectTimeout):
            advocate.get("http://1.1.1.1/", timeout=1)
