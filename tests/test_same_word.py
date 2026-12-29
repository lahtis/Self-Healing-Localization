"""A word can be the same in both languages, such as Radio."""

import pytest

from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    NoTranslationError,
    RateLimitExceededError,
    ServiceUnavailableError,
    UnchangedTranslationError,
)

SAME = UnchangedTranslationError("same")


@pytest.fixture
def translate(monkeypatch):
    """Translates with two services that give the answers of the test."""
    saved = []

    class Memory:
        def search_translation(self, **_):
            return None

        def store_translation(self, **options):
            saved.append(options)

    class Cache:
        def get(self, *_):
            return None

        def set(self, *values):
            saved.append(values)

    monkeypatch.setattr(router, "_memory_manager", Memory())
    monkeypatch.setattr(router, "_translation_cache", Cache())
    monkeypatch.setattr(router, "detect_language", lambda *_, **__: [])
    monkeypatch.setattr(router, "_counted", lambda service, *_: service)

    def run(text, google, microsoft):
        answers = {"google": google, "microsoft_translator": microsoft}
        calls = []

        def answer(request, service, policy):
            calls.append(service)
            if isinstance(answers[service], Exception):
                raise answers[service]
            return answers[service]

        monkeypatch.setattr(router, "get_provider_priority", lambda **_: list(answers))
        monkeypatch.setattr(router, "_translate_with_processor", answer)
        result = router.translate_text_with_metadata(
            text,
            "fi",
            "en",
            google_api_key="test",
            microsoft_api_key="test",
            max_retries=2,
            retry_delay=0,
        )
        return result.translated_text, calls, saved

    return run


@pytest.mark.parametrize("same", [SAME, "Radio"])
@pytest.mark.parametrize(
    "other",
    [SAME, NoTranslationError("none"), LanguageNotSupportedError("no")],
)
def test_same_word_is_accepted(translate, same, other):
    text, calls, saved = translate("Radio", same, other)

    assert text == "Radio"
    # Each service is asked once, because the answer would be the same.
    assert calls == ["google", "microsoft_translator"]
    # A service that is turned on later can still give a better translation.
    assert saved == []


def test_translation_of_another_service_is_better(translate):
    text, _, saved = translate("Radio", SAME, "Vastaanotin")

    assert text == "Vastaanotin"
    assert len(saved) == 2


@pytest.mark.parametrize(
    "error", [ServiceUnavailableError("down"), RateLimitExceededError("full")]
)
def test_word_waits_for_a_service_that_could_not_answer(translate, error):
    with pytest.raises(ServiceUnavailableError):
        translate("Radio", SAME, error)


def test_html_text_is_not_accepted(translate):
    with pytest.raises(ServiceUnavailableError):
        translate("<p>Radio</p><p>Open</p>", SAME, SAME)


def test_lost_placeholder_is_not_the_same_word(translate, monkeypatch):
    """The original text is then returned, but it is not a translation."""
    processed = router._translate_with_processor
    translate("Radio", SAME, SAME)

    def answer(request, service, policy):
        return processed(request, lambda _: "Hei", False)

    monkeypatch.setattr(router, "_translate_with_processor", answer)

    with pytest.raises(ServiceUnavailableError):
        router.translate_text_with_metadata(
            "Hello {name}",
            "fi",
            "en",
            google_api_key="test",
            microsoft_api_key="test",
            retry_delay=0,
        )
