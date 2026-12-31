"""shl-extract check compares the code with the file of the base language."""

import json

import pytest

from shl.extract.cli import main


@pytest.fixture
def check(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "app.py").write_text('ui_text("a", "One")\nui_text("b", "Two")\n')
    locales = tmp_path / "locales"
    locales.mkdir()

    def run(*arguments, **files):
        for name, texts in files.items():
            (locales / f"{name}.json").write_text(json.dumps(texts))
        return main(["check", str(source), "--locales", str(locales), *arguments])

    return run


@pytest.mark.parametrize("base", [["--base", "en"], ["--base", "eng"], ["--base", "en-US"], []])
def test_missing_text_is_found_with_every_form_of_the_code(check, capsys, base):
    assert check(*base, eng={"a": "One", "old": "Old"}) == 1

    output = capsys.readouterr().out
    assert "Missing from base locale (1)" in output
    assert "Stale in base locale (1)" in output


def test_complete_base_language_passes(check):
    assert check("--base", "en", "--strict", eng={"a": "One", "b": "Two"}) == 0


def test_older_file_name_is_found(check):
    assert check("--base", "eng", en={"a": "One"}) == 1
    # The new name is stronger.
    assert check("--base", "en", eng={"a": "One", "b": "Two"}) == 0


def test_check_does_not_pass_without_the_base_file(check, capsys):
    assert check("--base", "sv", eng={"a": "One", "b": "Two"}) == 2

    output = capsys.readouterr().out
    assert "swe.json" in output
    assert "No issues found" not in output


def test_unknown_base_language_is_an_error(check, capsys):
    assert check("--base", "no such", eng={"a": "One", "b": "Two"}) == 2
    assert "error:" in capsys.readouterr().err
