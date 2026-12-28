"""Tests for a LibreTranslate service on this computer. No network is used."""

import io
import json
import re

import pytest

from shl.engine.translation import local_languages_cache, router
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    ServiceUnavailableError,
)
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.placeholder import (
    PlaceholderIntegrityError,
    PlaceholderProtector,
)
from shl.engine.translation.providers import libretranslate, local_translator
from shl.engine.translation.providers.libretranslate import (
    LibreTranslateAdapter,
)
from shl.engine.translation.providers.libretranslate_community import (
    LibreTranslateCommunityAdapter,
    libretranslate_community,
)
from shl.engine.translation.providers.libretranslate_registry import (
    LibreTranslateRegistry,
)
from shl.engine.translation.providers.local_translator import (
    LocalTranslatorAdapter,
)
from shl.engine.translation.providers.local_translator_registry import (
    LocalRegistry,
)
from shl.utils.safe_http_common import SafeHTTPError

CODES = ["en", "fi", "nb", "pt-br", "zh-hans"]


@pytest.fixture(autouse=True)
def service(monkeypatch):
    """A local service that records the requests it gets."""
    requests = []

    class Response(io.BytesIO):
        status = 200

    def urlopen(request, timeout):
        payload = json.loads(request.data)
        requests.append(payload)
        text = payload["q"].replace("Hello", "Hei")
        return Response(json.dumps({"translatedText": text}).encode())

    monkeypatch.delenv("LOCAL_TRANSLATOR_API_KEY", raising=False)
    monkeypatch.setattr(local_translator, "get_env_value", lambda name: None)
    monkeypatch.setattr(local_translator, "urlopen", urlopen)
    monkeypatch.setattr(
        local_translator, "get_local_supported_languages", lambda url: CODES
    )
    monkeypatch.setattr(LocalRegistry, "_shared_status", {})
    monkeypatch.setattr(
        router, "get_provider_priority", lambda *args, **kwargs: ["local"]
    )
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **kwargs: None
    )
    monkeypatch.setattr(
        router._memory_manager, "store_translation", lambda **kwargs: None
    )
    return requests


def _translate(text, target):
    return router.translate_text_with_metadata(
        text, target_lang=target, source_lang="eng", use_cache=False
    )


@pytest.mark.parametrize(
    "language, code",
    [("fin", "fi"), ("nor", "nb"), ("zho", "zh-hans"), ("pt-BR", "pt-br")],
)
def test_local_service_works_without_a_key(service, language, code):
    result = _translate("Hello {name}", language)

    assert (result.source, result.translated_text) == ("local", "Hei {name}")
    assert (service[0]["source"], service[0]["target"]) == ("en", code)


def test_key_is_sent_to_a_local_service_that_needs_one(service, monkeypatch):
    monkeypatch.setattr(
        local_translator, "get_env_value", lambda name: " secret "
    )
    _translate("Hello", "fin")

    assert service[0]["api_key"] == "secret"


def test_no_key_field_is_sent_without_a_key(service):
    _translate("Hello", "fin")

    assert "api_key" not in service[0]


