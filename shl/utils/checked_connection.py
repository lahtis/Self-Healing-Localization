"""
File: shl/utils/checked_connection.py
License: MIT
Description:
    HTTP connections that connect only to an address that was checked.

    A host name can have a different address every time it is looked up.
    If the name is checked first and looked up again for the connection,
    a hostile DNS server can give a safe address to the check and an
    internal one to the connection (DNS rebinding). Here the name is
    looked up once, when the connection is opened, and the connection is
    made to the addresses that passed the check.

    The certificate and the Host header still use the host name.
"""

import functools
import http.client
import ipaddress
import socket
import ssl
import urllib.request
from collections.abc import Callable
from typing import Any

from .safe_http_common import SafeHTTPError

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

# Returns the addresses of a host and port, or an empty list when the
# host is unknown or any of its addresses is forbidden.
AddressLookup = Callable[[str, int], list[IPAddress]]


class _CheckedMixin:
    """Opens the socket to a checked address instead of the host name."""

    def __init__(self, *args: Any, lookup: AddressLookup, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._lookup = lookup
        self._address_checked = False

        # http.client opens the socket of both HTTP and HTTPS with this.
        self._create_connection = self._open_socket

    def connect(self) -> None:
        super().connect()  # type: ignore[misc]

        # Refuse to continue if http.client opened the socket another way.
        if not self._address_checked:
            self.close()  # type: ignore[attr-defined]
            raise SafeHTTPError(
                "The address of the server was not checked.",
                kind="security",
            )

    def _open_socket(
        self,
        address: tuple[str, int],
        *args: Any,
        **kwargs: Any,
    ) -> socket.socket:
        host, port = address

        if getattr(self, "_tunnel_host", None):
            # The user's proxy, which looks up the name of the server.
            self._address_checked = True
            return socket.create_connection(address, *args, **kwargs)

        addresses = self._lookup(host.lower(), port)

        if not addresses:
            raise SafeHTTPError(
                "The host name has no allowed address.",
                kind="security",
            )

        self._address_checked = True
        error: OSError | None = None

        for ip in addresses:
            try:
                return socket.create_connection(
                    (str(ip), port), *args, **kwargs
                )
            except OSError as exc:
                error = exc

        assert error is not None
        raise error


class _CheckedHTTPConnection(_CheckedMixin, http.client.HTTPConnection):
    """HTTP connection to a checked address."""


class _CheckedHTTPSConnection(_CheckedMixin, http.client.HTTPSConnection):
    """HTTPS connection to a checked address."""


class CheckedHTTPHandler(urllib.request.HTTPHandler):
    """Opens http URLs with a checked address."""

    def __init__(self, lookup: AddressLookup) -> None:
        super().__init__()
        self._connection = functools.partial(
            _CheckedHTTPConnection, lookup=lookup
        )

    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(self._connection, req)


class CheckedHTTPSHandler(urllib.request.HTTPSHandler):
    """Opens https URLs with a checked address."""

    def __init__(self, lookup: AddressLookup, context: ssl.SSLContext) -> None:
        super().__init__(context=context)
        self._connection = functools.partial(
            _CheckedHTTPSConnection, lookup=lookup, context=context
        )

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(self._connection, req)
