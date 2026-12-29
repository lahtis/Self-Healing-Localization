"""
File: origins.py — Which service made a translation.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Language files have only the texts. This remembers which service each
    translation came from, so that the services can be compared.
"""

import functools
import logging
import sqlite3
from pathlib import Path

from shl.language_parser import LanguageParser

from .database import AuditDatabase, make_id

logger = logging.getLogger(__name__)


class TranslationOrigins:
    """The services in the database. The languages are GLFM identities."""

    def __init__(self, path: Path | None = None) -> None:
        self._database = AuditDatabase(path)
        self._failure_reported = False

    def _report(self, error: Exception) -> None:
        if not self._failure_reported:
            self._failure_reported = True
            logger.warning(
                "%s cannot be used, so it is not known which service made "
                "a translation: %s",
                self._database.path,
                error,
            )

    def save(
        self,
        text: str,
        translation: str,
        target_lang: str,
        source_lang: str,
        service: str,
    ) -> None:
        """Remember the service. If several gave the same, the last one stays.

        A database that cannot be used is reported once. It does not prevent
        translating.
        """
        try:
            with self._database.connect() as connection:
                connection.execute(
                    "INSERT OR REPLACE INTO origins VALUES (?, ?)",
                    (
                        make_id(source_lang, text, target_lang, translation),
                        service,
                    ),
                )
        except (sqlite3.Error, OSError) as error:
            self._report(error)

    def get(
        self,
        text: str,
        translation: str,
        target_lang: str,
        source_lang: str,
    ) -> str | None:
        """Return the service, or None if it is not known."""
        if not self._database.path.exists():
            return None

        try:
            with self._database.connect() as connection:
                row = connection.execute(
                    "SELECT service FROM origins WHERE translation_id = ?",
                    (make_id(source_lang, text, target_lang, translation),),
                ).fetchone()
        except (sqlite3.Error, OSError) as error:
            self._report(error)
            return None

        return row[0] if row else None


_origins = TranslationOrigins()


@functools.cache
def _language_parser() -> LanguageParser:
    return LanguageParser()


def save_translation_service(
    text: str,
    translation: str,
    target_lang: str,
    source_lang: str,
    service: str,
) -> None:
    """Remember which service made a translation. The router calls this."""
    try:
        target = _language_parser().get_text_id(target_lang)
        source = _language_parser().get_text_id(source_lang)
    except ValueError as error:
        logger.debug("The service of a translation is not saved: %s", error)
        return

    _origins.save(text, translation, target, source, service)


def get_translation_service(
    text: str,
    translation: str,
    target_lang: str,
    source_lang: str,
) -> str | None:
    """Return the service that made a translation, such as "deepl".

    None means that it is not known: the translation was written or corrected
    by hand, it came from the glossary or only from the translation memory, or
    it is older than this feature.

    Args:
        text: The original text.
        translation: The translation, as it is in the language file.
        target_lang: Language of the translation.
        source_lang: Language of the text.
    """
    try:
        return _origins.get(
            text,
            translation,
            _language_parser().get_text_id(target_lang),
            _language_parser().get_text_id(source_lang),
        )
    except ValueError:
        return None
