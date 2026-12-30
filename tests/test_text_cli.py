"""shl text translates one text."""

import io
import json

import pytest

from shl import text_cli
from shl.cli import main
from shl.engine.translation.exceptions import NoServiceEnabledError
from shl.engine.translation.metadata import TranslationResult

LANGUAGES = ["--from", "en", "--to", "fi"]


@pytest.fixture
def asked(monkeypatch):
    """Answer as the router, and collect what it is asked."""
    calls = []

    def translate(text, **options):
        calls.append({"text": text, **options})
        return TranslationResult("Tallenna", "local", request_metadata=None)

    monkeypatch.setattr(text_cli, "translate_text_with_metadata", translate)
    return calls


def test_only_the_translation_is_in_the_output(asked, capsys):
    assert main(["text", "Save", *LANGUAGES]) == 0
    output = capsys.readouterr()
    assert output.out == "Tallenna\n"
    assert not output.err
    assert asked == [
        {
            "text": "Save",
            "source_lang": "en",
            "target_lang": "fi",
            "use_cache": True,
            "request": None,
        }
    ]


def test_json_tells_also_the_service(asked, capsys):
    assert main(["text", "Säästä", "--from", "fi", "--to", "en", "--json"]) == 0
    output = capsys.readouterr().out
    assert "Säästä" in output
    assert json.loads(output) == {
        "text": "Säästä",
        "translation": "Tallenna",
        "from": "fi",
        "to": "en",
        "context": None,
        "service": "local",
        "error": None,
    }


def test_error_is_also_json(asked, capsys):
    assert main(["text", "Save", "--from", "en", "--to", "xx", "--json"]) == 2
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert report["translation"] is None
    assert "Unknown language" in report["error"]
    assert not output.err


def test_options_are_given_to_the_router(asked):
    options = ["--context", "A button.", "--no-cache"]
    assert main(["text", "Save", "--from", "English", "--to", "pt-BR", *options]) == 0
    [call] = asked
    assert (call["source_lang"], call["target_lang"]) == ("eng", "pt-BR")
    assert call["request"].context == "A button."
    assert call["use_cache"] is False


def test_text_is_read_from_another_command(asked, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("One\nTwo\n"))
    assert main(["text", *LANGUAGES]) == 0
    assert asked[0]["text"] == "One\nTwo"


@pytest.mark.parametrize(
    "arguments",
    [
        ["Save", "--to", "fi"],
        ["Save", "--from", "en"],
        [" ", *LANGUAGES],
    ],
)
def test_text_and_languages_are_required(asked, arguments):
    with pytest.raises(SystemExit) as stopped:
        main(["text", *arguments])

    assert stopped.value.code == 2
    assert not asked


@pytest.mark.parametrize(
    ("target", "message"), [("xx", "Unknown language"), ("eng", "are the same")]
)
def test_wrong_language_is_told(asked, capsys, target, message):
    assert main(["text", "Save", "--from", "en", "--to", target]) == 2
    assert message in capsys.readouterr().err
    assert not asked


def test_reason_is_told_if_the_text_is_not_translated(monkeypatch, capsys):
    def fail(*_, **__):
        raise NoServiceEnabledError("No translation service is on")

    monkeypatch.setattr(text_cli, "translate_text_with_metadata", fail)
    assert main(["text", "Save", *LANGUAGES]) == 1
    output = capsys.readouterr()
    assert not output.out
    assert "No translation service is on" in output.err
