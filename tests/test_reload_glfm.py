"""reload_glfm() reads the file that the engine already uses."""

import json

import pytest

from shl.engine.core import LocalizationEngine


def _write(path, fallback):
    path.write_text(
        json.dumps(
            {
                "aaa": {"iso639_3": "aaa", "bcp47": "aaa", "fallback": fallback},
                "bbb": {"iso639_3": "bbb", "bcp47": "bbb", "fallback": ""},
                "ccc": {"iso639_3": "ccc", "bcp47": "ccc", "fallback": ""},
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def glfm(tmp_path):
    path = tmp_path / "glfm.json"
    _write(path, "bbb")
    return path


@pytest.fixture
def engine(tmp_path, glfm):
    return LocalizationEngine(
        lang_code="aaa",
        base_lang="ccc",
        ui_folder=str(tmp_path / "locales"),
        template_folder=str(tmp_path / "prompts"),
        glfm_path=str(glfm),
    )


def test_custom_file_stays_in_use(engine):
    engine.reload_glfm()

    assert set(engine.validator.languages) == {"aaa", "bbb", "ccc"}
    assert engine.glfm_fallback[0] == "bbb"


def test_changes_in_the_file_are_read(engine, glfm):
    _write(glfm, "ccc")

    engine.reload_glfm()

    assert engine.glfm_fallback[0] == "ccc"


@pytest.mark.parametrize("damage", ["broken", "missing"])
def test_unreadable_file_keeps_the_data_in_use(engine, glfm, damage):
    if damage == "broken":
        glfm.write_text("{", encoding="utf-8")
    else:
        glfm.unlink()

    engine.reload_glfm()

    assert engine.validator.is_loaded
    assert engine.glfm_fallback[0] == "bbb"


def test_preload_keeps_the_custom_file(engine):
    list(engine.preload(include_translation=False))

    assert set(engine.validator.languages) == {"aaa", "bbb", "ccc"}


def test_file_of_shl_is_reloaded(tmp_path):
    engine = LocalizationEngine(
        ui_folder=str(tmp_path / "locales"),
        template_folder=str(tmp_path / "prompts"),
    )
    before = engine.validator.languages

    engine.reload_glfm()

    assert engine.validator.languages == before
    assert engine.validator.languages is not before
