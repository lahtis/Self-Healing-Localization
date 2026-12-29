"""The names and values in shl-config.json are checked."""

import ast
import json
from pathlib import Path

import pytest

import shl
from shl.config import config as config_module
from shl.config.config_check import REQUIRED, SETTINGS, check_config
from shl.engine.translation import router

DEFAULTS = config_module._create_default_config()


def _names(section, prefix=""):
    for name, value in section.items():
        if isinstance(value, dict):
            yield from _names(value, f"{prefix}{name}.")
        else:
            yield prefix + name


def _names_in_the_code():
    """Yield every setting that the code reads with a fixed name."""
    prefixes = {"get_config_value": "", "get_ttl": "ttl."}

    for path in Path(shl.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in prefixes
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                yield prefixes[node.func.id] + node.args[0].value


def test_settings_of_a_new_installation_are_right():
    assert check_config(DEFAULTS, DEFAULTS) == (DEFAULTS, [])


def test_every_setting_in_the_code_is_known():
    names = set(_names_in_the_code())
    sections = {name for name in names if any(s.startswith(f"{name}.") for s in SETTINGS)}

    assert "cache.ttl" in names
    assert names - sections <= set(SETTINGS)


def test_every_required_setting_has_a_default():
    assert set(REQUIRED) <= set(_names(DEFAULTS)) & set(SETTINGS)


@pytest.mark.parametrize(
    "config, message",
    [
        ({"general": {"langauge": "fin"}}, "general.langauge. Did you mean general.language?"),
        ({"genral": {"language": "fin"}}, "genral. Did you mean general?"),
        ({"m_translation_enabled": True}, "Did you mean general.m_translation_enabled?"),
        ({"providers": {"Local": {}}}, "Did you mean providers.local?"),
        ({"cache": {"xyzzy": 1}}, "Unknown setting cache.xyzzy."),
    ],
)
def test_unknown_name_is_reported_and_kept(config, message):
    checked, problems = check_config(config, DEFAULTS)

    assert len(problems) == 1
    assert problems[0].endswith(message)
    assert set(_names(config)) <= set(_names(checked))


@pytest.mark.parametrize(
    "path, value",
    [
        ("general.language", 5),
        ("general.m_translation_enabled", "maybe"),
        ("reload.check_interval", "1"),
        ("reload.check_interval", -1),
        ("reload.check_interval", True),
        ("reload.enabled", "false"),
        ("providers.libretranslate.url", "localhost:5000"),
        ("providers.libretranslate.url", "http://"),
        ("providers.libretranslate.url", 5000),
        ("providers.local", "http://localhost:5000"),
        ("general", ["fin"]),
    ],
)
def test_wrong_value_is_reported_and_left_out(path, value):
    *sections, name = path.split(".")
    config = {name: value}

    for section in reversed(sections):
        config = {section: config}

    checked, problems = check_config(config, DEFAULTS)

    assert len(problems) == 1
    assert problems[0].startswith(f"{path} must be ")
    assert problems[0].endswith("It is ignored.")

    for section in sections:
        checked = checked[section]

    assert name not in checked


@pytest.mark.parametrize(
    "config, count",
    [
        ({}, 0),
        ({"cache": None}, 0),
        ({"cache": {"ttl": None}}, 0),
        ({"cache": "yes"}, 1),
        ({"cache": {"ttl": "3600", "max_size": 0, "cache_persist": "no"}}, 3),
    ],
)
def test_required_settings_always_have_a_value(config, count):
    checked, problems = check_config(config, DEFAULTS)

    assert len(problems) == count
    assert checked["cache"] == {
        name: DEFAULTS["cache"][name]
        for name in ("cache_persist", "ttl", "max_size")
    }


@pytest.mark.parametrize("value", [True, False, "true", "No", "1"])
def test_switch_may_be_text(value):
    config = {"general": {"fallback_to_base": value}}

    assert check_config(config, DEFAULTS)[1] == []


def test_null_means_that_the_setting_is_not_given():
    config = {"general": {"language": None}, "providers": {"local": {"url": None}}}

    assert check_config(config, DEFAULTS)[1] == []


def test_value_is_never_shown():
    secret = "https-secret-value"
    config = {
        "providers": {"libretranslate": {"url": secret, "api_key": secret}},
        "cache": {"ttl": secret},
    }

    problems = check_config(config, DEFAULTS)[1]

    assert len(problems) == 3
    assert secret not in " ".join(problems)


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "shl-config.json"
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)
    monkeypatch.setattr(config_module, "BACKUP_PATH", tmp_path / "backup")

    for name in ("_config_cache", "_config_mtime", "_config_loaded"):
        monkeypatch.setattr(config_module, name, getattr(config_module, name))

    return path


def test_loading_logs_the_problems_and_keeps_the_file(config_file, caplog):
    text = json.dumps({"general": {"langauge": "fin"}, "cache": {"ttl": "x"}})
    config_file.write_text(text, encoding="utf-8")

    assert config_module.load_config(force=True)

    assert "Did you mean general.language?" in caplog.text
    assert "cache.ttl must be a number" in caplog.text
    assert config_module.get_config_value("cache.ttl") == DEFAULTS["cache"]["ttl"]
    assert config_file.read_text(encoding="utf-8") == text
    assert not config_module.BACKUP_PATH.exists()


def test_microsoft_can_be_marked_unavailable():
    """The wait was read with a wrong name, so it had no value."""
    try:
        router._ms_registry.mark_unavailable()
        assert not router._ms_registry.is_available()
    finally:
        router._ms_registry.clear()
