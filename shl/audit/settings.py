"""
File: settings.py — The "audit" section of shl-policy-config.json.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from shl.engine.translation.language_models.settings import (
    ModelSettings,
    ModelSettingsError,
    make_key_message,
    make_model_message,
    read_model_name,
    read_number,
    read_required_keys,
)
from shl.utils.env_loader import get_env_value

DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "data" / "default_audit.json"


@dataclass(frozen=True, kw_only=True)
class AuditSettings(ModelSettings):
    """The settings of the service that is used.

    Attributes:
        min_score: A translation with a lower score is flagged. From 0 to 100.
        group_size: How many texts the model gets at once.
        sample_rate: Share of the texts to audit, from 0 to 1.
        suggest: Is a correction asked for the flagged translations.
        retry: How many times to try again when the service does not answer.
        retry_delay: Seconds between the tries.
    """

    min_score: float
    group_size: int
    sample_rate: float
    suggest: bool
    retry: int
    retry_delay: float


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
        raise ModelSettingsError("audit must be a section with settings in braces")

    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    enabled = []
    without_key = []

    if service is not None:
        names = {name.lower(): name for name in known}

        if service.lower() not in names:
            raise ModelSettingsError(_not_known(service, known))

        service = names[service.lower()]

        if not needs_model:
            section = {service: {**section.get(service, {}), "enabled": True}}

    for name, given in section.items():
        if not isinstance(given, dict):
            raise ModelSettingsError(
                f"audit.{name} must be a section with settings in braces"
            )

        if given.get("enabled") is not True:
            continue

        if name not in known:
            raise ModelSettingsError(_not_known(name, known))

        if service in (None, name):
            values = {**defaults[name], **given}
            priority = read_number(f"audit.{name}", values, "priority")
            missing = [
                key for key in read_required_keys(f"audit.{name}", values) if not get_env_value(key)
            ]

            if missing:
                without_key.append(make_key_message(name, missing))
            else:
                enabled.append((priority, name, values))

    if not enabled and without_key:
        raise ModelSettingsError(". ".join(without_key))

    if not enabled and service is not None:
        raise ModelSettingsError(
            f"{service} is off. Set audit.{service}.enabled to true to use it"
        )

    if not enabled:
        raise ModelSettingsError(
            "No audit service is on. Turn one on in the audit section of the file"
        )

    _, chosen, values = min(enabled, key=lambda row: row[:2])
    place = f"audit.{chosen}"
    model = read_model_name(place, chosen, values)

    if needs_model and not model:
        raise ModelSettingsError(make_model_message(place, chosen))

    if not isinstance(values["suggest"], bool):
        raise ModelSettingsError(f"{place}.suggest must be true or false")

    return AuditSettings(
        service=chosen,
        model=model,
        section="audit",
        min_score=read_number(place, values, "min_score", 100),
        group_size=max(1, int(read_number(place, values, "group_size"))),
        sample_rate=read_number(place, values, "sample_rate", 1),
        suggest=values["suggest"],
        timeout=read_number(place, values, "timeout"),
        retry=int(read_number(place, values, "retry")),
        retry_delay=read_number(place, values, "retry_delay"),
        requires_env=read_required_keys(place, values),
    )
