from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from .connection import ValidatingHTTPConnection, ValidatingHTTPSConnection


class ValidatingHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = ValidatingHTTPConnection


class ValidatingHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = ValidatingHTTPSConnection
