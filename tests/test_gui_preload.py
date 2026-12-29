"""Tests for the shl.gui preload generator. No network, no GTK."""
import importlib
import json

import pytest

import shl
from shl.engine import Localizer
from shl.engine.translation.exceptions import LanguageNotSupportedError
from shl.gui.localizer import GuiLocalizer
from shl.gui.paths import Paths
from shl.gui.ui.cli import run_cli

# shl.gui re-exports the preload function under the same name, so
# "import shl.gui.preload as ..." would return the function.
gui_preload = importlib.import_module("shl.gui.preload")

APP = "demoapp"


@pytest.fixture
def source(tmp_path, monkeypatch):
    """Source tree with three keys, and app files under tmp_path."""
    monkeypatch.setattr(
        Paths, "app_config_dir", staticmethod(lambda app: tmp_path / app)
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text('L("One")\nL("Two")\nL("Three")\n')
    return src


def _use_translator(monkeypatch, translate):
    calls = []

    def fake(text, **kwargs):
        calls.append(text)
        return translate(text)

    monkeypatch.setattr(gui_preload, "translate_text", fake)
    return calls


def _locale(lang="fi"):
    return json.loads(Paths.app_lang_file(APP, lang).read_text("utf-8"))


def test_failed_translation_stays_missing_and_is_retried(source, monkeypatch):
    def flaky(text):
        if text == "One":
            return None
        if text == "Two":
            raise RuntimeError("provider down")
        return f"fi:{text}"

    _use_translator(monkeypatch, flaky)
    last = list(gui_preload.preload(source, APP, "fi", "en"))[-1]

    assert _locale() == {"Three": "fi:Three"}
    assert last.missing == 2
    assert "2 translations failed" in last.message

    calls = _use_translator(monkeypatch, lambda text: f"fi:{text}")
    list(gui_preload.preload(source, APP, "fi", "en"))

    assert sorted(calls) == ["One", "Two"]
    assert _locale() == {
        "One": "fi:One", "Two": "fi:Two", "Three": "fi:Three",
    }


def test_interrupted_preload_keeps_finished_translations(source, monkeypatch):
    _use_translator(monkeypatch, lambda text: f"fi:{text}")
    events = gui_preload.preload(source, APP, "fi", "en")

    for event in events:
        if event.kind == "translate" and event.done == 2:
            break
    events.close()

    assert len(_locale()) == 2


def test_unsupported_language_stops_after_first_key(source, monkeypatch):
    def unsupported(text):
        raise LanguageNotSupportedError("no provider")

    calls = _use_translator(monkeypatch, unsupported)
    last = list(gui_preload.preload(source, APP, "fi", "en"))[-1]

    assert len(calls) == 1
    assert _locale() == {}
    assert last.missing == 3


def test_glossary_is_used_when_no_service_has_the_language(source, monkeypatch):
    def unsupported(text):
        raise LanguageNotSupportedError("no provider")

    calls = _use_translator(monkeypatch, unsupported)
    shl.add_translation("Two", "Kaksi", "fi", "en")
    last = list(gui_preload.preload(source, APP, "fi", "en"))[-1]

    assert len(calls) == 1
    assert _locale() == {"Two": "Kaksi"}
    assert last.missing == 2
    assert "2 translations failed" in last.message


@pytest.mark.parametrize("code", ["fi", "fin", "fi-FI"])
def test_file_is_the_one_that_the_library_reads(source, monkeypatch, code):
    _use_translator(monkeypatch, lambda text: f"fi:{text}")
    list(gui_preload.preload(source, APP, code, "en"))
    folder = Paths.app_locales_dir(APP)

    assert [file.name for file in folder.glob("*.json")] == ["fin.json"]
    assert Localizer(code, "en", str(folder)).get_text("One") == "fi:One"
    assert GuiLocalizer(APP, code).L("One") == "fi:One"


def test_texts_of_the_old_file_are_used(source, monkeypatch):
    folder = Paths.app_locales_dir(APP)
    folder.mkdir(parents=True)
    old = folder / "fi.json"
    old.write_text('{"One": "Yksi"}', encoding="utf-8")

    calls = _use_translator(monkeypatch, lambda text: f"fi:{text}")
    list(gui_preload.preload(source, APP, "fi", "en"))

    assert sorted(calls) == ["Three", "Two"]
    assert _locale()["One"] == "Yksi"
    assert json.loads(old.read_text("utf-8")) == {"One": "Yksi"}


@pytest.mark.parametrize("code", ["eng", "en-GB"])
def test_base_language_is_known_in_every_form(source, monkeypatch, code):
    calls = _use_translator(monkeypatch, lambda text: "unused")
    list(gui_preload.preload(source, APP, code, base_lang="en"))

    assert calls == []
    assert _locale("en")["One"] == "One"


def test_unknown_language_is_reported(source, capsys):
    assert run_cli(["shl-gui", "--cli", APP, "klingon", str(source)]) == 2
    assert "klingon" in capsys.readouterr().err
    assert not list(Paths.app_locales_dir(APP).glob("*.json"))


def test_window_lists_every_text(source):
    gi = pytest.importorskip("gi")

    try:
        gi.require_version("Gtk", "4.0")
    except ValueError:
        pytest.skip("needs GTK 4")

    from gi.repository import Gtk

    if not Gtk.init_check():
        pytest.skip("needs a display")

    from shl.gui.window import MainWindow

    file = Paths.app_lang_file(APP, "fi")
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({f"k{i}": f"T{i}" for i in range(500)}))

    window = MainWindow(None, GuiLocalizer(APP, "fi"), APP, "fi")
    model = window._create_table().get_model()

    assert model.get_n_items() == 500
    assert model.get_item(499).get_string() == "k499"
    window.destroy()


def test_base_language_stores_source_text(source, monkeypatch):
    calls = _use_translator(monkeypatch, lambda text: "unused")
    last = list(gui_preload.preload(source, APP, "en", "en"))[-1]

    assert calls == []
    assert _locale("en") == {"One": "One", "Two": "Two", "Three": "Three"}
    assert last.missing == 0


def test_translation_disabled_leaves_keys_missing(source, monkeypatch):
    calls = _use_translator(monkeypatch, lambda text: "unused")
    list(gui_preload.preload(source, APP, "fi", "en", use_translation=False))

    assert calls == []
    assert _locale() == {}


def test_language_of_the_texts_is_required(source, monkeypatch, capsys):
    calls = _use_translator(monkeypatch, lambda text: f"fi:{text}")

    with pytest.raises(ValueError, match="base_lang"):
        list(gui_preload.preload(source, APP, "fi", ""))

    monkeypatch.chdir(source)
    assert run_cli(["shl-gui", APP, "fi", str(source)]) == 2
    assert "base_lang" in capsys.readouterr().err
    assert calls == []

    (source / "config.conf").write_text("[SETTINGS]\nbase_lang = en\n")
    assert run_cli(["shl-gui", APP, "fi", str(source)]) == 0
    assert sorted(calls) == ["One", "Three", "Two"]