def test_field_names_of_the_local_service_can_be_changed(monkeypatch):
    settings = {
        "providers.local.url": "http://localhost:5000",
        "providers.local.request": {"text_field": "text", "api_key_field": "key"}
    }
    sent = []

    def urlopen(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(b'{"translatedText": "Hei"}')

    monkeypatch.setattr(
        local_translator, "get_config_value", lambda key, default: settings.get(key, default)
    )
    monkeypatch.setattr(local_translator, "urlopen", urlopen)

    request = TranslationRequest(text="Hello", source_lang="en", target_lang="fi")
    assert LocalTranslatorAdapter(api_key="secret").translate(request) == "Hei"
    assert (sent[0]["text"], sent[0]["key"]) == ("Hello", "secret")


def test_language_that_the_local_service_lacks_is_not_sent(service):
    with pytest.raises(LanguageNotSupportedError):
        _translate("Hello", "swe")

    assert service == []


def test_stopped_local_service_is_reported_as_unavailable(monkeypatch):
    def urlopen(request, timeout):
        raise SafeHTTPError("Connection refused", kind="transport")

    monkeypatch.setattr(local_translator, "urlopen", urlopen)
    monkeypatch.setattr(local_languages_cache, "urlopen", urlopen)

    url = "http://localhost:5000"
    assert local_languages_cache.fetch_local_languages(url) is None

    with pytest.raises(ServiceUnavailableError):
        LocalTranslatorAdapter().translate(
            TranslationRequest(text="Hello", source_lang="en", target_lang="fi")
        )


@pytest.mark.parametrize(
    "url, layer",
    [
        ("http://localhost:5000/translate", "local"),
        ("https://libretranslate.com/translate", "public"),
        ("http://localhost:22/translate", "public"),
        ("http://192.168.1.5:5000/translate", "public"),
    ],
)
def test_libretranslate_uses_the_http_layer_of_its_address(
    monkeypatch, url, layer
):
    monkeypatch.setattr(
        libretranslate, "safe_local_urlopen", lambda *args, **kw: "local"
    )
    monkeypatch.setattr(
        libretranslate, "safe_urlopen", lambda *args, **kw: "public"
    )

    assert libretranslate.urlopen(libretranslate.Request(url), 5) == layer


LIVE_SERVICES = ["libretranslate", "libretranslate_community", "local"]


@pytest.mark.parametrize("html_format, name", [(True, "html"), (False, "text")])
@pytest.mark.parametrize(
    "adapter", [LibreTranslateAdapter, LibreTranslateCommunityAdapter]
)
def test_html_is_sent_as_html(monkeypatch, adapter, html_format, name):
    url = "http://localhost:5000"
    monkeypatch.setattr(libretranslate_community, "load_endpoints", lambda: [url])
    monkeypatch.setattr(libretranslate, "get_base_url", lambda: url)
    request = TranslationRequest(
        text="Hello", source_lang="en", target_lang="fi", html_format=html_format
    )

    assert adapter().build_request(request)["format"] == name


@pytest.mark.live
@pytest.mark.parametrize("service_name", LIVE_SERVICES)
def test_live_service_on_this_computer(monkeypatch, service_name):
    """All the services use the LibreTranslate on http://localhost:5000."""
    monkeypatch.undo()
    url = "http://localhost:5000"
    codes = local_languages_cache.fetch_local_languages(url)

    if not codes:
        pytest.skip(f"no LibreTranslate at {url}")

    for module in (libretranslate, local_translator):
        monkeypatch.setattr(module, "get_env_value", lambda name: None)
        monkeypatch.setattr(
            module,
            "get_config_value",
            lambda key, default=None: url if key.endswith(".url") else default,
        )

    monkeypatch.setattr(
        local_translator, "get_local_supported_languages", lambda base_url: codes
    )
    monkeypatch.setattr(libretranslate_community, "load_endpoints", lambda: [url])
    monkeypatch.setattr(
        libretranslate_community.LibreTranslateCommunityRegistry,
        "is_pair_supported",
        lambda *args: True,
    )
    monkeypatch.setattr(LocalRegistry, "_shared_status", {})
    adapter = {
        "libretranslate": LibreTranslateAdapter,
        "libretranslate_community": LibreTranslateCommunityAdapter,
        "local": LocalTranslatorAdapter,
    }[service_name]()

    request = TranslationRequest(
        text="Save the file", source_lang="en", target_lang="fi"
    )
    assert adapter.translate(request) == "Tallenna tiedosto"

    if service_name != "local":
        request.text = '<a href="x.html" title="Go">Open the file</a>'
        request.html_format = True
        translated = adapter.translate(request)
        assert translated.startswith('<a href="x.html" title="Go">')
        assert "Open" not in translated


def test_tokens_are_six_different_digits_and_unique():
    protector = PlaceholderProtector(pattern=r"\{[^{}]*\}")
    tokens = re.findall(r"X\d+?(?=X|$)", protector.protect("{a}{b}" * 50))

    assert len(set(tokens)) == 100
    assert all(len(set(token[1:])) == 6 == len(token) - 1 for token in tokens)


def test_original_text_that_looks_like_a_token_is_accepted():
    protector = PlaceholderProtector(pattern=r"%\w+%")
    protected = protector.protect("X123456 %name%")

    protector.validate(protected)
    assert protector.restore(protected) == "X123456 %name%"

    with pytest.raises(PlaceholderIntegrityError):
        protector.validate(protected + " X654321")


def test_spaces_around_html_tags_are_kept(monkeypatch):
    monkeypatch.setattr(router, "get_provider_html_policy", lambda name: False)
    monkeypatch.setattr(
        LocalTranslatorAdapter,
        "translate",
        lambda self, request: request.text.strip().upper(),
    )

    result = _translate("<p>Save <b>all</b> files\n</p>", "fin")

    assert result.translated_text == "<p>SAVE <b>ALL</b> FILES\n</p>"


def test_libretranslate_pair_is_refused_only_after_the_service_refuses_it():
    registry = LibreTranslateRegistry()

    assert registry.is_pair_supported("en", "any-new-code")

    registry.mark_pair_unsupported("en", "any-new-code")
    assert not registry.is_pair_supported("en", "any-new-code")
    assert registry.is_pair_supported("en", "fi")
