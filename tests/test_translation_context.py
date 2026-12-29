"""The context of a text tells a service which meaning a word has."""

import pytest

from shl.engine.translation.exceptions import RateLimitExceededError
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers.deepl import DeepLAdapter
from shl.utils.env_loader import get_env_value


def request(text, language, **context):
    return TranslationRequest(
        text=text, source_lang="en", target_lang=language, **context
    )


def test_deepl_gets_the_context_apart_from_the_text():
    payload = DeepLAdapter(api_key="test").build_request(
        request("Right", "sv", component="menu item", screen="text alignment")
    )

    assert payload["text"] == ["Right"]
    assert payload["context"] == "Screen: text alignment | Component: menu item"


def test_deepl_gets_no_empty_context():
    payload = DeepLAdapter(api_key="test").build_request(request("Right", "sv"))

    assert "context" not in payload


@pytest.mark.live
@pytest.mark.skipif(
    not get_env_value("DEEPL_API_KEY"),
    reason="calls the real service and needs DEEPL_API_KEY",
)
@pytest.mark.parametrize(
    ("text", "language", "component", "screen", "expected"),
    [
        # Without the context: Okej (correct), Valo (a lamp), Tilaus (a purchase).
        ("Right", "sv", "menu item", "text alignment", "Höger"),
        ("Light", "fi", "option", "color theme", "Vaalea"),
        ("Order", "fi", "label", "list sorting", "Järjestys"),
    ],
)
def test_deepl_uses_the_context(text, language, component, screen, expected):
    try:
        translated = DeepLAdapter().translate(
            request(text, language, component=component, screen=screen)
        )
    except RateLimitExceededError as error:
        pytest.skip(f"DeepL: {error}")

    assert translated == expected
