"""The context of a text tells a service which meaning a word has."""

import importlib
import json

import pytest

from shl.engine import LocalizationEngine
from shl.engine.translation import router
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.exceptions import RateLimitExceededError
from shl.engine.translation.memory.memory_manager import MemoryManager
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers.deepl import DeepLAdapter
from shl.engine.translation.providers.local_translator import LocalTranslatorAdapter
from shl.engine.translation.providers.microsoft import MicrosoftTranslatorAdapter
from shl.gui.paths import Paths
from shl.utils.env_loader import get_env_value

gui_preload = importlib.import_module("shl.gui.preload")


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
    ("text", "language", "context", "expected"),
    [
        # Without the context: Okej (correct), Valo (a lamp), Tilaus (a purchase).
        (
            "Right",
            "sv",
            {"component": "menu item", "screen": "text alignment"},
            "Höger",
        ),
        ("Light", "fi", {"component": "option", "screen": "color theme"}, "Vaalea"),
        (
            "Order",
            "fi",
            {"context": "The order in which a list is sorted."},
            "Järjestys",
        ),
    ],
)
def test_deepl_uses_the_context(text, language, context, expected):
    try:
        translated = DeepLAdapter().translate(
            request(text, language, **context)
        )
    except RateLimitExceededError as error:
        pytest.skip(f"DeepL: {error}")

    assert translated == expected


# ----------------------------------------------------------------------
# The program gives the context in ui_text()
# ----------------------------------------------------------------------

SOURCE = """
engine.ui_text("sort", "Order", context="How a list is sorted.")
engine.ui_text("buy", "Order", context="A button that buys the products.")
engine.ui_text("plain", "Order")
engine.ui_text("made", "Order", context=text)
"""


@pytest.fixture
def program(tmp_path, monkeypatch):
    """An engine, and what the services get."""
    calls = []

    def answer(request, *_):
        calls.append((request.text, request.context))
        return f"{request.text} ({request.full_context or '-'})"

    class Memory:
        space_uuid = "space"

        def __init__(self):
            self.entries = []

        def add_memory(self, content, memory_type):
            self.entries.append({"content": content, "uuid": str(len(self.entries))})

        def search(self, *_, **__):
            return self.entries

    memory = Memory()
    manager = MemoryManager()
    monkeypatch.setattr(manager, "_get_private_mymemory", lambda: memory)
    monkeypatch.setattr(router, "_memory_manager", manager)
    monkeypatch.setattr(router, "_translation_cache", TranslationCache(persist=False))
    monkeypatch.setattr(router, "get_provider_priority", lambda **_: ["google"])
    monkeypatch.setattr(router, "GoogleV2Adapter", lambda **_: None)
    monkeypatch.setattr(router, "_counted", lambda *_: None)
    monkeypatch.setattr(router, "_translate_with_processor", answer)
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "app.py").write_text(SOURCE)

    def new_engine():
        return LocalizationEngine("fi", "en", config={"m_translation_enabled": True})

    new_engine.calls = calls
    new_engine.memory = memory
    new_engine.source = tmp_path / "source"
    return new_engine


def test_same_word_is_translated_in_each_context(program):
    engine = program()

    assert engine.ui_text("sort", "Order", context="Sorting.") == "Order (Sorting.)"
    assert engine.ui_text("buy", "Order", context="Buying.") == "Order (Buying.)"
    assert engine.ensure_ui_key("e", "Order", context="Other.") == "Order (Other.)"
    assert engine.ui_text("plain", "Order") == "Order (-)"
    assert engine.ui_text("empty", "Order", context=" ") == "Order (-)"
    assert len(program.calls) == 4


def test_same_context_is_translated_once(program):
    engine = program()
    engine.ui_text("a", "Order", context="Sorting.")
    engine.ui_text("b", "Order", context="Sorting.")

    assert len(program.calls) == 1


def test_memory_tells_the_contexts_apart(program, monkeypatch):
    engine = program()
    engine.ui_text("a", "Order", context="Sorting\nof a list.")
    engine.ui_text("b", "Order")
    monkeypatch.setattr(router, "_translation_cache", TranslationCache(persist=False))

    assert engine.ui_text("c", "Order", context="Sorting\nof a list.") == (
        "Order (Sorting of a list.)"
    )
    assert engine.ui_text("d", "Order") == "Order (-)"
    assert len(program.calls) == 2
    engine.ui_text("e", "Order", context="Buying.")
    assert len(program.calls) == 3
    # An older version of SHL must not take it for an ordinary translation.
    assert "\nGlossary: \nContext: Sorting of a list." in (
        program.memory.entries[0]["content"]
    )
    assert "Context" not in program.memory.entries[1]["content"]


def test_preload_finds_the_contexts_in_the_code(program, caplog):
    engine = program()
    list(engine.preload(source_path=program.source))

    assert engine.ui_text("sort") == "Order (How a list is sorted.)"
    assert engine.ui_text("buy") == "Order (A button that buys the products.)"
    assert engine.ui_text("plain") == "Order (-)"
    assert engine.ui_text("made") == "Order (-)"
    assert "context is not a plain string" in caplog.text


def test_shl_gui_finds_the_contexts_in_the_code(program, tmp_path, monkeypatch):
    monkeypatch.setattr(
        Paths, "app_config_dir", staticmethod(lambda app: tmp_path / app)
    )
    list(gui_preload.preload(program.source, "demo", "fi", "en"))
    texts = json.loads(Paths.app_lang_file("demo", "fi").read_text("utf-8"))

    assert texts["sort"] == "Order (How a list is sorted.)"
    assert texts["plain"] == "Order (-)"


@pytest.mark.parametrize(
    "build",
    [
        lambda q: DeepLAdapter(api_key="test").build_request(q)["context"],
        lambda q: MicrosoftTranslatorAdapter(api_key="test").build_request(q)["body"][
            0
        ]["context"],
        lambda q: LocalTranslatorAdapter().build_request(q)["context"],
    ],
    ids=["deepl", "microsoft", "local"],
)
def test_services_get_the_sentence(build):
    sentence = "How a list is sorted."

    assert build(request("Order", "fi", context=sentence)) == sentence
    assert build(request("Order", "fi", context=sentence, screen="mail")) == (
        f"{sentence} | Screen: mail"
    )
