"""
File: auditor.py — Audits translations one by one.
Author: Tuomas Lähteenmäki
License: MIT
"""

import logging
import time
from collections.abc import Iterable, Iterator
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


class AuditService(Protocol):
    """What every audit service has."""

    def score(self, request: AuditRequest) -> AuditScore:
        """Return the scores of a translation, or raise AuditError."""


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
    request: AuditRequest,
    settings: AuditSettings,
) -> AuditScore:
    for tries_left in range(settings.retry, -1, -1):
        try:
            return service.score(request)
        except AuditServiceError as error:
            if not error.temporary or not tries_left:
                raise

            logger.info("Trying again: %s", error)
            time.sleep(settings.retry_delay)

    raise AssertionError("not reached")


def audit(
    texts: Iterable[AuditText],
    settings: AuditSettings,
    service: AuditService | None = None,
    results: AuditResults | None = None,
) -> Iterator[AuditResult]:
    """Audit translations and save the scores. The translations do not change.

    A translation that has been audited with the same model is not sent again.
    A failed audit is not saved.

    Raises:
        AuditServiceError: The service cannot be used. The scores that were
            given before that are saved.
    """
    service = service or SERVICES[settings.service](settings)
    results = results or AuditResults()
    names: dict[str, str] = {}

    for text in texts:
        for language in (text.source_lang, text.target_lang):
            if language not in names:
                names[language] = get_language_name(language)

        maker = get_translation_service(
            text.text, text.translation, text.target_lang, text.source_lang
        )
        score = results.get(text, settings)

        if score is not None:
            yield AuditResult(text, score, maker, is_new=False)
            continue

        request = AuditRequest(
            text=text.text,
            translation=text.translation,
            source_language=names[text.source_lang],
            target_language=names[text.target_lang],
            context=text.context,
            keep=text.keep,
        )

        try:
            score = _ask(service, request, settings)
        except AuditServiceError:
            raise
        except AuditError as error:
            yield AuditResult(text, None, maker, problem=str(error))
            continue

        results.save(text, settings, score, maker)
        yield AuditResult(text, score, maker)
