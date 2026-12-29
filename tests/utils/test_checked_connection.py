"""SHL connects only to the address that passed the check."""

import http.client
import socket
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from shl.utils import checked_connection, safe_http, safe_local_http
from shl.utils.safe_http_common import SafeHTTPError

PUBLIC = "8.8.8.8"
OTHER_PUBLIC = "1.1.1.1"


@pytest.fixture
def dns(monkeypatch):
    """Answers of the DNS server, one list of addresses for each lookup.

    The last answer is repeated. An address is always itself.
    """
    answers = []

    def getaddrinfo(host, port, *args, **kwargs):
        if host.replace(".", "").isdigit():
            addresses = [host]
        else:
            addresses = answers.pop(0) if len(answers) > 1 else answers[0]

        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
            for ip in addresses
        ]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return answers


@pytest.fixture
def connected(monkeypatch):
    """The addresses that SHL tried to connect to. None of them answers."""
    addresses = []

    class Socket(socket.socket):
        def connect(self, address):
            addresses.append(address)
            raise ConnectionRefusedError("refused")

    monkeypatch.setattr(socket, "socket", Socket)
    return addresses


@pytest.fixture
def server():
    """An HTTP server on this computer that remembers the Host header."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.hosts.append(self.headers["Host"])
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.hosts = []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_public_name_that_changes_to_an_internal_address_is_refused(
    dns, connected
):
    dns += [[PUBLIC], ["127.0.0.1"]]

    with pytest.raises(SafeHTTPError) as error:
        safe_http.safe_urlopen("https://rebind.example/")

    assert error.value.kind == "security"
    assert connected == []


def test_local_name_that_changes_to_a_public_address_is_refused(dns, connected):
    dns += [["10.0.0.5"], [PUBLIC]]

    with pytest.raises(SafeHTTPError) as error:
        safe_local_http.safe_local_urlopen("http://libretranslate.internal:5000/")

    assert error.value.kind == "security"
    assert connected == []


def test_name_is_not_looked_up_after_the_check(dns, connected):
    """The third answer would be used if the socket looked up the name."""
    dns += [[PUBLIC], [PUBLIC], ["127.0.0.1"]]

    with pytest.raises(SafeHTTPError) as error:
        safe_http.safe_urlopen("https://rebind.example/")

    assert error.value.kind == "transport"
    assert connected == [(PUBLIC, 443)]


def test_every_checked_address_is_tried(dns, connected):
    dns += [[PUBLIC, OTHER_PUBLIC]]

    with pytest.raises(SafeHTTPError):
        safe_http.safe_urlopen("https://two.example:8443/")

    assert connected == [(PUBLIC, 8443), (OTHER_PUBLIC, 8443)]


def test_server_gets_the_host_name(dns, server, monkeypatch):
    port = server.server_port
    monkeypatch.setattr(safe_local_http, "_ALLOWED_LOCAL_PORTS", {port})
    dns += [["127.0.0.1"]]

    with safe_local_http.safe_local_urlopen(
        f"http://libretranslate.internal:{port}/"
    ) as response:
        assert response.read() == b"ok"

    assert server.hosts == [f"libretranslate.internal:{port}"]


def test_certificate_is_checked_with_the_host_name(dns, server, monkeypatch):
    """The TLS layer gets the name, although the socket got an address."""
    names = []

    class Context:
        def wrap_socket(self, sock, server_hostname=None, **kwargs):
            names.append((sock.getpeername()[0], server_hostname))
            sock.close()
            raise ConnectionResetError("no TLS here")

    dns += [["127.0.0.1"]]
    connection = checked_connection._CheckedHTTPSConnection(
        "name.example",
        server.server_port,
        lookup=safe_local_http._internal_addresses,
    )
    monkeypatch.setattr(connection, "_context", Context())

    with pytest.raises(ConnectionResetError):
        connection.connect()

    assert names == [("127.0.0.1", "name.example")]


def test_unchecked_connection_is_closed(server, monkeypatch):
    """If http.client opens the socket another way, SHL must not go on."""

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port))

    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    connection = checked_connection._CheckedHTTPConnection(
        "127.0.0.1", server.server_port, lookup=lambda host, port: []
    )

    with pytest.raises(SafeHTTPError, match="not checked"):
        connection.connect()

    assert connection.sock is None


def test_proxy_of_the_user_is_allowed(server):
    """The address of a proxy is internal, and the user has chosen it."""
    connection = checked_connection._CheckedHTTPConnection(
        "127.0.0.1", server.server_port, lookup=lambda host, port: []
    )
    connection.set_tunnel("name.example", 443)

    # The server does not know CONNECT, so it was reached.
    with pytest.raises(OSError, match="Tunnel connection failed: 501"):
        connection.connect()


def test_local_path_never_uses_a_proxy():
    handlers = safe_local_http._opener.handlers

    assert not any(
        isinstance(handler, urllib.request.ProxyHandler) and handler.proxies
        for handler in handlers
    )
    assert not any(hasattr(handler, "http_proxy") for handler in handlers)
