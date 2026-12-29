"""
File: auditor.py — Audits translations a group at a time.
Author: Tuomas Lähteenmäki
License: MIT
"""

import logging
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol, TypeVar

from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator

from .cloud import ChatGPTAuditor, ClaudeAuditor, GeminiAuditor
from .models import AuditModel, find_newest, is_pattern
from .ollama import OllamaAuditor
from .origins import get_translation_service
from .results import AuditResults
from .scoring import (
    INSTRUCTIONS,
    AuditError,
    AuditRequest,
    AuditScore,
    AuditServiceError,
    make_question,
    make_schema,
    read_answer,
)
from .settings import AuditSettings
from .suggestions import (
    SUGGESTION_FIELDS,
    SUGGESTION_INSTRUCTIONS,
    find_problem,
    make_suggestion_question,
    read_suggestions,
)
from .texts import AuditText

logger = logging.getLogger(__name__)

# A question with more is divided. One text may still be longer.
MAX_GROUP_CHARACTERS = 8000


class AuditService(Protocol):
    """What every audit service has."""

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        count: int,
    ) -> object:
        """Return the answer of the model to a question about count texts.

        AuditError is raised if the answer is wrong, and AuditServiceError if
        the service cannot be used.
        """

    def list_models(self) -> list[AuditModel]:
        """Return the models that can be used."""


# The names are the ones in the "audit" section of shl-policy-config.json.
SERVICES: dict[str, Callable[[AuditSettings], AuditService]] = {
    "Ollama": OllamaAuditor,
    "ChatGPT": ChatGPTAuditor,
    "Gemini": GeminiAuditor,
    "Claude": ClaudeAuditor,
}


@dataclass(frozen=True)
class AuditResult:
    """The result of one translation.

    Attributes:
        text: The translation.
        score: The scores, or None if the audit failed.
        service: The service that made the translation, or None if it is not
            known.
        is_new: False when the scores are from an earlier audit.
        problem: Why the audit failed.
    """

    text: AuditText
    score: AuditScore | None
    service: str | None = None
    is_new: bool = True
    problem: str = ""


def list_models(settings: AuditSettings) -> list[AuditModel]:
    """Ask the service which models it has, the newest first if it tells that."""
    models = sorted(SERVICES[settings.service](settings).list_models(), key=_get_name)
    return sorted(models, key=lambda model: model.created, reverse=True)


def _get_name(model: AuditModel) -> str:
    return model.name


def choose_model(settings: AuditSettings) -> AuditSettings:
    """Return the settings with the exact name of the model.

    If the model is a pattern, such as "name-*", the service is asked for its
    models, and the newest one that matches is used.
    """
    if not is_pattern(settings.model):
        return settings

    newest = find_newest(settings.model, list_models(settings), settings.service)
    return replace(settings, model=newest)


def get_language_name(language: str) -> str:
    """Return the name of a language in GLFM, with the script if it is not the usual."""
    name = LanguageValidator().get_name(language) or language
    parser = LanguageParser()

    if parser.has_other_script(language):
        return f"{name} ({parser.get_script(language)})"

    return name


Answer = TypeVar("Answer")
Item = TypeVar("Item")


def _ask(
    items: Sequence[Item],
    ask: Callable[[Sequence[Item]], Sequence[Answer | AuditError]],
    settings: AuditSettings,
) -> list[Answer | AuditError]:
    """Ask about a group. If the answer is wrong, ask in smaller groups."""
    for tries_left in range(settings.retry, -1, -1):
        try:
            return [*ask(items)]
        except AuditServiceError as error:
            if not error.temporary or not tries_left:
                raise

            # The user may have waited for minutes, so the reason is shown.
            logger.warning("Trying again: %s", error)
            time.sleep(settings.retry_delay)
        except AuditError as error:
            if len(items) == 1:
                return [error]

            # The answer may have been too long, or one text confused the model.
            logger.info("Trying in smaller groups: %s", error)
            half = len(items) // 2
            return [
                *_ask(items[:half], ask, settings),
                *_ask(items[half:], ask, settings),
            ]

    raise AssertionError("not reached")


