"""The language files of an installed program are saved for the user."""

import json
import os
from pathlib import Path

import pytest

from shl.engine import LocalizationEngine
from shl.utils import user_folder
from shl.utils.user_folder import get_writable_folder


def write(folder, **files):
    folder.mkdir(parents=True, exist_ok=True)
    for language, texts in files.items():
        (folder / f"{language}.json").write_text(json.dumps(texts), encoding="utf-8")


def read(folder, language):
    return json.loads((Path(folder) / f"{language}.json").read_text("utf-8"))


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Folder of a program that cannot be written, and a home folder."""
    folder = tmp_path / "program" / "locales"
    write(folder, eng={"a": "One"})
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(
        user_folder, "_is_writable", lambda path: "program" not in path.parts
    )
    return folder


def choose(folder):
    return get_writable_folder(str(folder), "demo", "locales", "en")


def test_writable_folder_is_used(tmp_path):
    assert choose(tmp_path / "new" / "locales") == str(tmp_path / "new" / "locales")


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a user")
def test_folder_without_write_permission(tmp_path):
    tmp_path.chmod(0o555)
    try:
        assert not user_folder._is_writable(tmp_path)
        assert not user_folder._is_writable(tmp_path / "new" / "locales")
    finally:
        tmp_path.chmod(0o755)


def test_files_are_copied_to_the_user(program, tmp_path):
    write(program, fin={"a": "Yksi"})
    folder = choose(program)

    assert folder == str(tmp_path / "home" / ".config" / "demo" / "locales")
    assert read(folder, "eng") == {"a": "One"}
    assert read(folder, "fin") == {"a": "Yksi"}


def test_program_update_brings_new_texts(program):
    folder = Path(choose(program))
    write(folder, fin={"a": "Oma", "b": "Two"})
    write(program, eng={"a": "First", "b": "Two"}, fin={"a": "Yksi", "b": "Kaksi"})
    choose(program)

    # The own text stays, and the one that was still in English does not.
    assert read(folder, "fin") == {"a": "Oma", "b": "Kaksi"}
    assert read(folder, "eng") == {"a": "First", "b": "Two"}


def test_older_file_name_in_the_program(program):
    write(program, fi={"a": "Vanha", "b": "Kaksi"}, fin={"a": "Yksi"})

    assert read(choose(program), "fin") == {"a": "Yksi", "b": "Kaksi"}


def test_broken_file_does_not_stop_the_program(program):
    (program / "fin.json").write_text("{broken", encoding="utf-8")

    assert read(choose(program), "eng") == {"a": "One"}


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "../x"])
def test_name_must_be_a_folder_name(tmp_path, name):
    with pytest.raises(ValueError):
        get_writable_folder(str(tmp_path), name, "locales", "en")


def test_engine_saves_for_the_user(program, tmp_path, monkeypatch):
    monkeypatch.setattr("shl.engine.core.translate_text", lambda text, **_: "Yksi")
    options = {
        "lang_code": "fi",
        "base_lang": "en",
        "ui_folder": str(program),
        "template_folder": str(program.parent / "prompts"),
        "app_name": "demo",
    }
    engine = LocalizationEngine(config={"m_translation_enabled": True}, **options)
    assert engine.ui_text("a", "One") == "Yksi"

    later = LocalizationEngine(config={"m_translation_enabled": False}, **options)
    assert later.ui_text("a", "One") == "Yksi"
    assert not (program / "fin.json").exists()
