"""Tests for how LocalizationEngine.ui_text() heals missing keys."""
import json

import pytest

from shl.engine import core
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


def test_sync_copies_base_texts_when_translation_is_disabled(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "eng", {"greeting": "Hello"})
    make_engine(m_translation_enabled=False).sync()

    assert translator.calls == []
    assert _read(tmp_path, "fin") == {"greeting": "Hello"}


def test_empty_language_is_replaced_by_one_nearest_language(
    make_engine, translator, tmp_path
):
    """krl is nearer than est, so est is not used even for a missing key."""
    _write(tmp_path, "eng", {"greeting": "Hello", "save": "Save"})
    _write(tmp_path, "est", {"greeting": "Tere", "save": "Salvesta"})
    _write(tmp_path, "krl", {"greeting": "Terveh"})
    engine = make_engine(m_translation_enabled=False)

    assert engine.ui_text("greeting") == "Terveh"
    assert engine.ui_text("save") == "Save"
    assert engine.ui_text("new", "New") == "New"
    assert engine.ui_text("greeting") == "Terveh"
    assert _read(tmp_path, "fin") == {}


def test_language_with_texts_is_not_mixed_with_a_nearest_language(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "fin", {"save": "Tallenna"})
    _write(tmp_path, "est", {"greeting": "Tere"})
    _write(tmp_path, "eng", {"greeting": "Hello"})
    engine = make_engine(m_translation_enabled=False)

    assert engine.ui_text("save") == "Tallenna"
    assert engine.ui_text("greeting") == "Hello"


def test_nearest_language_is_used_when_the_pair_is_not_supported(
    make_engine, translator, tmp_path
):
    def reject(text):
        raise LanguageNotSupportedError("pair not supported")

    translator.reply = reject
    _write(tmp_path, "est", {"greeting": "Tere", "save": "Salvesta"})
    engine = make_engine()

    assert engine.ui_text("greeting", "Hello") == "Tere"
    assert engine.ui_text("save", "Save") == "Salvesta"
    assert _read(tmp_path, "fin") == {}


def test_one_failed_translation_does_not_bring_in_another_language(
    make_engine, translator, tmp_path
):
    """The next text may be translated, so the UI would be mixed."""
    translator.reply = lambda text: None if text == "Hello" else f"fi:{text}"
    _write(tmp_path, "est", {"greeting": "Tere"})
    engine = make_engine()

    assert engine.ui_text("greeting", "Hello") == "Hello"
    assert engine.ui_text("save", "Save") == "fi:Save"


def test_substitute_language_is_chosen_again_after_a_language_change(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "est", {"greeting": "Tere"})
    _write(tmp_path, "nob", {"greeting": "Hei"})
    engine = make_engine(m_translation_enabled=False)
    assert engine.ui_text("greeting") == "Tere"

    engine.set_language("sv")
    assert engine.ui_text("greeting") == "Hei"


def test_translation_goes_before_the_nearest_language(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "est", {"greeting": "Tere"})

    assert make_engine().ui_text("greeting", "Hello") == "fi:Hello"


def test_empty_text_in_a_nearest_language_is_skipped(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "est", {"greeting": ""})
    _write(tmp_path, "eng", {"greeting": "Hello"})
    engine = make_engine(m_translation_enabled=False)

    assert engine.ui_text("greeting") == "Hello"


def test_base_language_does_not_use_nearest_languages(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "swe", {"save": "Spara"})
    engine = make_engine(lang="en")

    assert engine.glfm_fallback == []
    assert engine.ui_text("save", "Save") == "Save"


def test_nearest_languages_follow_the_active_language(make_engine):
    engine = make_engine(lang="fi")
    assert "est" in engine.glfm_fallback

    engine.set_language("sv")
    assert "est" not in engine.glfm_fallback
    assert "nob" in engine.glfm_fallback


def test_direction_follows_the_active_language(make_engine):
    engine = make_engine(lang="ar")
    assert engine.get_direction() == "rtl"

    engine.set_language("fi")
    assert engine.get_direction() == "ltr"

    engine.set_language("az-Arab")
    assert engine.get_direction() == "rtl"


def test_sync_does_not_copy_nearest_languages_without_translation(
    make_engine, translator, tmp_path
):
    _write(tmp_path, "est", {"greeting": "Tere"})
    make_engine(m_translation_enabled=False).sync()

    assert _read(tmp_path, "fin") == {}