def _make_request(text: AuditText) -> AuditRequest:
    return AuditRequest(
        text=text.text,
        translation=text.translation,
        source_language=get_language_name(text.source_lang),
        target_language=get_language_name(text.target_lang),
        context=text.context,
        keep=text.keep,
    )


def _make_groups(texts: Iterable[AuditText], size: int) -> Iterator[list[AuditText]]:
    """Divide the texts into groups that have one language and are not too long."""
    group: list[AuditText] = []
    length = 0

    for text in texts:
        added = len(text.text) + len(text.translation) + len(text.context)

        if group and (
            len(group) >= size
            or length + added > MAX_GROUP_CHARACTERS
            or text.target_lang != group[0].target_lang
            or text.source_lang != group[0].source_lang
        ):
            yield group
            group, length = [], 0

        group.append(text)
        length += added

    if group:
        yield group


def audit(
    texts: Iterable[AuditText],
    settings: AuditSettings,
    service: AuditService | None = None,
    results: AuditResults | None = None,
) -> Iterator[AuditResult]:
    """Audit translations and save the scores. The translations do not change.

    A translation that has been audited with the same model is not sent again.
    A failed audit is not saved. The earlier scores come first. The settings
    must have the exact name of the model. See choose_model().

    Raises:
        AuditServiceError: The service cannot be used. The scores that were
            given before that are saved.
    """
    service = service or SERVICES[settings.service](settings)
    results = results or AuditResults()
    waiting = []

    for text in texts:
        score = results.get(text, settings)

        if score is None:
            waiting.append(text)
        else:
            yield AuditResult(text, score, _find_service(text), is_new=False)

    def ask(requests: Sequence[AuditRequest]) -> list[AuditScore | AuditError]:
        count = len(requests)
        answer = service.ask(
            INSTRUCTIONS, make_question(requests), make_schema(count), count
        )
        return read_answer(answer, count)

    for group in _make_groups(waiting, settings.group_size):
        answers = _ask([_make_request(text) for text in group], ask, settings)

        for text, answer in zip(group, answers, strict=True):
            maker = _find_service(text)

            if isinstance(answer, AuditError):
                yield AuditResult(text, None, maker, problem=str(answer))
            else:
                results.save(text, settings, answer, maker)
                yield AuditResult(text, answer, maker)


def suggest(
    audited: Iterable[tuple[AuditText, AuditScore]],
    settings: AuditSettings,
    service: AuditService | None = None,
    results: AuditResults | None = None,
) -> Iterator[tuple[AuditText, str]]:
    """Ask for corrections of flagged translations. Nothing is changed.

    A suggestion that cannot be used, for example because a placeholder is
    lost, is given as "".

    Raises:
        AuditServiceError: The service cannot be used. The earlier suggestions
            are saved.
    """
    service = service or SERVICES[settings.service](settings)
    results = results or AuditResults()
    scores: dict[AuditText, AuditScore] = {}

    for text, score in audited:
        earlier = results.get_suggestion(text, settings)

        if earlier is None:
            scores[text] = score
        else:
            yield text, earlier

    def ask(group: Sequence[AuditText]) -> list[str]:
        question = make_suggestion_question(
            [_make_request(text) for text in group],
            [scores[text] for text in group],
        )
        answer = service.ask(
            SUGGESTION_INSTRUCTIONS,
            question,
            make_schema(len(group), SUGGESTION_FIELDS),
            len(group),
        )
        return read_suggestions(answer, len(group))

    for group in _make_groups(scores, settings.group_size):
        for text, answer in zip(group, _ask(group, ask, settings), strict=True):
            if isinstance(answer, AuditError):
                # It is asked again next time.
                yield text, ""
                continue

            suggestion = "" if find_problem(text, answer) else answer
            results.save_suggestion(text, settings, suggestion)
            yield text, suggestion


def _find_service(text: AuditText) -> str | None:
    return get_translation_service(
        text.text, text.translation, text.target_lang, text.source_lang
    )
