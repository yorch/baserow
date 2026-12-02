import ipaddress
import re
import socket

import pytest

from advocate import AddrValidator
from advocate.addrvalidator import canonicalize_hostname


def validator(**kwargs):
    kwargs.setdefault("autodetect_local_addresses", False)
    return AddrValidator(**kwargs)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "127.255.255.254",
        "0.0.0.0",  # noqa: S104
        "10.0.0.1",
        "172.16.5.4",
        "172.31.255.255",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # carrier grade NAT
        "100.100.100.200",
        "192.0.0.1",
        "192.88.99.1",  # 6to4 relay
        "224.0.0.1",
        "239.255.255.250",
        "240.0.0.1",
        "255.255.255.255",
        "198.18.0.1",
        "198.51.100.1",
    ],
)
def test_internal_and_special_ipv4_addresses_are_refused(ip):
    assert not validator().is_ip_allowed(ip)


@pytest.mark.parametrize("ip", ["1.1.1.1", "8.8.8.8", "93.184.216.34", "172.32.0.1"])
def test_public_ipv4_addresses_are_allowed(ip):
    assert validator().is_ip_allowed(ip)


@pytest.mark.parametrize(
    "ip",
    [
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd12:3456::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "::ffff:8.8.8.8",
        "2606:4700:4700::1111",  # public, but IPv6 is off by default
    ],
)
def test_ipv6_is_refused_by_default(ip):
    assert not validator().is_ip_allowed(ip)


@pytest.mark.parametrize(
    "ip",
    [
        "::1",
        "::",
        "fe80::1",
        "fec0::1",  # site local
        "fc00::1",
        "ff02::1",  # multicast
        "::ffff:127.0.0.1",  # IPv4 mapped loopback
        "::ffff:192.168.0.1",
        "::ffff:169.254.169.254",
        "64:ff9b::7f00:1",  # NAT64 wrapping 127.0.0.1, default off
        "2002:7f00:1::1",  # 6to4 wrapping 127.0.0.1, default off
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # teredo, default off
    ],
)
def test_ipv6_special_forms_are_refused_even_when_ipv6_is_on(ip):
    assert not validator(allow_ipv6=True).is_ip_allowed(ip)


def test_public_ipv6_is_allowed_when_enabled():
    assert validator(allow_ipv6=True).is_ip_allowed("2606:4700:4700::1111")


def test_ipv4_mapped_public_address_is_as_acceptable_as_the_wrapped_one():
    v = validator(allow_ipv6=True)
    assert v.is_ip_allowed("::ffff:8.8.8.8")
    assert not v.is_ip_allowed("::ffff:10.0.0.1")


def test_tunnelling_forms_are_checked_against_the_wrapped_address_when_enabled():
    v = validator(allow_ipv6=True, allow_dns64=True, allow_6to4=True)
    assert not v.is_ip_allowed("64:ff9b::7f00:1")
    assert not v.is_ip_allowed("2002:7f00:1::1")
    assert not v.is_ip_allowed("2002:0a00:0001::1")  # 10.0.0.1


def test_the_whitelist_beats_the_blacklist_and_every_other_rule():
    v = validator(
        ip_whitelist={ipaddress.ip_network("10.0.0.5/32")},
        ip_blacklist={ipaddress.ip_network("10.0.0.0/8")},
    )
    assert v.is_ip_allowed("10.0.0.5")
    assert not v.is_ip_allowed("10.0.0.6")


def test_the_blacklist_refuses_public_addresses():
    v = validator(ip_blacklist={ipaddress.ip_network("8.8.8.0/24")})
    assert not v.is_ip_allowed("8.8.8.8")
    assert v.is_ip_allowed("8.8.4.4")


def test_addresses_of_this_machine_are_refused_when_detecting():
    v = AddrValidator(autodetect_local_addresses=True)
    assert not v.is_ip_allowed("127.0.0.1")
    explicit = [ipaddress.ip_network("8.8.8.8/32")]
    assert not v.is_ip_allowed("8.8.8.8", local_addresses=explicit)
    assert v.is_ip_allowed("8.8.4.4", local_addresses=explicit)


