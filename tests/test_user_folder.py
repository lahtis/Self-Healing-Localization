"""The language files of an installed program are saved for the user."""

import json
import os
from pathlib import Path

import pytest

from shl.engine import LocalizationEngine
from shl.engine.translation.exceptions import NoServiceEnabledError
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


def test_folder_that_only_claims_to_be_writable(tmp_path, monkeypatch):
    # On Windows os.access() says yes, but writing is denied.
    def denied(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(os, "access", lambda *args, **kwargs: True)
    monkeypatch.setattr(Path, "touch", denied)

    assert not user_folder._is_writable(tmp_path)
    assert not user_folder._is_writable(tmp_path / "new" / "locales")


def test_trying_to_write_leaves_nothing(tmp_path):
    assert user_folder._is_writable(tmp_path)
    assert user_folder._is_writable(tmp_path / "new" / "locales")
    assert not list(tmp_path.iterdir())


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


# ----------------------------------------------------------------------
# The user chooses the language into which the program is translated
# ----------------------------------------------------------------------


@pytest.fixture
def start(program, monkeypatch):
    """Starts the program, whose user has Finnish in the system."""
    monkeypatch.setenv("LANG", "fi_FI.UTF-8")
    monkeypatch.setattr("shl.engine.core.load_settings", dict)
    source = program.parent / "source"
    source.mkdir()
    (source / "app.py").write_text('ui_text("a", "One")\n')

    def run(translate_to=None, translate=None, **options):
        def answer(text, target_lang, **_):
            assert translate is not None
            return translate(target_lang)

        monkeypatch.setattr("shl.engine.core.translate_text", answer)
        engine = LocalizationEngine(
            base_lang="en",
            ui_folder=str(program),
            template_folder=str(program.parent / "prompts"),
            app_name="demo",
            **options,
        )
        if translate_to:
            list(engine.translate_to(translate_to, source))
        return engine.ui_text("a", "One")

    return run


def test_chosen_language_is_remembered(start):
    assert start() == "One"
    assert start("sv", lambda language: f"in {language}") == "in sv"
    assert start() == "in sv"
    assert start(lang_code="fi") == "One"
    assert start(config={"language": "fi"}) == "One"

    # Back to the language of the code.
    assert start("en") == "One"
    assert start() == "One"


def test_language_is_not_remembered_after_a_problem(start):
    def no_service(_):
        raise NoServiceEnabledError("none")

    assert start("sv", no_service) == "One"
    assert user_folder.read_language("demo") is None


def test_unknown_language_changes_nothing(start):
    with pytest.raises(ValueError, match="suomi"):
        start("suomi")

    assert user_folder.read_language("demo") is None


def test_without_a_name_nothing_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    engine = LocalizationEngine("fi", "en", config={"m_translation_enabled": False})
    list(engine.translate_to("en", tmp_path))

    assert not list((tmp_path / "home").rglob("shl-language.json"))


def test_texts_in_the_code_can_be_in_any_language(tmp_path, monkeypatch):
    pairs = []

    def answer(text, target_lang, source_lang, **_):
        pairs.append((text, source_lang, target_lang))
        return "Open the file"

    monkeypatch.setattr("shl.engine.core.translate_text", answer)
    (tmp_path / "app.py").write_text('ui_text("a", "打开文件")\n', encoding="utf-8")
    engine = LocalizationEngine(
        base_lang="zh", ui_folder=str(tmp_path / "l"), template_folder=str(tmp_path / "p")
    )
    list(engine.translate_to("en", tmp_path))

    assert pairs == [("打开文件", "zh", "en")]
    assert engine.ui_text("a", "打开文件") == "Open the file"


def test_language_of_the_texts_is_not_guessed(tmp_path, monkeypatch):
    # The setting of the user does not tell the language of this program.
    monkeypatch.setattr("shl.engine.core.load_settings", lambda: {"base_lang": "en"})
    engine = LocalizationEngine(
        ui_folder=str(tmp_path / "l"), template_folder=str(tmp_path / "p")
    )

    with pytest.raises(ValueError, match="base_lang"):
        engine.translate_to("sv", tmp_path)

    assert not (tmp_path / "l" / "swe.json").exists()
