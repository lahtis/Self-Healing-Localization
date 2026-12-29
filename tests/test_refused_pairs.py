"""A language pair that a service refuses is avoided for the configured time.

The answers of MyMemory, DeepL and LibreTranslate were copied from the real
services. The codes of Microsoft are from its documentation. Those of Google,
Yandex and Papago have not been compared with the real services.
"""

import importlib
import io
import json
from types import SimpleNamespace

import pytest

from shl.engine.errors import providers as errors
from shl.engine.errors.parser import ErrorParser
from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    TranslationError,
)
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers import (
    libretranslate_community,
    local_translator,
    local_translator_registry,
    microsoft,
    pair_registry,
    yandex,
)
from shl.engine.translation.providers.pair_registry import PairRegistry
from shl.utils.safe_http_common import SafeHTTPError

TTL = 100

LIBRETRANSLATE = {"error": "fi is not supported"}
MYMEMORY = {
    "responseData": {"translatedText": "'FI' IS AN INVALID TARGET LANGUAGE ."},
    "responseDetails": "'FI' IS AN INVALID TARGET LANGUAGE . EXAMPLE: ...",
    "responseStatus": "403",
}

# Service: (module with urlopen, status, answer)
SERVICES = {
    "microsoft_translator": (
        "microsoft",
        400,
        {"error": {"code": 400036, "message": "The target language is not valid."}},
    ),
    "google": (
        "googlev2",
        400,
        {"error": {"code": 400, "message": "Bad language pair: en|fi"}},
    ),
    "yandex": (
        "yandex",
        400,
        {"code": 3, "message": "unsupported target_language_code: fi"},
    ),
    "papago": (
        "papago",
        400,
        {"data": {"status": "FAILED", "errCode": "N2MT06", "errMsg": "x"}},
    ),
    "libretranslate": ("libretranslate", 400, LIBRETRANSLATE),
    "libretranslate_community": (
        "libretranslate_community.libretranslate_community",
        400,
        LIBRETRANSLATE,
    ),
    "mymemory": ("mymemory", 200, MYMEMORY),
}


class Response(io.BytesIO):
    status = 200

    def __init__(self, body):
        super().__init__(body)
        self.headers = {"Content-Type": "application/json"}


@pytest.fixture
def clock(monkeypatch):
    """A clock that the test moves, and 100 seconds as the time to avoid."""
    now = SimpleNamespace(value=1000.0)
    fake = SimpleNamespace(time=lambda: now.value)

    for module in (pair_registry, local_translator_registry):
        monkeypatch.setattr(module, "time", fake)
        monkeypatch.setattr(module, "get_ttl", lambda service: TTL)

    return now


@pytest.fixture
def translate(monkeypatch, clock):
    """Return a function that translates and tells how often it was asked."""
    router.clear_unavailable_cache()
    requests = []

    def run(service, module_name, status, answer):
        module = importlib.import_module(
            f"shl.engine.translation.providers.{module_name}"
        )
        body = json.dumps(answer)

        def urlopen(request, timeout=None):
            requests.append(request)
            if status == 200:
                return Response(body.encode())
            raise SafeHTTPError(
                "refused",
                kind="http_status",
                status_code=status,
                response_body=body,
            )

        monkeypatch.setattr(module, "urlopen", urlopen)
        monkeypatch.setattr(
            router, "get_provider_priority", lambda **kwargs: [service]
        )
        name = "mymemory_iso_639_1" if service == "mymemory" else service
        monkeypatch.setattr(
            router.language_parser,
            "_provider_cache",
            {"providers": {name: ["en", "fi"]}},
        )

        with pytest.raises(LanguageNotSupportedError):
            router.translate_text_with_metadata(
                "Hello",
                target_lang="fin",
                source_lang="eng",
                use_cache=False,
                max_retries=3,
                retry_delay=0,
                microsoft_api_key="key",
                google_api_key="key",
                yandex_api_key="key",
                papago_client_id="id",
                papago_client_secret="key",
            )

        return len(requests)

    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **kwargs: None
    )
    monkeypatch.setattr(router, "detect_language", lambda *a, **k: [])
    monkeypatch.setattr(
        yandex, "get_config_value", lambda *args: "folder"
    )
    community = libretranslate_community.libretranslate_community
    monkeypatch.setattr(
        community, "load_endpoints", lambda: ["http://localhost:5000"]
    )
    monkeypatch.setattr(
        router._community_registry,
        "supported_languages",
        frozenset({"en", "fi"}),
    )
    yield run
    router.clear_unavailable_cache()


