"""Tests for the shl.gui preload generator. No network, no GTK."""
import importlib
import json

import pytest

from shl.engine.translation.exceptions import LanguageNotSupportedError
from shl.gui.paths import Paths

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
    last = list(gui_preload.preload(source, APP, "fi"))[-1]

    assert _locale() == {"Three": "fi:Three"}
    assert last.missing == 2
    assert "2 translations failed" in last.message

    calls = _use_translator(monkeypatch, lambda text: f"fi:{text}")
    list(gui_preload.preload(source, APP, "fi"))

    assert sorted(calls) == ["One", "Two"]
    assert _locale() == {
        "One": "fi:One", "Two": "fi:Two", "Three": "fi:Three",
    }


def test_interrupted_preload_keeps_finished_translations(source, monkeypatch):
    _use_translator(monkeypatch, lambda text: f"fi:{text}")
    events = gui_preload.preload(source, APP, "fi")

    for event in events:
        if event.kind == "translate" and event.done == 2:
            break
    events.close()

    assert len(_locale()) == 2


def test_unsupported_language_stops_after_first_key(source, monkeypatch):
    def unsupported(text):
        raise LanguageNotSupportedError("no provider")

    calls = _use_translator(monkeypatch, unsupported)
    last = list(gui_preload.preload(source, APP, "fi"))[-1]

    assert len(calls) == 1
    assert _locale() == {}
    assert last.missing == 3


def test_base_language_stores_source_text(source, monkeypatch):
    calls = _use_translator(monkeypatch, lambda text: "unused")
    last = list(gui_preload.preload(source, APP, "en"))[-1]

    assert calls == []
    assert _locale("en") == {"One": "One", "Two": "Two", "Three": "Three"}
    assert last.missing == 0


def test_translation_disabled_leaves_keys_missing(source, monkeypatch):
    calls = _use_translator(monkeypatch, lambda text: "unused")
    list(gui_preload.preload(source, APP, "fi", use_translation=False))

    assert calls == []
    assert _locale() == {}
