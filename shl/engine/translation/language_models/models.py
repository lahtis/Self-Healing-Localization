"""
File: models.py — Which language models a service has, and which is used.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    SHL has no names of models. The services tell what they have. The user
    gives either the exact name of a model or a pattern, such as "name-*".
    A pattern means the newest model that matches it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatchcase

from .settings import ModelSettings, ModelSettingsError


@dataclass(frozen=True)
class LanguageModel:
    """A model of a service.

    Attributes:
        name: The name that is given in the settings.
        created: When it was published, as an ISO 8601 time in UTC, or "" if
            the service does not tell it.
    """

    name: str
    created: str = ""


def make_time(seconds: object) -> str:
    """Return a Unix time as an ISO 8601 time, or "" if it is not one."""
    if not isinstance(seconds, (int, float)):
        return ""

    try:
        return datetime.fromtimestamp(seconds, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (ValueError, OverflowError, OSError):
        return ""


def is_pattern(name: str) -> bool:
    """Return True if the name means the newest of several models."""
    return "*" in name


def find_newest(
    settings: ModelSettings,
    models: Iterable[LanguageModel],
) -> str:
    """Return the name of the newest model that matches the pattern in settings.model.

    Raises:
        ModelSettingsError: No model matches, or the service does not tell
            how old its models are.
    """
    pattern, service = settings.model, settings.service
    found = [model for model in models if fnmatchcase(model.name, pattern)]

    if not found:
        raise ModelSettingsError(
            f"{service} has no model that matches '{pattern}'. "
            f"See the models with: shl audit --models {service}"
        )

    if not all(model.created for model in found):
        raise ModelSettingsError(
            f"{service} does not tell how old its models are, so "
            f"{settings.section}.{service}.model must be the exact name of a model. "
            f"See the models with: shl audit --models {service}"
        )

    # Of the names of the same model, the one without a date is the shortest.
    newest = max(model.created for model in found)
    return min(
        (model.name for model in found if model.created == newest),
        key=lambda name: (len(name), name),
    )
