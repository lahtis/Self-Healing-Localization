"""The engine uses the settings saved by the project and the user."""

import json
from pathlib import Path

import pytest

from shl.config import settings
from shl.engine import LocalizationEngine
from shl.engine.localizer import Localizer
from shl.engine.template_localizer import TemplateLocalizer


@pytest.fixture(autouse=True)
def system_language(monkeypatch):
    """The language of the system is Swedish."""
    monkeypatch.delenv("SHL_LANGUAGE", raising=False)
    monkeypatch.setenv("LANG", "sv_SE.UTF-8")


@pytest.fixture
def user(monkeypatch):
    """The content of shl-config.json."""
    content = {}
    monkeypatch.setattr(settings, "get_config_value", content.get)
    return content


@pytest.fixture(autouse=True)
def _no_real_settings(user):
    """Keep the settings of the computer out of the tests."""


def write_project(text):
    Path("config.conf").write_text(f"[SETTINGS]\n{text}", encoding="utf-8")


def language(engine):
    return engine.ui_localizer.lang_code


def test_system_language_is_used_when_nothing_is_saved():
    assert language(LocalizationEngine()) == "swe"


def test_language_of_the_user_comes_before_the_system(user):
    user["general"] = {"language": "fin"}

    assert language(LocalizationEngine()) == "fin"


def test_language_of_the_project_comes_before_the_system():
    write_project("language = fin")

    assert language(LocalizationEngine()) == "fin"


def test_saved_language_comes_before_the_environment_variable(monkeypatch, user):
    monkeypatch.setenv("SHL_LANGUAGE", "deu")
    assert language(LocalizationEngine()) == "deu"

    user["general"] = {"language": "fin"}
    assert language(LocalizationEngine()) == "fin"


def test_project_comes_before_the_user_one_setting_at_a_time(user):
    user["general"] = {"language": "fin", "m_translation_enabled": True}
    write_project("language = est")
    engine = LocalizationEngine()

    assert language(engine) == "est"
    assert engine.m_translation_enabled is True


def test_code_comes_before_the_saved_settings(user):
    user["general"] = {"m_translation_enabled": True}
    write_project("language = fin\nbase_lang = deu\nfallback_to_base = false")
    engine = LocalizationEngine(
        lang_code="est",
        base_lang="eng",
        config={"m_translation_enabled": False, "fallback_to_base": True},
    )

    assert language(engine) == "est"
    assert engine.ui_localizer.base_lang == "eng"
    assert engine.m_translation_enabled is False
    assert engine.fallback_to_base is True


def test_every_setting_is_read_and_comments_are_left_out():
    write_project(
        "language = fin        # Finnish\n"
        "base_lang = deu       ; German\n"
        "m_translation_enabled = yes  # on\n"
        "fallback_to_base = false\n"
    )
    engine = LocalizationEngine()

    assert language(engine) == "fin"
    assert engine.ui_localizer.base_lang == "deu"
    assert engine.m_translation_enabled is True
    assert engine.fallback_to_base is False


def test_false_as_text_turns_translation_off(user):
    user["general"] = {"m_translation_enabled": "false"}

    assert LocalizationEngine().m_translation_enabled is False


@pytest.mark.parametrize("text", ["", "language =", "m_translation_enabled = maybe"])
def test_empty_and_unknown_values_are_ignored(text):
    write_project(text)
    engine = LocalizationEngine()

    assert language(engine) == "swe"
    assert engine.m_translation_enabled is False


@pytest.mark.parametrize("content", [b"language = fin", b"[SETTINGS\n", b"\xff\xfe\x00"])
def test_broken_project_file_does_not_stop_the_engine(content):
    Path("config.conf").write_bytes(content)

    assert language(LocalizationEngine()) == "swe"


@pytest.mark.parametrize("general", [None, [], "fin", {"language": 5}])
def test_wrong_types_in_the_user_file_are_ignored(user, general):
    user["general"] = general

    assert language(LocalizationEngine()) == "swe"


def test_other_project_settings_are_not_kept():
    write_project("language = fin\npassword = secret")

    assert "secret" not in json.dumps(LocalizationEngine().get_stats(), default=str)


def test_localizers_use_the_same_order(user):
    user["general"] = {"language": "fin"}
    assert Localizer().lang_code == "fin"
    assert TemplateLocalizer().lang_code == "fin"

    write_project("language = est")
    assert Localizer().lang_code == "est"
    assert TemplateLocalizer().lang_code == "est"


@pytest.fixture
def warnings(monkeypatch, caplog):
    """The warnings about config.conf, as if nothing was logged before."""
    monkeypatch.setattr(settings, "_reported", [])
    return lambda: [
        record.getMessage().partition(": ")[2]
        for record in caplog.records
        if record.name == settings.__name__
    ]


@pytest.mark.parametrize(
    "text, message",
    [
        ("langauge = fin", "Unknown setting langauge. Did you mean language?"),
        ("Base_lnag = fin", "Unknown setting base_lnag. Did you mean base_lang?"),
        (
            "m_translation = true",
            "Unknown setting m_translation. Did you mean m_translation_enabled?",
        ),
        (
            "fallback_to_base = maybe",
            "fallback_to_base must be true or false. It is ignored.",
        ),
    ],
)
def test_mistake_in_the_project_file_is_logged_once(warnings, text, message):
    write_project(text)

    LocalizationEngine()
    LocalizationEngine()

    assert warnings() == [message]


def test_settings_of_the_application_are_not_reported(warnings):
    write_project(
        "language = fin\nlanguages = fin, swe\npassword = x\ntheme = dark\n"
        "timeout_minutes = 5\nusername = y\nport = 8080\ndatabase = z"
    )

    assert language(LocalizationEngine()) == "fin"
    assert warnings() == []


@pytest.mark.parametrize("name", ["settings", "SETTING", "Settings"])
def test_misspelled_section_is_reported(warnings, name):
    Path("config.conf").write_text(f"[{name}]\nlanguage = fin\n", encoding="utf-8")
    LocalizationEngine()

    assert warnings() == [f"Unknown section [{name}]. Did you mean [SETTINGS]?"]


def test_file_without_a_section_for_shl_is_not_reported(warnings):
    Path("config.conf").write_text("[DATABASE]\nhost = x\n", encoding="utf-8")
    LocalizationEngine()

    assert warnings() == []


def test_mistake_is_logged_again_after_it_has_been_corrected(warnings):
    for text in ("langauge = fin", "language = fin", "langauge = fin"):
        write_project(text)
        settings.load_settings()

    assert len(warnings()) == 2


def test_wrong_project_value_does_not_hide_the_value_of_the_user(user):
    user["general"] = {"m_translation_enabled": True}
    write_project("m_translation_enabled = maybe")

    assert LocalizationEngine().m_translation_enabled is True
