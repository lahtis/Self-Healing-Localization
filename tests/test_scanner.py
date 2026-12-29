"""Tests of the gettext calls that shl-extract finds in source code."""

import json

import pytest

from shl.engine import LocalizationEngine
from shl.extract.cli import main
from shl.extract.scanner import merge_keys, scan_file


@pytest.fixture
def scan(tmp_path):
    def run(source):
        path = tmp_path / "app.py"
        path.write_text(source, encoding="utf-8")
        return scan_file(path)

    return run


@pytest.mark.parametrize(
    "source, keys",
    [
        ('_("Open")', {"Open": ""}),
        ('ui_text("menu.open", "Open")', {"menu.open": "Open"}),
        (
            'ngettext("%d file", "%d files", n)',
            {"%d file": "", "%d files": ""},
        ),
        (
            'translation.ngettext(msgid1="%d file", msgid2="%d files", n=n)',
            {"%d file": "", "%d files": ""},
        ),
        ('pgettext("menu", "Open")', {"menu|Open": "Open"}),
        (
            'npgettext("mail", "%d new", "%d new ones", n)',
            {"mail|%d new": "%d new", "mail|%d new ones": "%d new ones"},
        ),
        (
            'pgettext("menu", "Open"); pgettext("state", "Open"); _("Open")',
            {"menu|Open": "Open", "state|Open": "Open", "Open": ""},
        ),
    ],
)
def test_keys_and_default_texts(scan, source, keys):
    result = scan(source)

    assert merge_keys([result]) == keys
    assert result.is_clean


@pytest.mark.parametrize(
    "source, keys, reasons",
    [
        ('ngettext("%d file", plural, n)', ["%d file"], ["variable 'plural'"]),
        ('ngettext(f"{a}", "%d files", n)', ["%d files"], ["f-string"]),
        ('ngettext("%d file")', ["%d file"], ["no key argument"]),
        ('pgettext(where, "Open")', [], ["variable 'where'"]),
        ('pgettext("menu", text)', [], ["variable 'text'"]),
    ],
)
def test_part_that_cannot_be_read_is_reported(scan, source, keys, reasons):
    result = scan(source)

    assert [entry.key for entry in result.keys] == keys
    assert [call.reason for call in result.dynamic] == reasons


def test_command_writes_plurals_and_contexts(scan, tmp_path):
    scan('ngettext("%d file", "%d files", n); pgettext("menu", "Open")')
    output = tmp_path / "eng.json"

    assert main(["extract", str(tmp_path), "--check", "-o", str(output)]) == 0
    assert json.loads(output.read_text("utf-8")) == {
        "%d file": "",
        "%d files": "",
        "menu|Open": "Open",
    }


def test_preload_translates_the_text_without_its_context(
    scan, tmp_path, monkeypatch
):
    scan('ngettext("%d file", "%d files", n); pgettext("menu", "Open")')
    sent = []

    def translate(text, **_):
        sent.append(text)
        return f"<{text}>"

    monkeypatch.setattr("shl.engine.core.translate_text", translate)
    engine = LocalizationEngine(
        lang_code="fin",
        base_lang="eng",
        ui_folder=str(tmp_path / "locales"),
        config={"m_translation_enabled": True},
    )
    list(engine.preload(source_path=tmp_path))

    assert sorted(sent) == ["%d file", "%d files", "Open"]
    assert engine.ui_text("%d file") == "<%d file>"
    assert engine.ui_text("%d files") == "<%d files>"
    assert engine.ui_text("menu|Open", "Open") == "<Open>"
