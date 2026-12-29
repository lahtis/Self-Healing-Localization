"""Answers of MyMemory that are wrong or need cleaning."""

import io
import json

import pytest

from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    NoTranslationError,
    TranslationError,
)
from shl.engine.translation.html import decode_entities
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers import mymemory


@pytest.fixture
def answer(monkeypatch):
    """Sets the answer of MyMemory and returns the requests to it."""
    requests = []

    def set_answer(text, match):
        def urlopen(request, timeout):
            requests.append(request)
            response = io.BytesIO(
                json.dumps(
                    {
                        "responseStatus": 200,
                        "responseData": {"translatedText": text, "match": match},
                    }
                ).encode()
            )
            response.headers = {}
            return response

        monkeypatch.setattr(mymemory, "urlopen", urlopen)
        return requests

    return set_answer


def translate():
    return mymemory.MyMemoryAdapter().translate(
        TranslationRequest(
            text="Save changes", source_lang="en", target_lang="fi"
        )
    )


@pytest.mark.parametrize("match", [0.85, 0.99, 1, "0.85"])
def test_good_match_is_accepted(answer, match):
    answer("Tallenna muutokset", match)
    assert translate() == "Tallenna muutokset"


@pytest.mark.parametrize(
    "text, match",
    [
        ("Tallenna", 0.84),
        ("Tallenna", 0.62),
        ("Tallenna", 0.39),
        ("Tallenna", None),
        (None, None),
        ("", 0.99),
    ],
)
def test_translation_of_another_text_is_refused(answer, text, match):
    answer(text, match)

    with pytest.raises(NoTranslationError):
        translate()


@pytest.fixture
def only_mymemory(monkeypatch):
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **_: ["mymemory"]
    )
    monkeypatch.setattr(router, "get_provider_retry", lambda _: 3)
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **_: None
    )
    monkeypatch.setattr(
        router._memory_manager, "store_translation", lambda **_: None
    )
    monkeypatch.setattr(
        router.language_parser,
        "get_provider_code",
        lambda language, service: {"eng": "en", "fin": "fi"}[language],
    )


def route(text):
    return router.translate_text_with_metadata(
        text=text,
        target_lang="fin",
        source_lang="eng",
        use_cache=False,
    ).translated_text


def test_mymemory_is_not_asked_again(answer, only_mymemory):
    requests = answer("Tallenna", 0.62)

    with pytest.raises(TranslationError):
        route("Save changes")

    assert len(requests) == 1


def test_entities_of_a_plain_text_are_decoded(answer, only_mymemory):
    answer("Demat deoc&#39;h", 0.85)
    assert route("Hello") == "Demat deoc'h"


def test_entities_of_html_are_kept(answer, only_mymemory):
    answer("Demat deoc&#39;h", 0.85)
    assert route("<b>Hello</b>") == "<b>Demat deoc&#39;h</b>"


@pytest.mark.parametrize(
    "original, translated, expected",
    [
        ("Save", "c&apos;hemmoù &amp; &quot;x&quot;", "c'hemmoù & \"x\""),
        ("Check", "Tarkista.&#x09;", "Tarkista."),
        ("Check ", "Tarkista&#9; ", "Tarkista "),
        ("a < b", "a &lt; b", "a < b"),
        ("Size", "Koko &koon &unknown;", "Koko &koon &unknown;"),
        # The original is HTML or tells about an entity.
        ("Tom &amp; Jerry", "Tom &amp; Jerry", "Tom &amp; Jerry"),
        ("<i>It</i>", "<i>&#39;</i>", "<i>&#39;</i>"),
        # The answer must not become markup.
        ("Save", "&lt;script&gt;", "&lt;script&gt;"),
        ("Save", "&#60;b&#62;", "&#60;b&#62;"),
        ("Save", "&amp;lt;b&amp;gt;", "&lt;b&gt;"),
    ],
)
def test_decoding(original, translated, expected):
    assert decode_entities(original, translated) == expected
