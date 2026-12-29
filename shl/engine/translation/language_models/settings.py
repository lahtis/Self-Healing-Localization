"""
File: settings.py — What a language model needs to know, and its errors.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Common to the two sections of shl-policy-config.json that use language
    models: "language_models" for translating, and "audit".
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


class ModelSettingsError(ValueError):
    """No language model is on, or a setting is wrong."""


class ModelError(Exception):
    """The answer of the model to one question cannot be used."""


class ModelServiceError(ModelError):
    """The service cannot be used, so other questions would fail too.

    A temporary one can be tried again.
    """

    def __init__(self, message: str, temporary: bool = False) -> None:
        super().__init__(message)
        self.temporary = temporary


class ModelLimitError(ModelServiceError):
    """The limit that the user has set for the service is full."""


@dataclass(frozen=True, kw_only=True)
class ModelSettings:
    """The settings that every service needs.

    Attributes:
        service: Name of the service, such as "Ollama".
        model: Name of the language model, or a pattern such as "name-*".
        section: The section of the file that has these settings.
        timeout: How many seconds to wait for one answer.
        requires_env: Names of the API keys in .env, as in the providers section.
    """

    service: str
    model: str
    section: str
    timeout: float
    requires_env: tuple[str, ...] = ()


def read_number(
    place: str,
    values: dict[str, Any],
    name: str,
    maximum: float | None = None,
) -> float:
    """Return a setting that must be a number. place is such as "audit.Ollama"."""
    value = values[name]

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= (float("inf") if maximum is None else maximum)
    ):
        limits = "0 or greater" if maximum is None else f"from 0 to {maximum:g}"
        raise ModelSettingsError(f"{place}.{name} must be a number, {limits}")

    return float(value)


def read_model_name(place: str, service: str, values: dict[str, Any]) -> str:
    """Return the name of the model, or "" if it is not given."""
    model = values["model"]

    if not isinstance(model, str):
        raise ModelSettingsError(make_model_message(place, service))

    return model.strip()


def make_model_message(place: str, service: str) -> str:
    """Return what to tell when the name of the model is missing."""
    return (
        f"{place}.model must be the name of a model. "
        f"See the models with: shl audit --models {service}"
    )


def make_key_message(service: str, keys: Sequence[str]) -> str:
    """Return what to tell when an API key is missing."""
    return f"{service} needs {', '.join(keys)} in ~/.config/shl/.env"


def read_required_keys(place: str, values: dict[str, Any]) -> tuple[str, ...]:
    """Return the names of the API keys."""
    keys = values["requires_env"]

    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise ModelSettingsError(f"{place}.requires_env must be a list of names")

    return tuple(keys)
