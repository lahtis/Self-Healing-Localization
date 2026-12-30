"""Export and import of the glossary: shl glossary export and import."""

import json

import pytest

import shl
from shl.cli import main


def add_words():
    shl.keep_word("Signal")
    shl.keep_word("Slack", "sv")
    shl.add_translation("Branch", "Haara", "fi", "en")
    shl.add_translation("Branch", "Gren", "sv", "en")
    shl.add_translation("Hi {name}", "Hei {name}", "fi", "en")


def clear():
    glossary = shl.get_glossary()

    for row in glossary["kept_words"]:
        shl.remove_from_glossary(row["word"])
    for row in glossary["translations"]:
        shl.remove_from_glossary(row["text"])


@pytest.fixture
def answer(monkeypatch):
    """Answer the question of the import."""

    def set_answer(text):
        monkeypatch.setattr("builtins.input", lambda _: text)

    set_answer("y")
    return set_answer


@pytest.fixture
def make_file(tmp_path):
    def make(**changes):
        path = tmp_path / "words.json"
        data = {"format": "shl-glossary", "version": 1, **changes}
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    return make


def word(text="Branch", translation="Haara", target="fi", source="en"):
    return {
        "text": text,
        "translation": translation,
        "target_lang": target,
        "source_lang": source,
    }


def test_everything_can_be_moved(tmp_path, answer):
    add_words()
    before = shl.get_glossary()
    path = str(tmp_path / "words.json")

    assert main(["glossary", "export", path]) == 0
    clear()
    assert main(["glossary", "import", path]) == 0
    assert shl.get_glossary() == before


def test_one_language_is_exported(tmp_path):
    add_words()
    path = tmp_path / "words.json"
    command = ["glossary", "export", str(path), "fi"]

    assert main([*command, "--author", "Maija", "--license", "CC0-1.0"]) == 0
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "format": "shl-glossary",
        "version": 1,
        "author": "Maija",
        "license": "CC0-1.0",
        "kept_words": [{"word": "Signal", "target_lang": None}],
        "translations": [
            word(source="eng", target="fin"),
            word("Hi {name}", "Hei {name}", source="eng", target="fin"),
        ],
    }


def test_export_does_not_replace_a_file(tmp_path, capsys):
    add_words()
    path = tmp_path / "words.json"
    path.write_text("mine")

    assert main(["glossary", "export", str(path)]) == 2
    assert "already exists" in capsys.readouterr().err
    assert path.read_text() == "mine"


def test_empty_glossary_is_not_exported(tmp_path):
    path = tmp_path / "words.json"

    assert main(["glossary", "export", str(path)]) == 2
    assert not path.exists()


def test_own_choices_do_not_change(make_file, answer, capsys):
    shl.add_translation("Branch", "Oksa", "fi", "en")
    shl.keep_word("Files")
    shl.add_translation("Order", "Tilaus", "fi", "en")
    before = shl.get_glossary()
    path = make_file(
        translations=[word(), word("Files", "Tiedostot"), word("Order", "Tilaus")],
        kept_words=[{"word": "Order"}, {"word": "Files", "target_lang": "fi"}],
    )

    assert main(["glossary", "import", path]) == 0
    out = capsys.readouterr().out
    assert "Branch -> Haara" in out.split("another choice:")[1]
    assert "Already in your glossary: 2" in out
    assert shl.get_glossary() == before


@pytest.mark.parametrize(("text", "count"), [("y", 1), ("n", 0), ("", 0)])
def test_words_are_added_only_after_a_yes(make_file, answer, capsys, text, count):
    answer(text)

    assert main(["glossary", "import", make_file(translations=[word()])]) == 0
    assert "Branch -> Haara" in capsys.readouterr().out
    assert len(shl.get_glossary()["translations"]) == count


def test_nothing_is_added_when_nobody_can_answer(make_file, monkeypatch):
    def fail(_):
        raise EOFError

    monkeypatch.setattr("builtins.input", fail)
    path = make_file(translations=[word()])

    assert main(["glossary", "import", path]) == 0
    assert not shl.get_glossary()["translations"]
    assert main(["glossary", "import", path, "--yes"]) == 0
    assert shl.get_glossary()["translations"]


@pytest.mark.parametrize(
    "row",
    [
        word("Hi {name}", "Hei"),
        word("Open", "<b>Avaa</b>"),
        word("Open", "&lt;script&gt;Avaa"),
        word("Open", "Avaa\x1b[2J"),
        word("Open", "Avaa\u202egnp"),
        word("Open", ""),
        word("Open", 5),
        word("Open", "Avaa", target="klingon"),
        word("Open", "Avaa", source=None),
        "Open",
        None,
    ],
)
def test_bad_rows_are_refused_and_the_others_are_added(make_file, capsys, row):
    path = make_file(translations=[row, word()])

    assert main(["glossary", "import", path, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "translation 1: " in out
    assert "\x1b" not in out
    assert [r["text"] for r in shl.get_glossary()["translations"]] == ["Branch"]


def test_joiners_that_a_language_needs_are_accepted(make_file):
    persian = "می\u200cخواهم"
    path = make_file(translations=[word("I want", persian, "fa")])

    assert main(["glossary", "import", path, "--yes"]) == 0
    assert shl.get_own_translation("I want", "fa", "en") == persian


@pytest.mark.parametrize(
    "changes",
    [
        {"format": "other"},
        {"version": 2},
        {"translations": {}},
        {"kept_words": "Slack"},
    ],
)
def test_wrong_file_is_refused(make_file, capsys, changes):
    assert main(["glossary", "import", make_file(**changes), "--yes"]) == 2
    assert "error:" in capsys.readouterr().err


def test_file_that_is_not_json_is_refused(tmp_path):
    path = tmp_path / "words.json"
    path.write_bytes(b"\xff\xfe\x00")

    assert main(["glossary", "import", str(path)]) == 2
    assert main(["glossary", "import", str(tmp_path / "missing.json")]) == 2
