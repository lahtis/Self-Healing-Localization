"""The manual pages tell about every command and option of shl."""

import re
from pathlib import Path

import pytest

from shl.cli import main

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "man" / "shl.1", ROOT / "man" / "fi" / "shl.1"]
SUBCOMMANDS = {
    "glossary": ("keep", "add", "remove", "export", "import", "fetch"),
    "usage": ("limit", "reset"),
}


def read(page):
    """Return the text of a page without the font changes."""
    text = page.read_text(encoding="utf-8").replace("\\-", "-")
    return re.sub(r"\\f[BIPR]", "", text)


def get_sections(text):
    """Return the text of each command."""
    sections = re.split(r'^\.SS "?shl (\w+)|^\.SH ', text, flags=re.MULTILINE)
    return {
        name: body
        for name, body in zip(sections[1::2], sections[2::2], strict=True)
        if name
    }


def get_help(capsys, *arguments):
    if arguments:
        with pytest.raises(SystemExit):
            main([*arguments, "--help"])
    else:
        main(["--help"])

    return capsys.readouterr().out


def find_options(text):
    return set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text)) - {"--help"}


@pytest.mark.parametrize("page", PAGES, ids=["en", "fi"])
def test_every_command_and_option_is_in_the_page(capsys, page):
    commands = re.findall(r"^  (\w+)  ", get_help(capsys), flags=re.MULTILINE)
    commands.remove("version")
    sections = get_sections(read(page))
    assert set(sections) == set(commands)

    for command in commands:
        names = SUBCOMMANDS.get(command, ())
        texts = [get_help(capsys, command)]
        texts += [get_help(capsys, command, name) for name in names]
        # shl sync has the options of shl translate.
        same = sections["translate"] if command == "sync" else ""

        missing = find_options(" ".join(texts)) - find_options(sections[command] + same)
        assert not missing, command

        for name in names:
            assert re.search(rf"^{name} ", sections[command], flags=re.MULTILINE), name


def test_pages_have_the_same_content():
    english, finnish = map(read, PAGES)
    assert find_options(english) == find_options(finnish)

    for macro in ("SH", "SS", "TP", "EX"):
        lines = [
            len(re.findall(rf"^\.{macro}\b", text, flags=re.MULTILINE))
            for text in (english, finnish)
        ]
        assert lines[0] == lines[1], macro


def test_pages_are_installed():
    # Python 3.10 has no tomllib.
    settings = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"share/man/man1" = ["man/shl.1"]' in settings
    assert '"share/man/fi/man1" = ["man/fi/shl.1"]' in settings
