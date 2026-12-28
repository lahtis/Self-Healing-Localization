"""
Tests for SHL Router HTML policy handling.
"""

import pytest

from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers.deepl import DeepLAdapter
from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    ServiceUnavailableError,
)


def test_provider_html_policy_deny() -> None:
    """Provider denying HTML should return False."""
    original_use_policy = router._USE_POLICY

    try:
        router._USE_POLICY = True

        result = router.get_provider_html_policy(
            "mymemory"
        )

        assert result is False

    finally:
        router._USE_POLICY = original_use_policy


def test_provider_html_policy_allow() -> None:
    """Provider explicitly allowing HTML should return True."""
    original_use_policy = router._USE_POLICY

    try:
        router._USE_POLICY = True

        result = router.get_provider_html_policy(
            "google"
        )

        assert result is True

    finally:
        router._USE_POLICY = original_use_policy


def test_provider_html_policy_case_insensitive() -> None:
    """Provider names should be matched case-insensitively."""
    original_use_policy = router._USE_POLICY

    try:
        router._USE_POLICY = True

        result = router.get_provider_html_policy(
            "Google"
        )

        assert result is True

    finally:
        router._USE_POLICY = original_use_policy


def test_provider_html_policy_unknown_provider() -> None:
    """Unknown providers should have no explicit HTML policy."""
    original_use_policy = router._USE_POLICY

    try:
        router._USE_POLICY = True

        result = router.get_provider_html_policy(
            "unknown_provider"
        )

        assert result is None

    finally:
        router._USE_POLICY = original_use_policy


def test_provider_html_policy_disabled() -> None:
    """Disabled PolicyManager should return no explicit policy."""
    original_use_policy = router._USE_POLICY

    try:
        router._USE_POLICY = False

        result = router.get_provider_html_policy(
            "mymemory"
        )

        assert result is None

    finally:
        router._USE_POLICY = original_use_policy


def test_blacklisted_deepl_pair_skips_adapter(monkeypatch) -> None:
    """A rejected DeepL pair must not construct an adapter again."""
    original_priority = router.get_provider_priority
    original_adapter = router.DeepLAdapter

    class UnexpectedAdapter:
        def __init__(self, *args, **kwargs):
            raise AssertionError("blacklisted DeepL pair reached adapter")

    monkeypatch.setattr(
        router.language_parser,
        "_provider_cache",
        {"providers": {"deepl": ["en", "zh", "zh-hans", "zh-hant"]}},
    )

    source_provider_lang = router.language_parser.get_provider_code(
        "en",
        "deepl",
    )
    target_provider_lang = router.language_parser.get_provider_code(
        "zh-cn",
        "deepl",
    )

    assert source_provider_lang is not None
    assert target_provider_lang is not None

    router._deepl_registry.clear_blacklist()
    router._deepl_registry.mark_pair_unsupported(
        source_provider_lang,
        target_provider_lang,
    )
    router.get_provider_priority = lambda **kwargs: ["deepl"]
    router.DeepLAdapter = UnexpectedAdapter

    try:
        try:
            router.translate_text_with_metadata(
                "Guestbook",
                target_lang="zh-cn",
                source_lang="en",
                max_retries=1,
            )
        except LanguageNotSupportedError:
            pass
        else:
            raise AssertionError("expected no available translation service")
    finally:
        router.get_provider_priority = original_priority
        router.DeepLAdapter = original_adapter
        router._deepl_registry.clear_blacklist()


def test_translate_with_processor_denies_html() -> None:
    """HTML-denying providers must receive text without HTML markup."""
    received: list[str] = []

    def translator(request: TranslationRequest) -> str:
        received.append(request.text)
        return request.text.upper()

    request = TranslationRequest(
        text="<p>Hello</p>",
        source_lang="en",
        target_lang="fi",
        html_format=True,
    )

    result = router._translate_with_processor(
        request,
        translator,
        False,
    )

    assert result == "<p>HELLO</p>"
    assert received == ["Hello"]


