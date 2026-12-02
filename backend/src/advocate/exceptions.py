class AdvocateException(Exception):
    """Base class for everything this package raises on purpose."""


class UnacceptableAddressException(AdvocateException):
    """The destination of a request is not allowed by the active validator."""


class MountDisabledException(AdvocateException):
    """Adapters can't be swapped on a protected session."""


class ProxyDisabledException(NotImplementedError, AdvocateException):
    """Requests can't be tunnelled through a proxy, since it would do the DNS
    resolution and the connecting where this package can't validate it."""


class ConfigException(AdvocateException):
    """The environment is missing something the validator needs."""
