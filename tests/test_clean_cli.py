"""shl clean deletes an old language file only when nothing is lost."""

import json
import os

import pytest

from shl.cli import main


@pytest.fixture
def folder(tmp_path):
    def create(**files):
        for name, content in files.items():
            text = content if isinstance(content, str) else json.dumps(content)
            (tmp_path / f"{name}.json").write_text(text, encoding="utf-8")
        return tmp_path

    return create


def names(path):
    return sorted(file.name for file in path.iterdir())


TEXTS = {"a": "Yksi", "b": "Kaksi"}


@pytest.mark.parametrize("old", ["fi", "fi-FI", "fi-fi", "lang_fi", "lang_fin"])
def test_old_file_is_deleted_only_when_told(folder, capsys, old):
    path = folder(**{old: TEXTS, "fin": {**TEXTS, "c": "Kolme"}})

    assert main(["clean", str(path)]) == 0
    assert names(path) == sorted([f"{old}.json", "fin.json"])
    assert "Nothing was deleted" in capsys.readouterr().out

    assert main(["clean", str(path), "--delete"]) == 0
    assert names(path) == ["fin.json"]
    assert json.loads((path / "fin.json").read_text("utf-8"))["c"] == "Kolme"


@pytest.mark.parametrize(
    "files, reason",
    [
        ({"fi": TEXTS}, "fin.json does not exist"),
        ({"fi": TEXTS, "fin": {"a": "Yksi"}}, "texts missing from fin.json: 1"),
        ({"fi": TEXTS, "fin": {"a": "Yksi", "b": "2"}}, "texts different in fin.json: 1"),
        ({"fi": "{", "fin": TEXTS}, "fi.json cannot be read"),
        ({"fi": "[]", "fin": TEXTS}, "fi.json cannot be read"),
        ({"fi": TEXTS, "fin": "{"}, "fin.json cannot be read"),
        # Another script is another language file.
        ({"zh-Hant": TEXTS, "zho": TEXTS}, "zho-Hant.json does not exist"),
    ],
)
def test_file_that_is_needed_is_kept(folder, capsys, files, reason):
    path = folder(**files)
    before = names(path)

    assert main(["clean", str(path), "--delete"]) == 0
    assert names(path) == before
    assert reason in capsys.readouterr().out


def test_other_files_are_not_touched(folder, capsys):
    path = folder(config=TEXTS, ui=TEXTS, fin=TEXTS, eng=TEXTS)
    (path / "fi.json.bak").write_text("{}")
    before = names(path)

    assert main(["clean", str(path), "--delete"]) == 0
    assert names(path) == before
    assert "No old language files" in capsys.readouterr().out


def test_link_is_kept(folder):
    path = folder(fin=TEXTS)
    os.symlink(path / "fin.json", path / "fi.json")

    assert main(["clean", str(path), "--delete"]) == 0
    assert names(path) == ["fi.json", "fin.json"]


def test_folder_that_does_not_exist(tmp_path):
    assert main(["clean", str(tmp_path / "none"), "--delete"]) == 2