def test_translate_with_processor_allows_html() -> None:
    """HTML-accepting providers must receive the original HTML."""
    received: list[str] = []

    def translator(request: TranslationRequest) -> str:
        received.append(request.text)
        return request.text.upper()

    request = TranslationRequest(
        text="<p>Hello</p>",
        source_lang="en",
        target_lang="fi",
        html_format=True,
    )

    result = router._translate_with_processor(
        request,
        translator,
        True,
    )

    assert result == "<P>HELLO</P>"
    assert received == ["<p>Hello</p>"]


def test_translate_with_processor_undefined_policy_detects_html() -> None:
    """Undefined policy must protect HTML even without html_format."""
    received: list[str] = []

    def translator(request: TranslationRequest) -> str:
        received.append(request.text)
        return request.text.upper()

    request = TranslationRequest(
        text="<p>Hello</p>",
        source_lang="en",
        target_lang="fi",
        html_format=False,
    )

    result = router._translate_with_processor(
        request,
        translator,
        None,
    )

    assert result == "<p>HELLO</p>"
    assert received == ["Hello"]


def test_translate_with_processor_undefined_policy_with_html_format() -> None:
    """Undefined policy must process HTML when html_format is enabled."""
    received: list[str] = []

    def translator(request: TranslationRequest) -> str:
        received.append(request.text)
        return request.text.upper()

    request = TranslationRequest(
        text="<p>Hello</p>",
        source_lang="en",
        target_lang="fi",
        html_format=True,
    )

    result = router._translate_with_processor(
        request,
        translator,
        None,
    )

    assert result == "<p>HELLO</p>"
    assert received == ["Hello"]


def test_translate_with_processor_protects_placeholders_by_default() -> None:
    """A lost placeholder is retried once, then the original is kept."""
    received: list[str] = []

    def translator(request) -> str:
        received.append(request.text)
        return "Сохранено:"

    request = TranslationRequest(
        text="Saved: {}",
        source_lang="en",
        target_lang="ru",
    )

    result = router._translate_with_processor(
        request,
        translator,
        False,
    )

    assert result == "Saved: {}"
    assert len(received) == 2
    assert "{}" not in received[0]
    assert received[1] == "Saved: {}"


@pytest.mark.parametrize("html_policy", [True, False, None])
def test_style_id_reaches_the_deepl_api(monkeypatch, html_policy) -> None:
    """A style set on the request is part of the DeepL payload."""
    payloads: list[dict] = []

    def fake_call(self, payload, request):
        payloads.append(payload)
        return "Tallenna"

    monkeypatch.setattr(router.DeepLAdapter, "_call_api", fake_call)
    monkeypatch.setattr(
        router, "get_provider_html_policy", lambda provider: html_policy
    )
    monkeypatch.setattr(
        router._deepl_registry, "is_pair_supported", lambda *pair: True
    )
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **kwargs: ["deepl"]
    )
    monkeypatch.setattr(
        router.language_parser,
        "_provider_cache",
        {"providers": {"deepl": ["en", "fi"]}},
    )
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **kwargs: None
    )
    monkeypatch.setattr(
        router._memory_manager, "store_translation", lambda **kwargs: None
    )

    result = router.translate_text_with_metadata(
        "Save",
        target_lang="fi",
        source_lang="en",
        use_cache=False,
        deepl_key="test-key",
        max_retries=1,
        request=TranslationRequest(
            text="Save",
            source_lang="en",
            target_lang="fi",
            style_id="style-1",
        ),
    )

    assert result.source == "deepl"
    assert [payload.get("style_id") for payload in payloads] == ["style-1"]


HTML_PROVIDERS = {
    "deepl": "DeepLAdapter",
    "google": "GoogleV2Adapter",
    "libretranslate": "LibreTranslateAdapter",
    "microsoft_translator": "MicrosoftTranslatorAdapter",
    "yandex": "YandexAdapter",
}