@pytest.mark.parametrize(
    "service", [name for name in SERVICES if name != "libretranslate_community"]
)
def test_refused_pair_is_avoided_until_the_time_ends(translate, clock, service):
    settings = SERVICES[service]

    assert translate(service, *settings) == 1

    # A new attempt does not start the time again.
    clock.value += TTL - 1
    assert translate(service, *settings) == 1

    clock.value += 2
    assert translate(service, *settings) == 2


def test_community_remembers_the_refused_pair(translate):
    settings = SERVICES["libretranslate_community"]

    assert translate("libretranslate_community", *settings) == 1
    assert translate("libretranslate_community", *settings) == 1
    assert (
        router.get_unavailable_cache_stats()["blacklisted_libre_community_pairs"]
        == 1
    )


def test_local_avoids_the_pair_after_three_refusals(translate, clock, monkeypatch):
    monkeypatch.setattr(
        local_translator, "get_local_supported_languages", lambda url: []
    )
    settings = ("local_translator", 400, LIBRETRANSLATE)

    for count in (1, 2, 3, 3):
        assert translate("local", *settings) == count

    clock.value += TTL + 1
    assert translate("local", *settings) == 4


def test_time_is_read_when_the_pair_is_refused(monkeypatch, clock):
    class Registry(PairRegistry):
        service = "test"

    registry = Registry()
    monkeypatch.setattr(pair_registry, "get_ttl", lambda service: 0)
    registry.mark_pair_unsupported("en", "fi")
    assert registry.is_pair_supported("en", "fi")

    monkeypatch.setattr(pair_registry, "get_ttl", lambda service: TTL)
    registry.mark_pair_unsupported("EN ", "fi")
    assert not registry.is_pair_supported("en", "fi")
    assert registry.is_pair_supported("fi", "en")


@pytest.mark.parametrize("code", [400019, 400023, 400035, 400036])
def test_every_language_error_of_microsoft_is_recognised(code):
    parser = ErrorParser(provider="microsoft_translator", config=errors.MICROSOFT)
    answer = json.dumps({"error": {"code": code, "message": "x"}})

    assert parser.parse(answer, http_status=400).code.startswith("LANG_")


@pytest.mark.parametrize(
    "failure",
    [
        SafeHTTPError("down", kind="transport"),
        SafeHTTPError("busy", kind="http_status", status_code=503),
        TimeoutError("slow"),
        RuntimeError("unexpected"),
    ],
    ids=["network", "503", "timeout", "unexpected"],
)
def test_microsoft_is_asked_again_after_a_failure(monkeypatch, failure):
    """A short failure does not leave the whole service out."""
    answers = [failure, Response(b'[{"translations": [{"text": "Hei"}]}]')]

    def urlopen(request, timeout=None):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(microsoft, "urlopen", urlopen)
    adapter = microsoft.MicrosoftTranslatorAdapter(
        api_key="key", registry=router._ms_registry
    )
    request = TranslationRequest(text="Hello", source_lang="en", target_lang="fi")

    with pytest.raises(TranslationError):
        adapter.translate(request)

    assert adapter.translate(request) == "Hei"


@pytest.mark.parametrize(
    "config, answer, code",
    [
        (errors.LIBRETRANSLATE, {"error": "xx is not supported"}, "LANG_PAIR_UNSUPPORTED"),
        (errors.LOCAL, {"error": "xx is not supported"}, "LANG_PAIR_UNSUPPORTED"),
        (errors.LIBRETRANSLATE, {"error": "xyz format is not supported"}, "INVALID_REQUEST"),
        (
            errors.DEEPL,
            {"message": "Bad request. Reason: Value for 'target_lang' not supported."},
            "LANG_PAIR_UNSUPPORTED",
        ),
        (errors.DEEPL, {"message": "Bad request."}, "INVALID_REQUEST"),
        (errors.GOOGLE, {"error": {"code": 400, "message": "Invalid Value"}}, "INVALID_REQUEST"),
    ],
)
def test_only_a_refused_language_is_recognised(config, answer, code):
    parser = ErrorParser(provider="test", config=config)

    assert parser.parse(json.dumps(answer), http_status=400).code == code
