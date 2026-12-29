"""
File: settings.py — The "audit" section of shl-policy-config.json.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "data" / "default_audit.json"


class AuditSettingsError(ValueError):
    """The audit is not on, or a setting is wrong."""


@dataclass(frozen=True)
class AuditSettings:
    """The settings of the service that is used.

    Attributes:
        service: Name of the service, such as "Ollama".
        model: Name of the language model.
        min_score: A translation with a lower score is flagged. From 0 to 100.
        group_size: How many texts the model gets at once.
        sample_rate: Share of the texts to audit, from 0 to 1.
        suggest: Is a correction asked for the flagged translations.
        timeout: How many seconds to wait for one answer.
        retry: How many times to try again when the service does not answer.
        retry_delay: Seconds between the tries.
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


def read_settings(section: object, known: Collection[str]) -> AuditSettings:
    """Return the settings of the enabled service that has the first priority.

    A setting that is not given has the value in shl/data/default_audit.json.

    Args:
        section: The "audit" section of the file, or None.
        known: Names of the services that SHL has.
    """
    if section is None:
        section = {}

    if not isinstance(section, dict):
        raise AuditSettingsError("audit must be a section with settings in braces")

    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    enabled = []

    for service, given in section.items():
        if not isinstance(given, dict):
            raise AuditSettingsError(
                f"audit.{service} must be a section with settings in braces"
            )

        if given.get("enabled") is not True:
            continue

        if service not in known:
            raise AuditSettingsError(
                f"SHL has no audit service '{service}'. It has: "
                f"{', '.join(sorted(known))}"
            )

        values = {**defaults[service], **given}
        enabled.append((_number(service, values, "priority"), service, values))

    if not enabled:
        raise AuditSettingsError(
            "No audit service is on. Turn one on in the audit section of the file"
        )

    _, service, values = min(enabled, key=lambda row: row[:2])
    model = values["model"]

    if not isinstance(model, str) or not model.strip():
        raise AuditSettingsError(f"audit.{service}.model must be the name of a model")

    if not isinstance(values["suggest"], bool):
        raise AuditSettingsError(f"audit.{service}.suggest must be true or false")

    return AuditSettings(
        service=service,
        model=model.strip(),
        min_score=_number(service, values, "min_score", 100),
        group_size=max(1, int(_number(service, values, "group_size"))),
        sample_rate=_number(service, values, "sample_rate", 1),
        suggest=values["suggest"],
        timeout=_number(service, values, "timeout"),
        retry=int(_number(service, values, "retry")),
        retry_delay=_number(service, values, "retry_delay"),
    )
