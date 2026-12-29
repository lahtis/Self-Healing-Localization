"""Several programs can use the same language files."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from shl.engine import core
from shl.engine.core import LocalizationEngine
from shl.engine.localizer import Localizer
from shl.engine.template_localizer import TemplateLocalizer
from shl.gui.preload import _save_json
from shl.utils import language_file
from shl.utils.language_file import locked_folder, merge_texts

ROOT = Path(language_file.__file__).parents[2]
PROGRAMS = 4
TEXTS = 40

PROGRAM = """
import sys
from shl.engine.localizer import Localizer
from shl.engine.template_localizer import TemplateLocalizer
kind, folder, number, count = sys.argv[1:]
print("ready", flush=True)
sys.stdin.readline()
localizer = globals()[kind]("fin", "eng", folder)
for index in range(int(count)):
    localizer[f"{number} {index}"] = "text"
"""


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, texts):
    path.write_text(json.dumps(texts), encoding="utf-8")


@pytest.fixture(params=[Localizer, TemplateLocalizer])
def kind(request):
    return request.param


@pytest.fixture
def path(kind, tmp_path):
    """The language file of the class."""
    localizer = kind("fin", "eng", str(tmp_path))
    file = tmp_path / localizer.lang_file
    file.unlink()
    return file


@pytest.mark.skipif(language_file.fcntl is None, reason="needs fcntl")
def test_no_text_of_another_program_is_lost(kind, path):
    programs = [
        subprocess.Popen(
            [sys.executable, "-c", PROGRAM, kind.__name__,
             str(path.parent), str(number), str(TEXTS)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        for number in range(PROGRAMS)
    ]

    # The programs also create the file at the same time.
    for program in programs:
        assert program.stdout.readline() == "ready\n"
    for program in programs:
        program.stdin.write("\n")
        program.stdin.flush()
    for program in programs:
        program.communicate(timeout=60)
        assert program.returncode == 0

    assert len(read(path)) == PROGRAMS * TEXTS
    assert list(path.parent.iterdir()) == [path]


def test_edits_made_by_hand_are_kept(kind, path):
    write(path, {"a": "A", "b": "B", "c": "C"})
    localizer = kind("fin", "eng", str(path.parent))
    texts = getattr(localizer, "texts", None) or localizer.templates

    write(path, {"a": "edited", "c": "C", "new": "N"})
    localizer["d"] = "D"

    expected = {"a": "edited", "c": "C", "new": "N", "d": "D"}
    assert read(path) == expected
    assert texts == expected


def test_missing_text_is_read_from_the_file(kind, path):
    localizer = kind("fin", "eng", str(path.parent))
    write(path, {"a": "from another program"})

    assert localizer.get("a", "default") == "from another program"


@pytest.mark.parametrize("content", [None, "{broken"])
def test_removed_or_broken_file_is_written_again(kind, path, content):
    write(path, {"a": "A"})
    localizer = kind("fin", "eng", str(path.parent))
    path.unlink()
    if content:
        path.write_text(content)

    localizer["b"] = "B"

    assert read(path) == {"a": "A", "b": "B"}


@pytest.mark.parametrize(
    "known, mine, file, merged",
    [
        ({"a": 1}, {"a": 2}, {"a": 1}, {"a": 2}),
        ({"a": 1}, {"a": 1}, {"a": 2}, {"a": 2}),
        ({"a": 1}, {"a": 2}, {"a": 3}, {"a": 2}),
        ({"a": 1}, {}, {"a": 1, "b": 2}, {"b": 2}),
        ({"a": 1}, {"a": 1}, {}, {}),
        ({}, {"b": 1, "a": 2}, {"c": 3}, {"c": 3, "b": 1, "a": 2}),
    ],
)
def test_merge(known, mine, file, merged):
    result = merge_texts(known, mine, file)
    assert list(result.items()) == list(merged.items())


@pytest.fixture
def engine(tmp_path):
    return LocalizationEngine(
        "fin",
        "eng",
        ui_folder=str(tmp_path / "ui"),
        template_folder=str(tmp_path / "prompts"),
        config={"m_translation_enabled": True},
    )


def test_text_of_another_program_is_not_translated_again(
    engine, tmp_path, monkeypatch
):
    monkeypatch.setattr(core, "translate_text", None)
    write(tmp_path / "ui" / "fin.json", {"open": "Avaa"})

    assert engine.ui_text("open", "Open") == "Avaa"


def test_edit_made_during_a_translation_is_kept(engine, tmp_path, monkeypatch):
    file = tmp_path / "ui" / "fin.json"

    def translate(text, **options):
        write(file, {"open": "by hand"})
        return "by machine"

    monkeypatch.setattr(core, "translate_text", translate)

    assert engine.ui_text("open", "Open") == "by hand"
    assert read(file) == {"open": "by hand"}


def test_gui_preload_keeps_the_texts_of_others(tmp_path):
    file = tmp_path / "fin.json"
    write(file, {"a": "by hand", "b": "B"})
    texts = {"a": "by machine", "c": "C"}

    assert _save_json(file, texts)
    assert read(file) == texts == {"a": "by hand", "b": "B", "c": "C"}


@pytest.mark.skipif(language_file.fcntl is None, reason="needs fcntl")
def test_stopped_program_does_not_stop_others(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(language_file, "LOCK_TIMEOUT_SECONDS", 0.05)
    start = time.monotonic()

    with locked_folder(tmp_path), locked_folder(tmp_path):
        assert time.monotonic() - start < 5

    assert "Another program keeps" in caplog.text


def test_saving_works_without_a_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(language_file, "fcntl", None)

    assert Localizer("fin", "eng", str(tmp_path)).set_text("a", "A")
    assert read(tmp_path / "fin.json") == {"a": "A"}
