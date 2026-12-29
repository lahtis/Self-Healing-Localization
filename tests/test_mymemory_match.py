"""MyMemory answers with the translation of another text if it has no better."""

import io
import json

import pytest

from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    NoTranslationError,
    TranslationError,
)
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


def test_mymemory_is_not_asked_again(answer, monkeypatch):
    requests = answer("Tallenna", 0.62)
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **_: ["mymemory"]
    )
    monkeypatch.setattr(router, "get_provider_retry", lambda _: 3)
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **_: None
    )
    monkeypatch.setattr(
        router.language_parser,
        "get_provider_code",
        lambda language, service: {"eng": "en", "fin": "fi"}[language],
    )

    with pytest.raises(TranslationError):
        router.translate_text_with_metadata(
            text="Save changes",
            target_lang="fin",
            source_lang="eng",
            use_cache=False,
        )

    assert len(requests) == 1
