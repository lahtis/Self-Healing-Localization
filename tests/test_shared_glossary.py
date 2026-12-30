"""Fetching a glossary that is shared in mymemory.dev: shl glossary fetch."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

import shl
from shl.cli import main
from shl.engine.translation.memory import private_mymemory
from shl.engine.translation.memory.private_mymemory import (
    MyMemoryRateLimitError,
    PrivateMyMemoryBackend,
)


def word(text, translation, target="smn", source="fi"):
    return {
        "text": text,
        "translation": translation,
        "target_lang": target,
        "source_lang": source,
    }


def note(**changes):
    data = {"format": "shl-glossary", "version": 1, **changes}
    return {"uuid": "note", "content": json.dumps(data, ensure_ascii=False)}


@pytest.fixture
def share(monkeypatch):
    """Answer as the service. Every argument is one page of notes."""
    monkeypatch.setenv("MYMEMORY_DEV_API_KEY", "test")
    requests = []

    def start(*pages):
        def answer(self, method, endpoint, **_):
            requests.append((method, endpoint))
            query = parse_qs(urlsplit(endpoint).query)
            number = int(query.get("cursor", ["0"])[0])
            more = number + 1 < len(pages)
            return {
                "items": pages[number],
                "nextCursor": str(number + 1) if more else None,
            }

        monkeypatch.setattr(PrivateMyMemoryBackend, "_request", answer)
        return requests

    return start


def test_words_of_all_pages_are_added(share):
    requests = share(
        [note(translations=[word("Uusi", "Uđđâ")]), {"content": "Something else"}],
        [note(kept_words=[{"word": "Signal", "target_lang": None}]), {"uuid": "x"}],
    )

    assert main(["glossary", "fetch", "a space/&x", "--yes"]) == 0
    assert shl.get_own_translation("Uusi", "smn", "fi") == "Uđđâ"
    assert [row["word"] for row in shl.get_glossary()["kept_words"]] == ["Signal"]

    # The space is only read, and its name cannot change the request.
    assert [method for method, _ in requests] == ["GET", "GET"]
    query = parse_qs(urlsplit(requests[0][1]).query)
    assert query["spaceId"] == ["a space/&x"]


def test_words_are_added_only_after_a_yes(share, monkeypatch, capsys):
    share([note(author="Maija", translations=[word("Uusi", "Uđđâ")])])
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert main(["glossary", "fetch", "space"]) == 0
    assert not shl.get_glossary()["translations"]
    assert "Author: Maija" in capsys.readouterr().out


def test_own_translation_does_not_change(share, capsys):
    shl.add_translation("Uusi", "Own", "smn", "fi")
    share([note(translations=[word("Uusi", "Uđđâ")])])

    assert main(["glossary", "fetch", "space", "--yes"]) == 0
    assert shl.get_own_translation("Uusi", "smn", "fi") == "Own"
    assert "Uusi -> Uđđâ" in capsys.readouterr().out


def test_words_are_checked_as_those_of_a_file(share, capsys):
    share([note(translations=[word("Hi {name}", "Hei"), word("Uusi", "Uđđâ")])])

    assert main(["glossary", "fetch", "space", "--yes"]) == 0
    assert len(shl.get_glossary()["translations"]) == 1
    assert "translation 1:" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("notes", "message"),
    [
        ([], "has no shared glossary"),
        ([{"content": "[]"}, {"content": None}, "text"], "has no shared glossary"),
        ([note(version=2)], "needs another version of SHL"),
        ("text", "invalid list"),
    ],
)
def test_space_without_a_glossary(share, capsys, notes, message):
    share(notes)
    assert main(["glossary", "fetch", "space", "--yes"]) == 2
    assert message in capsys.readouterr().err


def test_key_is_needed(share, monkeypatch, capsys):
    requests = share([])
    monkeypatch.delenv("MYMEMORY_DEV_API_KEY")

    assert main(["glossary", "fetch", "space"]) == 2
    assert "MYMEMORY_DEV_API_KEY" in capsys.readouterr().err
    assert not requests


def test_error_of_the_service_is_told(share, monkeypatch, capsys):
    share([])

    def refuse(*_, **__):
        raise MyMemoryRateLimitError("Too many requests")

    monkeypatch.setattr(PrivateMyMemoryBackend, "_request", refuse)
    assert main(["glossary", "fetch", "space"]) == 2
    assert "Too many requests" in capsys.readouterr().err


def test_list_that_does_not_end_is_given_up(share, monkeypatch, capsys):
    share(*[[note()]] * 10)
    monkeypatch.setattr(private_mymemory, "MAX_LIST_PAGES", 3)

    assert main(["glossary", "fetch", "space"]) == 2
    assert "does not end" in capsys.readouterr().err
