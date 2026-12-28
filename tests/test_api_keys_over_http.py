"""The API keys as a server receives them.

A small HTTP server on this computer refuses a request without the right key.
The tests show where SHL puts the key. They do not show that the real service
accepts the request.
"""

import importlib
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from shl.engine.translation.exceptions import TranslationError
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers import libretranslate, local_translator
from shl.engine.translation.providers.local_translator_registry import (
    LocalRegistry,
)
from shl.utils import safe_local_http
from shl.utils.safe_http_common import SafeHTTPError

KEY = "test-key"
REQUEST = TranslationRequest(text="Hello", source_lang="en", target_lang="fi")

ANSWER = {
    "translatedText": "Hei",
    "translations": [{"text": "Hei"}],
    "data": {"translations": [{"translatedText": "Hei"}]},
    "message": {"result": {"translatedText": "Hei"}},
}


@pytest.fixture
def server(monkeypatch):
    """A server that calls ``server.has_key(headers, query, body)``."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            query = parse_qs(urlsplit(self.path).query)
            allowed = self.server.has_key(self.headers, query, body)
            answer = self.server.answer if allowed else {"error": "Invalid API key"}
            data = json.dumps(answer).encode()
            self.send_response(200 if allowed else 403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.answer = ANSWER
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    monkeypatch.setattr(
        safe_local_http, "_ALLOWED_LOCAL_PORTS", {httpd.server_port}
    )
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def _local(monkeypatch, url, api_key):
    monkeypatch.setattr(local_translator, "get_env_value", lambda name: None)
    monkeypatch.setattr(
        local_translator, "get_local_supported_languages", lambda base_url: []
    )
    monkeypatch.setattr(
        local_translator,
        "get_config_value",
        lambda key, default: url if key == "providers.local.url" else default,
    )
    return local_translator.LocalTranslatorAdapter(
        api_key=api_key, registry=LocalRegistry()
    )


def test_local_service_gets_the_key_in_the_body(server, monkeypatch):
    server.has_key = lambda headers, query, body: body.get("api_key") == KEY

    assert _local(monkeypatch, server.url, KEY).translate(REQUEST) == "Hei"


@pytest.mark.parametrize("api_key", [None, "wrong"])
def test_local_service_that_refuses_the_key_is_an_error(
    server, monkeypatch, api_key
):
    monkeypatch.setattr(LocalRegistry, "_shared_status", {})
    server.has_key = lambda headers, query, body: body.get("api_key") == KEY

    with pytest.raises(TranslationError):
        _local(monkeypatch, server.url, api_key).translate(REQUEST)


def _send_to(server):
    """Return a urlopen that sends the request of an adapter to the server."""

    def urlopen(request, timeout=None):
        address = urlsplit(request.full_url)
        copy = urllib.request.Request(
            f"{server.url}{address.path}?{address.query}",
            data=request.data,
            headers=dict(request.header_items()),
            method=request.get_method(),
        )
        try:
            return urllib.request.urlopen(copy, timeout=5)
        except urllib.error.HTTPError as error:
            raise SafeHTTPError(
                "refused",
                kind="http_status",
                status_code=error.code,
                response_body=error.read().decode(),
            ) from error

    return urlopen


def _header(name, value):
    return lambda headers, query, body: headers.get(name) == value


SERVICES = {
    "deepl": (
        "DeepLAdapter",
        {"api_key": KEY},
        _header("Authorization", f"DeepL-Auth-Key {KEY}"),
    ),
    "googlev2": (
        "GoogleV2Adapter",
        {"api_key": KEY},
        lambda headers, query, body: query.get("key") == [KEY],
    ),
    "microsoft": (
        "MicrosoftTranslatorAdapter",
        {"api_key": KEY},
        _header("Ocp-Apim-Subscription-Key", KEY),
    ),
    "papago": (
        "PapagoAdapter",
        {"client_id": "test-id", "client_secret": KEY},
        lambda headers, query, body: (
            headers.get("X-NCP-APIGW-API-KEY-ID"),
            headers.get("X-NCP-APIGW-API-KEY"),
        )
        == ("test-id", KEY),
    ),
    "yandex": (
        "YandexAdapter",
        {"api_key": KEY, "folder_id": "test-folder"},
        _header("Authorization", f"Api-Key {KEY}"),
    ),
}


@pytest.mark.parametrize("service", SERVICES)
def test_service_gets_the_key(server, monkeypatch, service):
    class_name, settings, server.has_key = SERVICES[service]
    module = importlib.import_module(
        f"shl.engine.translation.providers.{service}"
    )
    monkeypatch.setattr(module, "urlopen", _send_to(server))
    if service == "microsoft":
        server.answer = [{"translations": [{"text": "Hei"}]}]

    adapter = getattr(module, class_name)(**settings)
    monkeypatch.setattr(
        adapter.registry,
        "is_pair_supported",
        lambda *args, **kwargs: True,
        raising=False,
    )
    assert adapter.translate(REQUEST) == "Hei"

    # The server really checks the key.
    server.has_key = lambda headers, query, body: False
    with pytest.raises(TranslationError) as error:
        adapter.translate(REQUEST)
    assert KEY not in str(error.value)


def test_libretranslate_gets_the_key_in_the_body(server, monkeypatch):
    server.has_key = lambda headers, query, body: body.get("api_key") == KEY
    monkeypatch.setattr(libretranslate, "urlopen", _send_to(server))

    adapter = libretranslate.LibreTranslateAdapter(api_key=KEY)
    monkeypatch.setattr(
        adapter.registry, "is_pair_supported", lambda *args, **kwargs: True
    )
    assert adapter.translate(REQUEST) == "Hei"
