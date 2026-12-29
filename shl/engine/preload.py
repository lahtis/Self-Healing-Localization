"""
File: shl/engine/preload.py
Author: Tuomas Lähteenmäki
Version: 0.1.0
License: MIT
Description:
    Progress events for engine preloading.

    The preload generator yields PreloadEvent instances while the
    engine loads GLFM, locale files, and optionally translates
    missing keys. Callers (UI, CLI, splash screens) consume the
    events and decide how to display them.

    The engine does not render anything. It only reports what is
    happening and how far it has progressed.

    Event kinds, in the order they are emitted:

        glfm        GLFM database is being loaded
        language    A locale file is being loaded
        translate   Missing keys are being translated
        ready       All requested work is complete

    Every event carries both phase progress (done/total) and key
    progress (translated/missing) so a caller can choose which one
    to display.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from shl.engine.translation.exceptions import (
    NoServiceAnsweredError,
    NoServiceEnabledError,
)

# Event kinds. These are stable strings; callers may compare against
# them directly.
KIND_GLFM = "glfm"
KIND_SCAN = "scan"
KIND_LANGUAGE = "language"
KIND_TRANSLATE = "translate"
KIND_READY = "ready"

# Reasons why texts were left without a translation, in PreloadEvent.problem.
PROBLEM_NO_SERVICE = "no_service"
PROBLEM_NO_ANSWER = "no_answer"
PROBLEM_LANGUAGE = "language"
PROBLEM_SOURCE_LANGUAGE = "source_language"

BASE_LANG_MISSING = (
    "The language of the texts in the program is not known. "
    "Give base_lang in the code or in config.conf of the program."
)

PROBLEM_MESSAGES = {
    PROBLEM_NO_SERVICE: (
        "No translation service is in use. "
        "Turn one on in ~/.config/shl/shl-policy-config.json"
    ),
    PROBLEM_NO_ANSWER: "The translation services do not answer",
    PROBLEM_SOURCE_LANGUAGE: BASE_LANG_MISSING,
    PROBLEM_LANGUAGE: "The language is not supported by the services in use",
}

# The translating stops after this many texts in a row without an answer, or
# when they have taken this many seconds.
MAX_TEXTS_WITHOUT_ANSWER = 2
MAX_SECONDS_WITHOUT_ANSWER = 10.0


class ServiceWatch:
    """Notices that no service answers, so that the user need not wait."""

    def __init__(self) -> None:
        self._texts = 0
        self._seconds = 0.0
        self._enabled = True

    @property
    def stopped(self) -> bool:
        """True when it is useless to try more texts."""
        return (
            not self._enabled
            or self._texts >= MAX_TEXTS_WITHOUT_ANSWER
            or self._seconds >= MAX_SECONDS_WITHOUT_ANSWER
        )

    @property
    def problem(self) -> str:
        """The reason for stopping, or "" when not stopped."""
        if not self._enabled:
            return PROBLEM_NO_SERVICE

        return PROBLEM_NO_ANSWER if self.stopped else ""

    def translate(self, translate: Callable[[], str | None]) -> str | None:
        """Call the function, and return None if no service answers."""
        start = time.monotonic()

        try:
            translated = translate()
        except NoServiceEnabledError:
            self._enabled = False
            return None
        except NoServiceAnsweredError:
            self._texts += 1
            self._seconds += time.monotonic() - start
            return None

        self._texts = 0
        self._seconds = 0.0
        return translated


@dataclass(frozen=True)
class PreloadEvent:
    """One step of LocalizationEngine.preload(), for showing the progress.

    Attributes:
        kind: The phase: "scan", "glfm", "language", "translate" or "ready".
        done, total: Completed and all steps of the phase. They do not count
            texts.
        message: Text for the user.
        translated, missing: Number of texts that are ready and that are
            missing in the active language.
        current_key: The key that is being translated, or "" in the other
            phases.
        problem: In the last event, why the translating was stopped:
            "no_service" (no service is on), "no_answer" (the services do not
            answer), "language" (no service has the language),
            "source_language" (base_lang is not given), or "".
    """

    kind: str
    done: int
    total: int
    message: str
    translated: int = 0
    missing: int = 0
    current_key: str = ""
    problem: str = ""

    @property
    def key_total(self) -> int:
        """Total number of keys considered (translated + missing)."""
        return self.translated + self.missing

    @property
    def phase_fraction(self) -> float:
        """Phase progress as 0.0..1.0. Safe when total is 0."""
        if self.total <= 0:
            return 1.0
        return min(1.0, self.done / self.total)

    @property
    def key_fraction(self) -> float:
        """Key progress as 0.0..1.0. Safe when there are no keys."""
        if self.key_total <= 0:
            return 1.0
        return min(1.0, self.translated / self.key_total)
