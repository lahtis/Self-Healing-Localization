"""
File: settings.py — The "audit" section of shl-policy-config.json.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shl.utils.env_loader import get_env_value

DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "data" / "default_audit.json"


class AuditSettingsError(ValueError):
    """The audit is not on, or a setting is wrong."""


@dataclass(frozen=True)
class AuditSettings:
    """The settings of the service that is used.

    Attributes:
        service: Name of the service, such as "Ollama".
        model: Name of the language model, or a pattern such as "name-*".
        min_score: A translation with a lower score is flagged. From 0 to 100.
        group_size: How many texts the model gets at once.
        sample_rate: Share of the texts to audit, from 0 to 1.
        suggest: Is a correction asked for the flagged translations.
        timeout: How many seconds to wait for one answer.
        retry: How many times to try again when the service does not answer.
        retry_delay: Seconds between the tries.
        requires_env: Names of the API keys in .env, as in the providers section.
    """

    service: str
    model: str
    min_score: float
    group_size: int
    sample_rate: float
    suggest: bool
    timeout: float
    retry: int
    retry_delay: float
    requires_env: tuple[str, ...] = ()


def _number(
    service: str,
    values: dict[str, Any],
    name: str,
    maximum: float | None = None,
) -> float:
    value = values[name]

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= (float("inf") if maximum is None else maximum)
    ):
        limits = "0 or greater" if maximum is None else f"from 0 to {maximum:g}"
        raise AuditSettingsError(f"audit.{service}.{name} must be a number, {limits}")

    return float(value)


def make_key_message(service: str, keys: Sequence[str]) -> str:
    """Return what to tell when an API key is missing."""
    return f"{service} needs {', '.join(keys)} in ~/.config/shl/.env"


def _read_required_keys(service: str, values: dict[str, Any]) -> tuple[str, ...]:
    keys = values["requires_env"]

    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise AuditSettingsError(
            f"audit.{service}.requires_env must be a list of names"
        )

    return tuple(keys)


def _not_known(service: str, known: Collection[str]) -> str:
    return f"SHL has no audit service '{service}'. It has: {', '.join(sorted(known))}"


def read_settings(
    section: object,
    known: Collection[str],
    service: str | None = None,
    needs_model: bool = True,
) -> AuditSettings:
    """Return the settings of the service that is used.

    The section has the same structure as the providers in the file. The
    enabled service that has the first priority is used, and one without its
    API key is passed over. A setting that is not
    given has the value in shl/data/default_audit.json.

    Args:
        section: The "audit" section of the file, or None.
        known: Names of the services that SHL has.
        service: Name of the service to use. It must be enabled too.
        needs_model: False if only the models of the service are asked. The
            service need not be enabled then, if its name is given.
    """
    if section is None:
        section = {}

    if not isinstance(section, dict):
        raise AuditSettingsError("audit must be a section with settings in braces")

    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    enabled = []
    without_key = []

    if service is not None:
        names = {name.lower(): name for name in known}

        if service.lower() not in names:
            raise AuditSettingsError(_not_known(service, known))

        service = names[service.lower()]

        if not needs_model:
            section = {service: {**section.get(service, {}), "enabled": True}}

    for name, given in section.items():
        if not isinstance(given, dict):
            raise AuditSettingsError(
                f"audit.{name} must be a section with settings in braces"
            )

        if given.get("enabled") is not True:
            continue

        if name not in known:
            raise AuditSettingsError(_not_known(name, known))

        if service in (None, name):
            values = {**defaults[name], **given}
            priority = _number(name, values, "priority")
            missing = [
                key for key in _read_required_keys(name, values) if not get_env_value(key)
            ]

            if missing:
                without_key.append(make_key_message(name, missing))
            else:
                enabled.append((priority, name, values))

    if not enabled and without_key:
        raise AuditSettingsError(". ".join(without_key))

    if not enabled and service is not None:
        raise AuditSettingsError(
            f"{service} is off. Set audit.{service}.enabled to true to use it"
        )

    if not enabled:
        raise AuditSettingsError(
            "No audit service is on. Turn one on in the audit section of the file"
        )

    _, chosen, values = min(enabled, key=lambda row: row[:2])
    model = values["model"]

    if not isinstance(model, str) or (needs_model and not model.strip()):
        raise AuditSettingsError(
            f"audit.{chosen}.model must be the name of a model. "
            f"See the models with: shl audit --models {chosen}"
        )

    if not isinstance(values["suggest"], bool):
        raise AuditSettingsError(f"audit.{chosen}.suggest must be true or false")

    return AuditSettings(
        service=chosen,
        model=model.strip(),
        min_score=_number(chosen, values, "min_score", 100),
        group_size=max(1, int(_number(chosen, values, "group_size"))),
        sample_rate=_number(chosen, values, "sample_rate", 1),
        suggest=values["suggest"],
        timeout=_number(chosen, values, "timeout"),
        retry=int(_number(chosen, values, "retry")),
        retry_delay=_number(chosen, values, "retry_delay"),
        requires_env=_read_required_keys(chosen, values),
    )
