"""
File: shl/config/settings.py
License: MIT
Description:
    Reads the saved settings of the localization engine, such as the
    language of the user interface.

    There are two places, and the first one that has a setting is used:

    1. The project: [SETTINGS] in config.conf in the working directory.
    2. The user: "general" in ~/.config/shl/shl-config.json.
"""

import configparser
import logging
from pathlib import Path
from typing import Any

from shl.config.config import get_config_value
from shl.config.config_check import check_project_settings, similar_name

logger = logging.getLogger(__name__)

PROJECT_FILE = "config.conf"
PROJECT_SECTION = "SETTINGS"
USER_SECTION = "general"

# The problems that were logged the last time. The file is read many times,
# and the same problems are logged only once.
_reported: list[str] = []


def _report(problems: list[str]) -> None:
    """Log the problems in the file of the project if they are new."""
    global _reported

    if problems != _reported:
        for problem in problems:
            logger.warning("%s: %s", Path(PROJECT_FILE).absolute(), problem)

    _reported = problems


def _read_project_settings() -> dict[str, Any]:
    """Read the settings of the project. A broken file is ignored."""
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )

    try:
        text = Path(PROJECT_FILE).read_text(encoding="utf-8-sig")
        parser.read_string(text, source=PROJECT_FILE)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, configparser.Error) as error:
        logger.warning("Settings in %s ignored: %s", PROJECT_FILE, error)
        return {}

    if not parser.has_section(PROJECT_SECTION):
        section = similar_name(PROJECT_SECTION, parser.sections())
        _report(
            [f"Unknown section [{section}]. Did you mean [{PROJECT_SECTION}]?"]
            if section
            else []
        )
        return {}

    settings, problems = check_project_settings(
        dict(parser.items(PROJECT_SECTION)), USER_SECTION
    )
    _report(problems)

    return settings


def _read_user_settings() -> dict[str, Any]:
    """Read the settings of the user."""
    # The language may also be outside the section, as in older files.
    settings = {"language": get_config_value("language")}
    section = get_config_value(USER_SECTION)

    if isinstance(section, dict):
        settings.update(section)

    return settings


def load_settings() -> dict[str, Any]:
    """Return the saved settings. Those of the project come first."""
    settings: dict[str, Any] = {}

    for source in (_read_user_settings(), _read_project_settings()):
        for key, value in source.items():
            if isinstance(value, str):
                value = value.strip()

            # An empty value means that the setting is not given.
            if value is not None and value != "":
                settings[key] = value

    return settings


def get_project_base_lang() -> str | None:
    """Return base_lang in config.conf of the project, if any.

    The setting of the user does not tell the language of one program, because
    it is the same for all of them.
    """
    language = _read_project_settings().get("base_lang")

    return language.strip() or None if isinstance(language, str) else None


def get_saved_language() -> str | None:
    """Return the saved language of the user interface, if any."""
    language = load_settings().get("language")

    return language if isinstance(language, str) else None


def to_bool(name: str, value: Any, default: bool) -> bool:
    """Return the value of an on/off setting, such as true, yes or 1."""
    if isinstance(value, bool):
        return value

    states = configparser.ConfigParser.BOOLEAN_STATES
    state = states.get(str(value).lower())

    if state is None:
        logger.warning(
            "Setting %s must be true or false, not '%s'", name, value
        )
        return default

    return state
