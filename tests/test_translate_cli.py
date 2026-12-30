"""shl translate makes a translation, and shl sync adds the missing texts."""

import json

import pytest

from shl.cli import main
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    NoServiceAnsweredError,
    NoServiceEnabledError,
)

CODE = 'ui_text("a", "One")\nui_text("b", "Two", context="A number.")\n'


@pytest.fixture
def program(tmp_path, monkeypatch):
    """A program with source code but no language files."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(CODE)
    return tmp_path


@pytest.fixture
def service(monkeypatch):
    """Answer as the services. The answer of a text can be an error or None."""

    class Service:
        def __init__(self):
            self.answers = {}
            self.asked = []
            self.contexts = {}

        def translate(self, text, target_lang, request=None, **_):
            self.asked.append((text, target_lang))
            self.contexts[text] = request.context if request else None
            answer = self.answers.get(text, f"{target_lang}:{text}")

            if isinstance(answer, Exception):
                raise answer

            return answer

    service = Service()
    monkeypatch.setattr("shl.engine.core.translate_text", service.translate)
    return service


def read(program, language):
    return json.loads((program / "locales" / f"{language}.json").read_text("utf-8"))


def write(program, **files):
    folder = program / "locales"
    folder.mkdir(exist_ok=True)

    for name, texts in files.items():
        (folder / f"{name}.json").write_text(json.dumps(texts), encoding="utf-8")


def names(program):
    return sorted(path.name for path in (program / "locales").iterdir())


def run(command, *arguments, base_lang="en"):
    base = ["--base-lang", base_lang] if base_lang else []
    return main([command, "locales", *arguments, *base])


def test_program_is_translated_into_several_languages(program, service, capsys):
    assert run("translate", "fi", "pt-BR", "--source", "src") == 0

    assert names(program) == ["eng.json", "fin.json", "por.json"]
    assert read(program, "eng") == {"a": "One", "b": "Two"}
    assert read(program, "fin") == {"a": "fi:One", "b": "fi:Two"}
    # The region matters to some services.
    assert read(program, "por")["a"].lower() == "pt-br:one"
    assert service.contexts["Two"] == "A number."
    assert "fin  2 translated, 0 missing" in capsys.readouterr().out


def test_only_the_language_files_are_made(program, service):
    run("translate", "fi", "--source", "src")
    assert sorted(path.name for path in program.iterdir()) == ["locales", "src"]


@pytest.mark.parametrize("languages", [["fi", "fin", "Finnish"], ["Finnish", "fi"]])
def test_same_language_is_translated_once(program, service, languages):
    assert run("translate", *languages, "--source", "src") == 0
    assert len(service.asked) == 2
    assert names(program) == ["eng.json", "fin.json"]


def test_translate_keeps_translations_but_not_original_texts(program, service):
    write(program, eng={"a": "One", "b": "Two"}, fin={"a": "Yksi", "b": "Two"})
    assert run("translate", "fi") == 0
    assert read(program, "fin") == {"a": "Yksi", "b": "fi:Two"}


def test_sync_adds_missing_texts_to_every_language(program, service):
    write(
        program,
        eng={"a": "One", "made.in.code": "Three"},
        fin={"a": "Yksi"},
        swe={"a": "One"},
    )
    assert run("sync", "--source", "src") == 0

    assert read(program, "eng")["b"] == "Two"
    assert read(program, "fin")["a"] == "Yksi"
    assert set(read(program, "fin")) == {"a", "b", "made.in.code"}
    # A text of the file is not changed, even if it is the original one.
    assert read(program, "swe")["a"] == "One"
    assert sorted(service.asked) == sorted(
        (text, language) for text in ("Two", "Three") for language in ("fin", "swe")
    )


def test_sync_works_without_the_source_code(program, service):
    write(program, eng={"a": "One"}, fin={})
    assert run("sync") == 0
    assert read(program, "fin") == {"a": "fin:One"}

    service.asked.clear()
    assert run("sync") == 0
    assert not service.asked


def test_missing_text_is_told(program, service, capsys):
    service.answers["Two"] = None
    assert run("translate", "fi", "--source", "src") == 1

    output = capsys.readouterr().out
    assert "fin  1 translated, 1 missing" in output
    assert "not translated: b" in output
    assert "not translated: a" not in output


def test_unsupported_language_does_not_stop_the_others(program, service, capsys):
    def translate(text, target_lang, **_):
        if target_lang == "se":
            raise LanguageNotSupportedError("no")
        return f"{target_lang}:{text}"

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("shl.engine.core.translate_text", translate)
        assert run("translate", "se", "fi", "--source", "src") == 1

    assert "not supported" in capsys.readouterr().out
    # An empty file would make shl sync try the language every time.
    assert names(program) == ["eng.json", "fin.json"]


@pytest.mark.parametrize(
    "error", [NoServiceEnabledError("off"), NoServiceAnsweredError("down")]
)
def test_command_stops_if_no_service_can_be_used(program, service, capsys, error):
    service.answers = {"One": error, "Two": error}
    assert run("translate", "fi", "sv", "--source", "src") == 2
    assert "error: " in capsys.readouterr().err
    assert "sv" not in {language for _, language in service.asked}
    assert names(program) == ["eng.json"]


def test_finished_translations_stay_when_the_user_stops(program, service, capsys):
    def translate(text, target_lang, **_):
        if text == "Two":
            raise KeyboardInterrupt
        return f"{target_lang}:{text}"

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("shl.engine.core.translate_text", translate)
        assert run("translate", "fi", "--source", "src") == 2

    assert read(program, "fin") == {"a": "fi:One"}
    assert "Stopped" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["translate", "xx", "--source", "src"], "Unknown language"),
        (["translate", "eng", "--source", "src"], "already in 'eng'"),
        (["translate", "fi"], "original texts were not found"),
        (["translate", "fi", "--source", "nowhere"], "not a folder"),
        (["sync", "--source", "src"], "not a folder"),
    ],
)
def test_nothing_is_made_after_a_wrong_argument(
    program, service, capsys, arguments, message
):
    assert run(*arguments) == 2
    assert message in capsys.readouterr().err
    assert not service.asked
    assert not (program / "locales").exists()


def test_sync_needs_a_translation(program, service, capsys):
    write(program, eng={"a": "One"})
    assert run("sync") == 2
    assert "shl translate" in capsys.readouterr().err


def test_language_of_the_texts_must_be_known(program, service, capsys):
    assert run("translate", "fi", "--source", "src", base_lang=None) == 2
    assert "--base-lang" in capsys.readouterr().err

    (program / "config.conf").write_text("[SETTINGS]\nbase_lang = en\n")
    assert run("translate", "fi", "--source", "src", base_lang=None) == 0
