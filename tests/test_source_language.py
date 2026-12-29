"""Nothing is translated when the language of the texts is not known."""

import json

import pytest

from shl.engine import LocalizationEngine
from shl.engine.translation import translate_text


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Starts a Finnish program for a user who has English in the settings."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "shl.config.settings._read_user_settings", lambda: {"base_lang": "en"}
    )
    source = tmp_path / "source"
    source.mkdir()
    (source / "app.py").write_text('ui_text("a", "Avaa")\n')
    calls = []

    def answer(text, target_lang, source_lang, **_):
        calls.append((text, source_lang, target_lang))
        return f"in {target_lang}"

    monkeypatch.setattr("shl.engine.core.translate_text", answer)

    def run(lang_code="sv", translate=True, **options):
        return LocalizationEngine(
            lang_code, config={"m_translation_enabled": translate}, **options
        )

    run.calls = calls
    run.source = source
    run.folder = tmp_path / "locales"
    return run


def saved(start):
    return {
        path.stem: texts
        for path in start.folder.glob("*.json")
        if (texts := json.loads(path.read_text("utf-8")))
    }


def ui_text(engine, start):
    engine.ui_text("a", "Avaa")


def preload(engine, start):
    last = list(engine.preload(source_path=start.source))[-1]
    assert last.problem == "source_language"
    assert last.missing == 1


def sync(engine, start):
    (start.folder / "eng.json").write_text('{"b": "Sulje"}')
    engine.sync()
    (start.folder / "eng.json").write_text("{}")


@pytest.mark.parametrize("lang_code", ["sv", "en"])
@pytest.mark.parametrize("use", [ui_text, preload, sync])
def test_nothing_is_translated_or_saved(start, caplog, use, lang_code):
    engine = start(lang_code)

    if use is preload and lang_code == "en":
        list(engine.preload(source_path=start.source))
    elif use is not sync or lang_code != "en":
        use(engine, start)

    # The program works with its own texts.
    assert engine.ui_text("a", "Avaa") == "Avaa"
    assert engine.ui_text("a", "Avaa") == "Avaa"
    assert start.calls == []

    errors = [row for row in caplog.records if row.levelname == "ERROR"]
    assert len(errors) == 1
    assert "base_lang" in errors[0].getMessage()

    # Nothing was saved that would later pass for a translation.
    engine.ui_localizer.close()
    assert saved(start) == {}
    assert start(lang_code, base_lang="fi").ui_text("a", "Avaa") == f"in {lang_code}"


def test_config_conf_of_the_program_tells_the_language(start, tmp_path):
    (tmp_path / "config.conf").write_text("[SETTINGS]\nbase_lang = fi\n")

    assert start().ui_text("a", "Avaa") == "in sv"
    assert start.calls == [("Avaa", "fi", "sv")]
    list(start("en").translate_to("en", start.source))
    assert start.calls[-1] == ("Avaa", "fi", "en")


def test_saved_translations_are_shown(start):
    start.folder.mkdir()
    (start.folder / "swe.json").write_text('{"a": "Oppna"}')

    assert start().ui_text("a", "Avaa") == "Oppna"


def test_no_error_without_machine_translation(start, caplog):
    assert start(translate=False).ui_text("a", "Avaa") == "Avaa"
    assert not [row for row in caplog.records if row.levelname == "ERROR"]


def test_direct_translation_requires_it():
    with pytest.raises(TypeError, match="source_lang"):
        translate_text("Avaa", target_lang="sv")