@pytest.fixture
def translate_with(monkeypatch):
    """Translate through one provider that accepts HTML, with a fake reply."""

    def run(service, reply, text):
        sent: list[TranslationRequest] = []

        class FakeAdapter:
            def __init__(self, **kwargs):
                pass

            def translate(self, request):
                sent.append(request)
                return reply(request.text)

        monkeypatch.setattr(router, HTML_PROVIDERS[service], FakeAdapter)
        monkeypatch.setattr(
            router, "get_provider_priority", lambda **kwargs: [service]
        )
        monkeypatch.setattr(
            router, "get_provider_html_policy", lambda provider: True
        )
        monkeypatch.setattr(
            router._deepl_registry, "is_pair_supported", lambda *pair: True
        )
        monkeypatch.setattr(
            router.language_parser,
            "_provider_cache",
            {"providers": {service: ["en", "fi"]}},
        )
        monkeypatch.setattr(
            router._memory_manager, "search_translation", lambda **kwargs: None
        )
        monkeypatch.setattr(
            router._memory_manager, "store_translation", lambda **kwargs: None
        )
        monkeypatch.setattr(router, "detect_language", lambda *a, **k: [])

        result = router.translate_text_with_metadata(
            text,
            target_lang="fi",
            source_lang="en",
            use_cache=False,
            max_retries=1,
        )
        return result.translated_text, sent

    return run


@pytest.mark.parametrize("service", HTML_PROVIDERS)
def test_html_provider_gets_markup_but_not_placeholder_names(
    translate_with, service
) -> None:
    translated, sent = translate_with(
        service,
        lambda text: text.replace("Hello", "Hei").replace("name", "nimi"),
        '<a href="{url}">Hello {name}</a>',
    )

    assert translated == '<a href="{url}">Hei {name}</a>'
    assert len(sent) == 1
    assert sent[0].html_format is True
    assert sent[0].text.startswith('<a href="')
    assert "{name}" not in sent[0].text


@pytest.mark.parametrize("service", HTML_PROVIDERS)
def test_html_provider_result_without_the_placeholder_is_rejected(
    translate_with, service
) -> None:
    with pytest.raises(ServiceUnavailableError):
        translate_with(service, lambda text: "Hei", "Hello {name}")


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"glossary_id": "deepl-1"}, "deepl-1"),
        ({"glossary": {"id": "shared-1"}}, "shared-1"),
        ({"glossary_id": "deepl-1", "glossary": {"id": "shared-1"}}, "deepl-1"),
        ({"glossary": {"Save": "Tallenna"}}, None),
        ({}, None),
    ],
)
def test_deepl_payload_glossary_id(fields, expected) -> None:
    """glossary_id is DeepL's own field, so it wins over a shared id."""
    request = TranslationRequest(
        text="Save", source_lang="en", target_lang="fi", **fields
    )

    payload = DeepLAdapter(api_key="test-key").build_request(request)

    assert payload.get("glossary_id") == expected


def test_translation_without_the_glossary_is_not_reused(monkeypatch) -> None:
    """Each glossary has its own cached translation."""
    calls: list[str | None] = []

    class FakeAdapter:
        def __init__(self, **kwargs):
            pass

        def translate(self, request):
            calls.append(request.glossary_id)
            return f"Tallenna {request.glossary_id}"

    monkeypatch.setattr(router, "LibreTranslateAdapter", FakeAdapter)
    monkeypatch.setattr(
        router, "_translation_cache", TranslationCache(persist=False)
    )
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **kwargs: ["libretranslate"]
    )
    monkeypatch.setattr(
        router.language_parser,
        "_provider_cache",
        {"providers": {"libretranslate": ["en", "fi"]}},
    )
    searched: list[str] = []
    stored: list[str] = []
    monkeypatch.setattr(
        router._memory_manager,
        "search_translation",
        lambda **kwargs: searched.append(kwargs["glossary"]),
    )
    monkeypatch.setattr(
        router._memory_manager,
        "store_translation",
        lambda **kwargs: stored.append(kwargs["glossary"]),
    )

    def translate(glossary_id):
        return router.translate_text(
            "Save",
            target_lang="fi",
            source_lang="en",
            max_retries=1,
            request=TranslationRequest(
                text="Save",
                source_lang="en",
                target_lang="fi",
                glossary_id=glossary_id,
            ),
        )

    results = [translate(value) for value in (None, "g1", "g2", "g1")]

    assert results == ["Tallenna None", "Tallenna g1", "Tallenna g2", "Tallenna g1"]
    assert calls == [None, "g1", "g2"]
    assert len(set(searched)) == 3
    assert stored == searched


