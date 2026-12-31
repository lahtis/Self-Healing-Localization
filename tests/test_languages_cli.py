"""Command shl languages. The languages come from GLFM."""

import pytest

from shl.cli import main
from shl.engine.translation.router import get_language_identity
from shl.language_validator import LanguageValidator


def search(text):
    return [info["id"] for info in LanguageValidator().search(text)]


def test_words_of_the_name_are_found():
    found = search("sami")

    assert {"sme", "smn", "sms", "sma"} <= set(found)
    assert search("Northern Sami") == search("  northern   SÁMI ") == ["sme"]


@pytest.mark.parametrize("text", ["fi", "fin", "FI", "fi-Latn-FI", "Finnish", "fi_latn_fi"])
def test_exact_code_or_name_is_first(text):
    assert search(text)[0] == "fin"


def test_only_the_start_of_a_word_is_enough():
    assert "fin" in search("finn")
    assert "fin" not in search("innish")


@pytest.mark.parametrize("text", ["", " ", "-", "no such language"])
def test_nothing_is_found(text):
    assert search(text) == []


def test_every_code_that_is_shown_can_be_used():
    for info in LanguageValidator().search("s"):
        assert get_language_identity(info["id"]) == info["id"]


def test_command(capsys):
    assert main(["languages", "inari", "sami"]) == 0
    assert capsys.readouterr().out.split() == ["smn", "Inari", "Sami"]


def test_similar_names_are_told(capsys):
    assert main(["languages", "Norwegain"]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "Norwegian" in captured.err


def test_name_can_have_several_words(capsys):
    assert main(["languages", "Northern", "Sami"]) == 0
    assert "sme" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        main(["languages", "--help"])
    assert "[text ...]" not in capsys.readouterr().out
