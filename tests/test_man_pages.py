"""The manual pages tell about every command and option."""

import re
from pathlib import Path

import pytest

from shl.cli import main
from shl.extract.cli import main as extract_main
from shl.extract.scanner import DEFAULT_FUNCTION_NAMES
from shl.gui.arguments import parse_arguments

ROOT = Path(__file__).parent.parent
FOLDERS = [ROOT / "man", ROOT / "man" / "fi"]
NAMES = ("shl", "shl-extract", "shl-gui")
SUBCOMMANDS = {
    "glossary": ("keep", "add", "remove", "export", "import", "fetch"),
    "usage": ("limit", "reset"),
}


def read(folder, name):
    """Return the text of a page without the font changes."""
    text = (folder / f"{name}.1").read_text(encoding="utf-8").replace("\\-", "-")
    return re.sub(r"\\f[BIPR]", "", text)


def get_sections(text):
    """Return the text of each command."""
    sections = re.split(r'^\.SS "?shl(?:-extract)? (\w+)|^\.SH ', text, flags=re.MULTILINE)
    return {
        name: body
        for name, body in zip(sections[1::2], sections[2::2], strict=True)
        if name
    }


def get_help(capsys, *arguments, command=main):
    if arguments or command is not main:
        with pytest.raises(SystemExit):
            command([*arguments, "--help"])
    else:
        command(["--help"])

    return capsys.readouterr().out


def find_options(text):
    return set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text)) - {"--help"}


@pytest.mark.parametrize("folder", FOLDERS, ids=["en", "fi"])
def test_every_command_and_option_is_in_the_page(capsys, folder):
    commands = re.findall(r"^  (\w+)  ", get_help(capsys), flags=re.MULTILINE)
    commands.remove("version")
    sections = get_sections(read(folder, "shl"))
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


@pytest.mark.parametrize("folder", FOLDERS, ids=["en", "fi"])
def test_page_of_shl_extract_has_every_command_and_option(capsys, folder):
    page = read(folder, "shl-extract")
    sections = get_sections(page)
    text = get_help(capsys, command=extract_main)
    commands = re.search(r"\{([\w,]+)\}", text)[1].split(",")

    assert set(sections) == set(commands)
    assert find_options(text) <= find_options(page)

    for name in commands:
        options = find_options(get_help(capsys, name, command=extract_main))
        assert options <= find_options(sections[name]), name


@pytest.mark.parametrize("folder", FOLDERS, ids=["en", "fi"])
def test_page_of_shl_gui_has_every_option(capsys, folder):
    with pytest.raises(SystemExit):
        parse_arguments(["shl-gui", "--help"])

    options = find_options(capsys.readouterr().out)
    assert options and options <= find_options(read(folder, "shl-gui"))


@pytest.mark.parametrize("folder", FOLDERS, ids=["en", "fi"])
def test_functions_that_are_read_are_in_the_page(folder):
    page = read(folder, "shl-extract")

    for name in DEFAULT_FUNCTION_NAMES:
        assert re.search(rf"^\.BR? {name}( ,| \.|$)", page, flags=re.MULTILINE), name


@pytest.mark.parametrize("name", NAMES)
def test_pages_have_the_same_content(name):
    english, finnish = (read(folder, name) for folder in FOLDERS)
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

    for target, folder in (("man1", "man"), ("fi/man1", "man/fi")):
        files = ", ".join(f'"{folder}/{name}.1"' for name in NAMES)
        assert f'"share/man/{target}" = [{files}]' in settings