def test_ip_objects_are_accepted():
    assert validator().is_ip_allowed(ipaddress.ip_address("1.1.1.1"))
    assert not validator().is_ip_allowed(ipaddress.ip_address("127.0.0.1"))


def record(ip, port=80, canonical_name="", family=socket.AF_INET):
    return (family, socket.SOCK_STREAM, 6, canonical_name, (ip, port))


def test_default_ports_are_a_whitelist():
    v = validator()
    for port in (80, 8080, 443, 8443, 8000):
        assert v.is_addrinfo_allowed(record("1.1.1.1", port))
    for port in (22, 25, 3306, 5432, 6379, 9200):
        assert not v.is_addrinfo_allowed(record("1.1.1.1", port))


def test_a_port_blacklist_replaces_the_default_whitelist():
    v = validator(port_blacklist={25})
    assert v.is_addrinfo_allowed(record("1.1.1.1", 5432))
    assert not v.is_addrinfo_allowed(record("1.1.1.1", 25))


def test_a_port_whitelist_is_honoured():
    v = validator(port_whitelist={1234}, port_blacklist={1235})
    assert v.is_addrinfo_allowed(record("1.1.1.1", 1234))
    assert not v.is_addrinfo_allowed(record("1.1.1.1", 80))
    assert not v.is_addrinfo_allowed(record("1.1.1.1", 1235))


def test_ipv6_records_with_scope_ids_are_parsed():
    v = validator(allow_ipv6=True)
    assert not v.is_addrinfo_allowed(record("fe80::1%eth0", 80, family=socket.AF_INET6))
    assert v.is_addrinfo_allowed(
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700::1", 80, 0, 0))
    )


def test_glob_hostname_patterns():
    v = validator(hostname_blacklist=["*.internal.example.com", "metadata"])
    assert not v.is_hostname_allowed("db.internal.example.com")
    assert not v.is_hostname_allowed("DB.INTERNAL.EXAMPLE.COM")
    assert not v.is_hostname_allowed("metadata")
    assert not v.is_hostname_allowed("metadata.")
    assert v.is_hostname_allowed("example.com")
    # A dot in a glob is a dot, not "any character".
    assert v.is_hostname_allowed("dbXinternal.example.com")


def test_regex_hostname_patterns():
    v = validator(hostname_blacklist=[re.compile(r"(?:www\.)?google\.com")])
    assert not v.is_hostname_allowed("www.google.com")
    assert not v.is_hostname_allowed("google.com")
    assert v.is_hostname_allowed("example.com")


def test_hostname_matching_cannot_be_dodged_with_a_nul_byte_or_trailing_dot():
    v = validator(hostname_blacklist=["internal.example.com"])
    assert not v.is_hostname_allowed("internal.example.com\x00.allowed.org")
    assert not v.is_hostname_allowed("internal.example.com.")


def test_internationalised_hostnames_match_their_punycode_form():
    v = validator(hostname_blacklist=["bücher.example"])
    assert not v.is_hostname_allowed("bücher.example")
    assert not v.is_hostname_allowed("xn--bcher-kva.example")
    assert not v.is_hostname_allowed("BÜCHER.example")
    assert canonicalize_hostname("Bücher.EXAMPLE") == "xn--bcher-kva.example"


def test_unencodable_hostnames_are_refused():
    v = validator(hostname_blacklist=["something"])
    assert not v.is_hostname_allowed("a" * 100 + ".example.com")
    assert not v.is_hostname_allowed("..")


def test_the_canonical_name_is_needed_to_apply_a_hostname_blacklist():
    v = validator(hostname_blacklist=["blocked.example.com"])
    assert not v.is_addrinfo_allowed(record("1.1.1.1", canonical_name=""))
    assert not v.is_addrinfo_allowed(
        record("1.1.1.1", canonical_name="blocked.example.com")
    )
    assert v.is_addrinfo_allowed(record("1.1.1.1", canonical_name="fine.example.com"))
