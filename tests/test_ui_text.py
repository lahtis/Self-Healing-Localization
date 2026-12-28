"""Tests for how LocalizationEngine.ui_text() heals missing keys."""
import json

import pytest

import shl.engine.core as core
from shl.engine.core import LocalizationEngine
from shl.engine.translation.exceptions import LanguageNotSupportedError


@pytest.fixture
def make_engine(tmp_path):
    """Build engines that share one locales folder, like app restarts."""

    def make(lang="fi", base="en", **config):
        return LocalizationEngine(
            lang_code=lang,
            base_lang=base,
            ui_folder=str(tmp_path / "locales"),
            template_folder=str(tmp_path / "prompts"),
            config={"m_translation_enabled": True, **config},
        )

    return make


@pytest.fixture
def translator(monkeypatch):
    """Replace the translation layer. Set .reply to change the outcome."""

    class Translator:
        def __init__(self):
            self.calls = []
            self.reply = lambda text: f"fi:{text}"

        def __call__(self, text, **kwargs):
            self.calls.append(text)
            return self.reply(text)

    fake = Translator()
    monkeypatch.setattr(core, "translate_text", fake)
    return fake


def _write(tmp_path, lang, texts):
    folder = tmp_path / "locales"
    folder.mkdir(exist_ok=True)
    (folder / f"{lang}.json").write_text(json.dumps(texts), "utf-8")


def _read(tmp_path, lang):
    return json.loads((tmp_path / "locales" / f"{lang}.json").read_text("utf-8"))


def _raise(error):
    def reply(text):
        raise error

    return reply


@pytest.mark.parametrize(
    "failure",
    [lambda text: None, _raise(RuntimeError("provider down"))],
    ids=["none", "exception"],
)
def test_failure_is_not_stored_and_heals_on_restart(
    make_engine, translator, tmp_path, failure
):
    translator.reply = failure
    assert make_engine().ui_text("greeting", "Hello") == "Hello"
    assert _read(tmp_path, "fin") == {}

    translator.reply = lambda text: f"fi:{text}"
    assert make_engine().ui_text("greeting", "Hello") == "fi:Hello"
    assert _read(tmp_path, "fin") == {"greeting": "fi:Hello"}


def test_failed_key_is_tried_once_per_engine(make_engine, translator):
    translator.reply = lambda text: None
    engine = make_engine()

    for _ in range(3):
        engine.ui_text("greeting", "Hello")

    assert translator.calls == ["Hello"]


def test_base_language_entry_does_not_block_translation(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello"})

    assert make_engine().ui_text("greeting", "Hello") == "fi:Hello"


def test_base_text_is_translated_when_no_default_is_given(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello"})

    assert make_engine().ui_text("greeting") == "fi:Hello"


def test_base_language_entry_is_used_when_translation_fails(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello from file"})
    translator.reply = lambda text: None

    assert make_engine().ui_text("greeting", "Hello") == "Hello from file"


def test_fallback_to_base_false_is_respected(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello from file"})
    translator.reply = lambda text: None
    engine = make_engine(fallback_to_base=False)

    assert engine.ui_text("greeting", "Hello") == "Hello"


def test_unsupported_pair_keeps_language_and_existing_texts(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "fin", {"save": "Tallenna"})
    translator.reply = _raise(LanguageNotSupportedError("en -> fi"))
    engine = make_engine()

    assert engine.ui_text("greeting", "Hello") == "Hello"
    assert engine.ui_text("other", "Other") == "Other"
    assert engine.lang_code == "fi"
    assert engine.ui_text("save", "Save") == "Tallenna"
    assert len(translator.calls) == 1


@pytest.mark.parametrize("lang, base", [("en", "eng"), ("eng", "en")])
def test_same_language_in_two_notations_is_not_translated(
    make_engine, translator, tmp_path, lang, base
):
    assert make_engine(lang, base).ui_text("greeting", "Hello") == "Hello"
    assert translator.calls == []
    assert _read(tmp_path, "eng") == {"greeting": "Hello"}


def test_fallback_lookup_creates_no_extra_localizers(
    make_engine, translator, monkeypatch
):
    engine = make_engine()
    monkeypatch.setattr(
        core, "Localizer", lambda *a, **k: pytest.fail("Localizer created")
    )

    engine.ui_text("greeting", "Hello")


# ---------------------------------------------------------------------------
# ensure_ui_key() and sync() follow the same rules
# ---------------------------------------------------------------------------


def test_ensure_ui_key_does_not_store_untranslated_default(
    make_engine, translator, tmp_path
):
    translator.reply = lambda text: None
    assert make_engine().ensure_ui_key("greeting", "Hello") == "Hello"
    assert _read(tmp_path, "fin") == {}

    translator.reply = lambda text: f"fi:{text}"
    assert make_engine().ensure_ui_key("greeting", "Hello") == "fi:Hello"


def test_sync_translates_and_leaves_failures_missing(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"a": "One", "b": "Two", "c": "Three"})
    _write(tmp_path, "fin", {"c": "Kolme"})
    translator.reply = lambda text: None if text == "Two" else f"fi:{text}"

    make_engine().sync()

    assert _read(tmp_path, "fin") == {"a": "fi:One", "c": "Kolme"}


def test_sync_retries_keys_that_failed_earlier(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello"})
    translator.reply = lambda text: None
    engine = make_engine()
    engine.sync()

    translator.reply = lambda text: f"fi:{text}"
    engine.sync()

    assert _read(tmp_path, "fin") == {"greeting": "fi:Hello"}


def test_sync_does_not_copy_other_fallback_languages(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "swe", {"greeting": "Hej"})
    engine = make_engine()
    engine.glfm_fallback = ["sv"]
    engine.sync()

    assert translator.calls == []
    assert _read(tmp_path, "fin") == {}
    assert engine.ui_text("greeting") == "Hej"


def test_sync_copies_base_texts_when_translation_is_disabled(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello"})
    make_engine(m_translation_enabled=False).sync()

    assert translator.calls == []
    assert _read(tmp_path, "fin") == {"greeting": "Hello"}
