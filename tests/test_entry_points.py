"""Tests for the shl command and SHL's own preload hook."""
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest

import shl
from shl.cli import main
from shl.engine import LocalizationEngine
from shl.engine.translation import translate_text

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _entry_points(section):
    """Read one entry point table (tomllib needs Python 3.11+)."""
    lines = PYPROJECT.read_text("utf-8").splitlines()
    start = lines.index(section) + 1
    entries = {}
    for line in lines[start:]:
        if line.startswith("["):
            break
        if "=" in line:
            name, value = line.split("=", 1)
            entries[name.strip()] = value.strip().strip('"')
    return entries


def test_shl_command_points_to_cli():
    scripts = _entry_points("[project.scripts]")
    entry = EntryPoint("shl", scripts["shl"], "console_scripts")

    assert entry.load() is main


def test_preload_hook_registers_shl_features():
    hooks = _entry_points('[project.entry-points."shl.preloaders"]')
    hook = EntryPoint("shl", hooks["shl"], "shl.preloaders").load()
    manager = shl.PreloaderManager()

    hook(manager)

    assert manager.get("shl.translate") is translate_text
    assert manager.get("shl.engine") is LocalizationEngine


@pytest.mark.parametrize("argv", [["version"], ["--version"], ["-v"]])
def test_version(argv, capsys):
    assert main(argv) == 0
    assert capsys.readouterr().out == f"shl {shl.__version__}\n"


def test_help_is_shown_without_arguments(capsys):
    assert main([]) == 0
    assert "Usage: shl <command>" in capsys.readouterr().out


def test_unknown_command_fails(capsys):
    assert main(["nope"]) == 2
    assert "unknown command" in capsys.readouterr().err


def test_extract_writes_keys(tmp_path):
    (tmp_path / "app.py").write_text('ui_text("greeting", "Hello")\n')
    output = tmp_path / "en.json"

    assert main(["extract", str(tmp_path), "--output", str(output)]) == 0
    assert "greeting" in output.read_text("utf-8")
