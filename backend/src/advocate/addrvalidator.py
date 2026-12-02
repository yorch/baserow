"""
Decides which destinations an outgoing HTTP request may reach.

An `AddrValidator` is a plain policy object. It never touches the network
itself: `connection.py` feeds it the records a DNS lookup returned and only
connects to the ones it approves.
"""

import fnmatch
import ipaddress
import re

from .exceptions import ConfigException

try:
    import netifaces
except ImportError:  # pragma: no cover
    netifaces = None

DEFAULT_PORTS = frozenset({80, 8080, 443, 8443, 8000})

# Anycast relays that bridge to the IPv4 internet, never a legitimate target.
_SIXTOFOUR_RELAYS = ipaddress.ip_network("192.88.99.0/24")
# Well known NAT64 prefix, the last four bytes are an IPv4 address.
_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")


def canonicalize_hostname(hostname: str) -> str:
    """Punycode encodes a hostname, lowercasing only the ASCII result."""

    return hostname.encode("idna").lower().decode("ascii")


def local_interface_networks() -> list:
    """The addresses configured on this machine's network interfaces."""

    if netifaces is None:
        raise ConfigException(
            "The netifaces module is needed to detect this machine's addresses."
        )
    found = []
    for interface in netifaces.interfaces():
        by_family = netifaces.ifaddresses(interface)
        for family in (netifaces.AF_INET, netifaces.AF_INET6):
            for entry in by_family.get(family, []):
                address = entry.get("addr", "").split("%")[0]
                if address:
                    found.append(ipaddress.ip_network(address))
    return found


def _is_special_purpose(ip) -> bool:
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip in _SIXTOFOUR_RELAYS
    )


class AddrValidator:
    """
    :param ip_blacklist: Networks that are never allowed.
    :param ip_whitelist: Networks that are always allowed, overriding every
        other IP rule, including the blacklist.
    :param port_whitelist: When set, only these ports are allowed. Defaults to
        `DEFAULT_PORTS` if neither port list is given.
    :param port_blacklist: Ports that are never allowed.
    :param hostname_blacklist: Compiled regexes, or glob strings, hostnames
        must not match. They are applied to the requested name and to the
        canonical name its DNS record reports.
    :param allow_ipv6: IPv6 is refused entirely unless this is set.
    :param allow_teredo: Also needed for Teredo addresses, which tunnel IPv4.
    :param allow_6to4: Also needed for 6to4 addresses, which tunnel IPv4.
    :param allow_dns64: Also needed for addresses under the NAT64 prefix.
    :param autodetect_local_addresses: Refuse the machine's own interface
        addresses, whatever range they are in.
    """

    DEFAULT_PORT_WHITELIST = set(DEFAULT_PORTS)

    def __init__(
        self,
        ip_blacklist=None,
        ip_whitelist=None,
        port_whitelist=None,
        port_blacklist=None,
        hostname_blacklist=None,
        allow_ipv6=False,
        allow_teredo=False,
        allow_6to4=False,
        allow_dns64=False,
        autodetect_local_addresses=True,
    ):
        if not port_whitelist and not port_blacklist:
            port_whitelist = set(DEFAULT_PORTS)
        self.ip_blacklist = ip_blacklist or set()
        self.ip_whitelist = ip_whitelist or set()
        self.port_whitelist = port_whitelist or set()
        self.port_blacklist = port_blacklist or set()
        self.hostname_blacklist = hostname_blacklist or set()
        self.allow_ipv6 = allow_ipv6
        self.allow_teredo = allow_teredo
        self.allow_6to4 = allow_6to4
        self.allow_dns64 = allow_dns64
        self.autodetect_local_addresses = autodetect_local_addresses

    def current_local_addresses(self) -> list:
        """Looked up on every call: interfaces can change while we run."""

        if self.autodetect_local_addresses:
            return local_interface_networks()
        return []

    # IP addresses

    def is_ip_allowed(self, ip, local_addresses=None) -> bool:
        if not isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
            ip = ipaddress.ip_address(ip)
        if local_addresses is None:
            local_addresses = self.current_local_addresses()

        if any(ip in network for network in self.ip_whitelist):
            return True
        if any(ip in network for network in self.ip_blacklist):
            return False
        if any(ip in network for network in local_addresses):
            return False

        if ip.version == 6:
            if not self.allow_ipv6:
                return False
            embedded = self._embedded_ipv4_addresses(ip)
            if embedded is None:
                return False
            # An IPv6 address that wraps an IPv4 one is only as acceptable as
            # the IPv4 address it wraps.
            if not all(
                self.is_ip_allowed(inner, local_addresses) for inner in embedded
            ):
                return False
            if ip.is_site_local:
                return False

        return not _is_special_purpose(ip)

    def _embedded_ipv4_addresses(self, ip):
        """
        The IPv4 addresses an IPv6 address stands for, `[]` if it is a native
        one, or `None` if it is a tunnelling form this validator isn't
        configured to accept at all.
        """

        embedded = []
        if ip.ipv4_mapped:
            embedded.append(ip.ipv4_mapped)
        if ip.sixtofour:
            if not self.allow_6to4:
                return None
            embedded.append(ip.sixtofour)
        if ip.teredo:
            if not self.allow_teredo:
                return None
            embedded.extend(ip.teredo)  # (server, client)
        if ip in _NAT64_PREFIX:
            if not self.allow_dns64:
                return None
            embedded.append(ipaddress.IPv4Address(ip.packed[-4:]))
        return embedded

    # Hostnames

    @staticmethod
    def _compile(pattern):
        if isinstance(pattern, str):
            # A string is a glob, so that nobody has to know the dots of a
            # hostname are special in a regex.
            return re.compile(fnmatch.translate(canonicalize_hostname(pattern)))
        return pattern

    def is_hostname_allowed(self, hostname: str) -> bool:
        try:
            canonical = canonicalize_hostname(hostname)
        except UnicodeError:
            return False
        # Whatever resolves the name may stop reading at a NUL byte, so match
        # what it would see as well as the whole string.
        candidates = {canonical.strip("."), canonical.split("\x00")[0].strip(".")}
        for pattern in self.hostname_blacklist:
            regex = self._compile(pattern)
            if any(regex.match(candidate) for candidate in candidates):
                return False
        return True

    # Resolved records

    def is_addrinfo_allowed(self, addrinfo, local_addresses=None) -> bool:
        """
        :param addrinfo: A `socket.getaddrinfo` record. When a hostname
            blacklist is set it has to carry the canonical name (resolve with
            `AI_CANONNAME`), otherwise it is refused.
        """

        _family, _type, _proto, canonical_name, sockaddr = addrinfo
        address, port = sockaddr[0], sockaddr[1]

        if self.port_whitelist and port not in self.port_whitelist:
            return False
        if port in self.port_blacklist:
            return False
        if self.hostname_blacklist and not (
            canonical_name and self.is_hostname_allowed(canonical_name)
        ):
            return False
        return self.is_ip_allowed(str(address).split("%")[0], local_addresses)
