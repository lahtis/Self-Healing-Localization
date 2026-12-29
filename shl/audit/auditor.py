"""
File: auditor.py — Audits translations a group at a time.
Author: Tuomas Lähteenmäki
License: MIT
"""

import logging
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol

from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator

from .ollama import OllamaAuditor
from .origins import get_translation_service
from .results import AuditResults
from .scoring import AuditError, AuditRequest, AuditScore, AuditServiceError
from .settings import AuditSettings
from .texts import AuditText

logger = logging.getLogger(__name__)

# A question with more is divided. One text may still be longer.
MAX_GROUP_CHARACTERS = 8000


class AuditService(Protocol):
    """What every audit service has."""

    def score(self, requests: Sequence[AuditRequest]) -> list[AuditScore | AuditError]:
        """Return the scores of translations of the same language.

        An error in the list is the problem of one text. AuditError is raised
        if the whole answer is wrong, and AuditServiceError if there is none.
        """


# The names are the ones in the "audit" section of shl-policy-config.json.
SERVICES: dict[str, type[OllamaAuditor]] = {"Ollama": OllamaAuditor}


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


def get_language_name(language: str) -> str:
    """Return the name of a language in GLFM, with the script if it is not the usual."""
    name = LanguageValidator().get_name(language) or language
    parser = LanguageParser()

    if parser.has_other_script(language):
        return f"{name} ({parser.get_script(language)})"

    return name


def _ask(
    service: AuditService,
    requests: Sequence[AuditRequest],
    settings: AuditSettings,
) -> list[AuditScore | AuditError]:
    for tries_left in range(settings.retry, -1, -1):
        try:
            return service.score(requests)
        except AuditServiceError as error:
            if not error.temporary or not tries_left:
                raise

            logger.info("Trying again: %s", error)
            time.sleep(settings.retry_delay)
        except AuditError as error:
            if len(requests) == 1:
                return [error]

            # The answer may have been too long, or one text confused the model.
            logger.info("Trying in smaller groups: %s", error)
            half = len(requests) // 2
            return [
                *_ask(service, requests[:half], settings),
                *_ask(service, requests[half:], settings),
            ]

    raise AssertionError("not reached")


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
    A failed audit is not saved. The earlier scores come first.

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

    for group in _make_groups(waiting, settings.group_size):
        source = get_language_name(group[0].source_lang)
        target = get_language_name(group[0].target_lang)
        requests = [
            AuditRequest(
                text=text.text,
                translation=text.translation,
                source_language=source,
                target_language=target,
                context=text.context,
                keep=text.keep,
            )
            for text in group
        ]

        answers = _ask(service, requests, settings)

        for text, answer in zip(group, answers, strict=True):
            maker = _find_service(text)

            if isinstance(answer, AuditError):
                yield AuditResult(text, None, maker, problem=str(answer))
            else:
                results.save(text, settings, answer, maker)
                yield AuditResult(text, answer, maker)


def _find_service(text: AuditText) -> str | None:
    return get_translation_service(
        text.text, text.translation, text.target_lang, text.source_lang
    )
