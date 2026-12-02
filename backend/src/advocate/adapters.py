from requests.adapters import DEFAULT_POOLBLOCK, HTTPAdapter
from urllib3 import PoolManager

from .addrvalidator import AddrValidator
from .connectionpool import (
    ValidatingHTTPConnectionPool,
    ValidatingHTTPSConnectionPool,
)
from .exceptions import ProxyDisabledException


class ValidatingPoolManager(PoolManager):
    """
    A pool manager whose pools hand their validator to every connection they
    open. One manager serves one adapter and so one validator, which is why
    the validator doesn't have to be part of the pool key.
    """

    def __init__(self, *args, validator=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.validator = validator or AddrValidator()
        self.pool_classes_by_scheme = {
            "http": ValidatingHTTPConnectionPool,
            "https": ValidatingHTTPSConnectionPool,
        }

    def _new_pool(self, scheme, host, port, request_context=None):
        pool = super()._new_pool(scheme, host, port, request_context=request_context)
        # `conn_kw` is what a pool passes on to each connection it creates.
        pool.conn_kw["validator"] = self.validator
        return pool


class ValidatingHTTPAdapter(HTTPAdapter):
    """
    An adapter that only connects to destinations its validator allows. Every
    request it sends, redirect hops included, goes through a new validation.
    """

    __attrs__ = HTTPAdapter.__attrs__ + ["_validator"]

    def __init__(self, *args, validator=None, **kwargs):
        self._validator = validator or AddrValidator()
        super().__init__(*args, **kwargs)

    def init_poolmanager(
        self, connections, maxsize, block=DEFAULT_POOLBLOCK, **pool_kwargs
    ):
        self._pool_connections = connections
        self._pool_maxsize = maxsize
        self._pool_block = block
        self.poolmanager = ValidatingPoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            validator=self._validator,
            **pool_kwargs,
        )

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        raise ProxyDisabledException("Proxies can't be used with a validating adapter")
