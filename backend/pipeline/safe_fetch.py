"""
Keep requests from reaching private addresses when the URL came from a web page or an agent.

guard_session(session) checks the address of every connection the session opens, redirects
included, and connects to exactly the address it checked. Checking the URL alone is not
enough: the name can resolve differently the second time, and URL parsers disagree on hosts.
read_capped limits how much of a response is read, and for how long.
"""

import ipaddress
import socket
import time

from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_V4_COMPAT = ipaddress.ip_network("::/96")

MAX_BYTES = 10 * 1024 * 1024
MAX_SECONDS = 60


class UnsafeAddress(Exception):
    """Not an OSError, so urllib3 and requests let it through unwrapped."""


def is_public_ip(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip in _NAT64 or ip in _V4_COMPAT:
            ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


def public_addresses(host, port, resolve=socket.getaddrinfo):
    """Every address host resolves to, in order. Raises UnsafeAddress if any is not public."""
    addrs = list(dict.fromkeys(a[4][0] for a in resolve(host, port)))
    if not addrs or not all(is_public_ip(a) for a in addrs):
        raise UnsafeAddress(host)
    return addrs


class _Guard:
    def _new_conn(self):
        host = self.host
        addrs = public_addresses(host.strip("[]"), self.port)
        try:
            for i, addr in enumerate(addrs):
                self._dns_host = addr
                try:
                    return super()._new_conn()
                except Exception:
                    if i == len(addrs) - 1:
                        raise
        finally:
            self._dns_host = host   # TLS checks the certificate against the name


class _GuardedHTTPConnection(_Guard, HTTPConnection):
    pass


class _GuardedHTTPSConnection(_Guard, HTTPSConnection):
    pass


class _GuardedHTTPPool(HTTPConnectionPool):
    ConnectionCls = _GuardedHTTPConnection


class _GuardedHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _GuardedHTTPSConnection


class _GuardedAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _GuardedHTTPPool, "https": _GuardedHTTPSPool}


def read_capped(resp, cap, seconds=MAX_SECONDS):
    """(bytes, exceeded): stream the body, stopping once it passes cap bytes. Raises
    TimeoutError after seconds. read1 returns after one network read, so a server that
    trickles bytes can't hold it past the deadline the way a full-chunk read would."""
    buf, deadline = b"", time.monotonic() + seconds
    while chunk := resp.raw.read1(65536, decode_content=True):
        buf += chunk
        if len(buf) > cap:
            return buf, True
        if time.monotonic() > deadline:
            raise TimeoutError(f"body took over {seconds} seconds")
    return buf, False


def guard_session(session):
    for scheme in ("http://", "https://"):
        session.mount(scheme, _GuardedAdapter())
    return session
