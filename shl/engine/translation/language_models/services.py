"""
File: services.py — Asks a language model, whatever the service is.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    A question has a numbered list of texts, and the answer has one item for
    each of them. Only an answer of the right form is accepted, so that a text
    cannot give instructions to the model.
"""

import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol, TypeVar

from shl.config.policy_manager import read_model_defaults

from .cloud import ChatGPTService, ClaudeService, GeminiService
from .local_engine import LocalEngineService
from .models import LanguageModel, find_newest, is_pattern
from .ollama import OllamaService
from .settings import ModelError, ModelServiceError, ModelSettings

logger = logging.getLogger(__name__)

# A question with more is divided. One text may still be longer.
MAX_GROUP_CHARACTERS = 8000

# Some models write the mark that ends their answer as text.
_END_MARK = re.compile(r"(\s*<\|\w+\|>)+\s*$")


class LanguageModelService(Protocol):
    """What every service has."""

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        max_tokens: int,
    ) -> object:
        """Return the answer of the model, which has at most max_tokens.

        ModelError is raised if the answer is wrong, and ModelServiceError if
        the service cannot be used.
        """

    def list_models(self) -> list[LanguageModel]:
        """Return the models that can be used."""


# The names are the ones in shl-policy-config.json. A service in the default
# settings that has no class of its own is a local engine.
SERVICES: dict[str, Callable[[ModelSettings], LanguageModelService]] = {
    **dict.fromkeys(read_model_defaults(), LocalEngineService),
    "Ollama": OllamaService,
    "ChatGPT": ChatGPTService,
    "Gemini": GeminiService,
    "Claude": ClaudeService,
}


def _get_name(model: LanguageModel) -> str:
    return model.name


def list_models(settings: ModelSettings) -> list[LanguageModel]:
    """Ask the service which models it has, the newest first if it tells that."""
    models = sorted(SERVICES[settings.service](settings).list_models(), key=_get_name)
    return sorted(models, key=lambda model: model.created, reverse=True)


def find_model(settings: ModelSettings) -> str:
    """Return the exact name of the model.

    If the model is a pattern, such as "name-*", the service is asked for its
    models, and the newest one that matches is used.
    """
    if not is_pattern(settings.model):
        return settings.model

    return find_newest(settings, list_models(settings))


Answer = TypeVar("Answer")
Item = TypeVar("Item")


def ask_in_groups(
    items: Sequence[Item],
    ask: Callable[[Sequence[Item]], Sequence[Answer | ModelError]],
    retry: int,
    retry_delay: float,
) -> list[Answer | ModelError]:
    """Ask about a group. If the answer is wrong, ask in smaller groups.

    Args:
        items: The texts of the group.
        ask: Asks about the given texts, and returns an answer for each.
        retry: How many times to try again if the service does not answer.
        retry_delay: Seconds between the tries.
    """
    for tries_left in range(retry, -1, -1):
        try:
            return [*ask(items)]
        except ModelServiceError as error:
            if not error.temporary or not tries_left:
                raise

            # The user may have waited for minutes, so the reason is shown.
            logger.warning("Trying again: %s", error)
            time.sleep(retry_delay)
        except ModelError as error:
            if len(items) == 1:
                return [error]

            # The answer may have been too long, or one text confused the model.
            logger.info("Trying in smaller groups: %s", error)
            half = len(items) // 2
            return [
                *ask_in_groups(items[:half], ask, retry, retry_delay),
                *ask_in_groups(items[half:], ask, retry, retry_delay),
            ]

    raise AssertionError("not reached")


def make_list_schema(count: int, fields: dict[str, Any]) -> dict[str, Any]:
    """Return the JSON schema of the answer for a number of texts."""
    item = {"type": "object", "properties": fields, "required": list(fields)}
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "minItems": count,
                "maxItems": count,
                "items": item,
            }
        },
        "required": ["results"],
    }


def read_items(answer: object) -> dict[int, dict[str, Any] | None]:
    """Return the items in the answer of a model by the number of the text.

    None means that the text has two answers, so neither can be trusted.

    Raises:
        ModelError: The whole answer has a wrong form.
    """
    if not isinstance(answer, str):
        raise ModelError("the model gave no answer")

    try:
        data = json.loads(_END_MARK.sub("", answer))
    except ValueError as error:
        raise ModelError("the answer of the model is not JSON") from error

    results = data.get("results") if isinstance(data, dict) else None

    if not isinstance(results, list):
        raise ModelError("the answer of the model has no results")

    items: dict[int, dict[str, Any] | None] = {}

    for item in results:
        if isinstance(item, dict) and isinstance(item.get("number"), int):
            number = item["number"]
            items[number] = None if number in items else item

    return items