def test_memory_search_gets_the_placeholder_syntax(monkeypatch) -> None:
    received: list[dict] = []

    def search(**kwargs):
        received.append(kwargs)
        return "Hei %NAME%"

    monkeypatch.setattr(router._memory_manager, "search_translation", search)

    result = router.translate_text_with_metadata(
        "Hello %NAME%",
        target_lang="fi",
        source_lang="en",
        use_cache=False,
        placeholder_pattern=r"%[A-Z]+%",
    )

    assert result.source == "translation_memory"
    assert received[0]["placeholder_pattern"] == r"%[A-Z]+%"


@pytest.mark.parametrize(
    "service, adapter, language, code",
    [
        ("deepl", "DeepLAdapter", "nor", "nb"),
        (
            "libretranslate_community",
            "LibreTranslateCommunityAdapter",
            "no",
            "nb",
        ),
        ("microsoft_translator", "MicrosoftTranslatorAdapter", "nor", "nb"),
        ("google", "GoogleV2Adapter", "nb", "no"),
        ("yandex", "YandexAdapter", "nb", "no"),
        ("yandex", "YandexAdapter", "fin", "fi"),
        ("google", "GoogleV2Adapter", "zh-Hant", "zh-Hant"),
    ],
)
def test_provider_gets_its_own_language_code(
    monkeypatch, service, adapter, language, code
) -> None:
    norwegian = "no" if service in ("google", "yandex") else "nb"
    sent: list[TranslationRequest] = []

    class FakeAdapter:
        def __init__(self, **kwargs):
            pass

        def translate(self, request):
            sent.append(request)
            return "Translated"

    monkeypatch.setattr(router, adapter, FakeAdapter)
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **kwargs: [service]
    )
    monkeypatch.setattr(
        router._deepl_registry, "is_pair_supported", lambda *pair: True
    )
    monkeypatch.setattr(
        router.language_parser,
        "_provider_cache",
        {"providers": {service: ["en", "fi", norwegian, "sv"]}},
    )
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **kwargs: None
    )
    monkeypatch.setattr(
        router._memory_manager, "store_translation", lambda **kwargs: None
    )
    monkeypatch.setattr(router, "detect_language", lambda *a, **k: [])

    router.translate_text_with_metadata(
        "Save",
        target_lang=language,
        source_lang="eng",
        use_cache=False,
        max_retries=1,
    )

    assert (sent[0].source_lang, sent[0].target_lang) == ("en", code)


def test_glfm_code_is_used_when_the_provider_list_is_unknown(monkeypatch) -> None:
    monkeypatch.setattr(
        router.language_parser, "_provider_cache", {"providers": {}}
    )
    request = TranslationRequest(
        text="Save", source_lang="eng", target_lang="fin"
    )

    result = router._with_native_codes(request, "google")

    assert (result.source_lang, result.target_lang) == ("en", "fi")


@pytest.mark.parametrize(
    "language, native, expected",
    [
        ("zh-Hant-TW", ["en", "zh-Hans", "zh-Hant"], "zh-Hant"),
        ("zh-Hant", ["en", "zh-CN", "zh-TW"], "zh-TW"),
        ("zh-TW", ["en", "zh-Hans", "zh-Hant"], "zh-Hant"),
    ],
)
def test_provider_gets_the_script_of_the_language(
    monkeypatch, language, native, expected
) -> None:
    monkeypatch.setattr(
        router.language_parser, "_provider_cache", {"providers": {"google": native}}
    )
    request = TranslationRequest(text="File", source_lang="en", target_lang=language)

    assert router._with_native_codes(request, "google").target_lang == expected


@pytest.mark.parametrize(
    "language, codes, expected",
    [
        ("zh-Hant", ["zh-hans", "zh-hant"], "zh-hant"),
        ("zh-Hant", ["zh-hans"], None),
        ("zh-Hant", [], None),
        ("zh", [], "zh"),
    ],
)
def test_local_service_gets_the_script_of_the_language(
    language, codes, expected
) -> None:
    assert router._local_language_code(language, codes) == expected
