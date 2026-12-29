"""
File: results.py — The saved scores.
Author: Tuomas Lähteenmäki
License: MIT
"""

from pathlib import Path

from .database import AuditDatabase, make_id
from .scoring import QUESTION_VERSION, AuditScore
from .settings import AuditSettings
from .suggestions import SUGGESTION_VERSION
from .texts import AuditText


def _audit_id(text: AuditText, settings: AuditSettings) -> str:
    """Everything that can change the scores is a part of the identity."""
    return make_id(
        text.source_lang,
        text.text,
        text.target_lang,
        text.translation,
        text.context,
        sorted(text.keep),
        settings.service,
        settings.model,
        QUESTION_VERSION,
    )


class AuditResults:
    """The scores in the database."""

    def __init__(self, path: Path | None = None) -> None:
        self._database = AuditDatabase(path)

    def get(self, text: AuditText, settings: AuditSettings) -> AuditScore | None:
        """Return the scores of an earlier audit of the same translation."""
        if not self._database.path.exists():
            return None

        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT fluency, fidelity, reason FROM results WHERE audit_id = ?",
                (_audit_id(text, settings),),
            ).fetchone()

        return AuditScore(*row) if row else None

    def save(
        self,
        text: AuditText,
        settings: AuditSettings,
        score: AuditScore,
        service: str | None,
    ) -> None:
        """Save the scores. service is the one that made the translation."""
        with self._database.connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _audit_id(text, settings),
                    score.fluency,
                    score.fidelity,
                    score.reason,
                    text.source_lang,
                    text.target_lang,
                    service,
                    settings.service,
                    settings.model,
                ),
            )

    def get_suggestion(self, text: AuditText, settings: AuditSettings) -> str | None:
        """Return an earlier suggestion, "" if the model had no usable one, or None."""
        if not self._database.path.exists():
            return None

        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT suggestion FROM suggestions WHERE suggestion_id = ?",
                (make_id(_audit_id(text, settings), SUGGESTION_VERSION),),
            ).fetchone()

        return row[0] if row else None

    def save_suggestion(
        self,
        text: AuditText,
        settings: AuditSettings,
        suggestion: str,
    ) -> None:
        """Save a suggestion, so that it is not asked again."""
        with self._database.connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO suggestions VALUES (?, ?)",
                (make_id(_audit_id(text, settings), SUGGESTION_VERSION), suggestion),
            )
