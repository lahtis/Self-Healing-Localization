"""
File: shl/config/config_check.py
License: MIT
Description:
    Checks the names and values in shl-config.json and config.conf.

    The settings and their types are in shl/data/config_schema.json. A
    wrong value is left out, so that SHL works as if it was not given. The
    file of the user is never changed.
"""

import configparser
import difflib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "data" / "config_schema.json"

_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

# Names of the datasets of GLFM
DATASETS: dict[str, str] = json.loads(
    SCHEMA_PATH.with_name("glfm_datasets.json").read_text(encoding="utf-8")
)

SETTINGS: dict[str, str] = _schema["settings"]

# SHL cannot work without these. If one is missing, the default is used.
REQUIRED: list[str] = _schema["required"]


def _is_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value >= 0
    )


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_switch(value: object) -> bool:
    """These settings may also be text, as in config.conf."""
    return isinstance(value, bool) or (
        isinstance(value, str)
        and value.strip().lower() in configparser.ConfigParser.BOOLEAN_STATES
    )


def _is_address(value: object) -> bool:
    if not isinstance(value, str):
        return False

    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


# How much a name in config.conf must resemble a setting of SHL, from 0 to 1.
# The application may have settings of its own in the same section.
PROJECT_SIMILARITY = 0.75

# Type in the schema: (test, description for the user)
_TYPES = {
    "text": (lambda value: isinstance(value, str), "text"),
    "boolean": (lambda value: isinstance(value, bool), "true or false"),
    "switch": (_is_switch, "true or false"),
    "number": (_is_number, "a number that is 0 or greater"),
    "count": (_is_count, "a whole number that is 1 or greater"),
    "dataset": (
        lambda value: isinstance(value, str) and value in DATASETS,
        " or ".join(DATASETS),
    ),
    "address": (_is_address, "an address that starts with http:// or https://"),
}


def _suggestion(path: str, names: set[str]) -> str:
    """Return the known name that the user probably meant, as a question."""
    parent, _, name = path.rpartition(".")
    prefix = f"{parent}." if parent else ""

    close = difflib.get_close_matches(name.lower(), sorted(names), n=1)

    if close:
        return f" Did you mean {prefix}{close[0]}?"

    # The right name in the wrong section
    for known in SETTINGS:
        if known.rpartition(".")[2] == name.lower():
            return f" Did you mean {known}?"

    return ""


def _check_section(
    section: dict[str, Any],
    prefix: str,
    problems: list[str],
) -> None:
    """Check one section and remove the wrong values from it."""
    names = {
        known[len(prefix) :].partition(".")[0]
        for known in SETTINGS
        if known.startswith(prefix)
    }

    for name, value in list(section.items()):
        path = prefix + name

        if name not in names:
            problems.append(f"Unknown setting {path}.{_suggestion(path, names)}")
        elif value is None:
            # The setting is not given.
            continue
        elif path in SETTINGS:
            is_valid, description = _TYPES[SETTINGS[path]]

            if not is_valid(value):
                del section[name]
                used = "The default is used." if path in REQUIRED else "It is ignored."
                problems.append(f"{path} must be {description}. {used}")
        elif isinstance(value, dict):
            _check_section(value, f"{path}.", problems)
        else:
            del section[name]
            problems.append(
                f"{path} must be a section with settings in braces. It is ignored."
            )


def check_config(
    config: dict[str, Any],
    defaults: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Return the settings without wrong values, and the problems found.

    The problems name the settings but never show the values, because a
    value can be secret.
    """
    checked = deepcopy(config)
    problems: list[str] = []

    _check_section(checked, "", problems)

    for path in REQUIRED:
        *sections, name = path.split(".")
        target, default = checked, defaults

        for section in sections:
            if target.get(section) is None:
                target[section] = {}

            target, default = target[section], default[section]

        if target.get(name) is None:
            target[name] = default[name]

    return checked, problems


def check_project_settings(
    settings: dict[str, str],
    section: str,
) -> tuple[dict[str, str], list[str]]:
    """Return the settings of a project without wrong values, and the problems.

    The settings are the same as in "general" of shl-config.json. The names
    of the application's own settings are not reported.
    """
    prefix = f"{section}."
    known = {name[len(prefix) :]: name for name in SETTINGS if name.startswith(prefix)}
    checked = dict(settings)
    problems: list[str] = []

    for name, value in settings.items():
        if name in known:
            is_valid, description = _TYPES[SETTINGS[known[name]]]

            # An empty value means that the setting is not given.
            if value.strip() and not is_valid(value):
                del checked[name]
                problems.append(f"{name} must be {description}. It is ignored.")

            continue

        close = difflib.get_close_matches(
            name, sorted(set(known) - set(settings)), n=1, cutoff=PROJECT_SIMILARITY
        )

        if close:
            problems.append(f"Unknown setting {name}. Did you mean {close[0]}?")

    return checked, problems


def similar_name(name: str, names: list[str]) -> str | None:
    """Return the name that was probably meant, whatever the letter case."""
    lowered = {other.lower(): other for other in names}
    close = difflib.get_close_matches(
        name.lower(), list(lowered), n=1, cutoff=PROJECT_SIMILARITY
    )
    return lowered[close[0]] if close else None
