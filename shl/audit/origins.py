"""
File: origins.py — Which service made a translation.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Language files have only the texts. This remembers which service each
    translation came from, so that the services can be compared later.

    The SQLite database ~/.config/shl/audits.sql is shared by all programs
    that use SHL. It has no texts, only a hash of each one.
"""

import contextlib
import functools
import hashlib
import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

from shl.language_parser import LanguageParser

logger = logging.getLogger(__name__)

AUDIT_FILE = Path.home() / ".config" / "shl" / "audits.sql"

# How long to wait for another program that is using the database.
LOCK_TIMEOUT_SECONDS = 10.0

# Increase when the tables change, and convert the old ones in _database().
SCHEMA_VERSION = 1

SCHEMA = (
    """
    CREATE TABLE origins (
        translation_id TEXT PRIMARY KEY,
        service TEXT NOT NULL
    )
    """,
)


def _translation_id(
    text: str,
    translation: str,
    target_lang: str,
    source_lang: str,
) -> str:
    content = json.dumps([source_lang, text, target_lang, translation])
    return hashlib.sha256(content.encode("ascii")).hexdigest()


class TranslationOrigins:
    """The database of the services. The languages are GLFM identities."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._failure_reported = False

    @property
    def path(self) -> Path:
        return self._path or AUDIT_FILE

    @contextlib.contextmanager
    def _database(self) -> Iterator[sqlite3.Connection]:
        """Give the database, locked from other threads and programs."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)

            with contextlib.closing(
                sqlite3.connect(
                    self.path, timeout=LOCK_TIMEOUT_SECONDS, isolation_level=None
                )
            ) as connection:
                connection.execute("BEGIN IMMEDIATE")

                # Closing without COMMIT cancels the changes.
                if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                    for table in SCHEMA:
                        connection.execute(table)

                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

                yield connection
                connection.execute("COMMIT")

    def _report(self, error: Exception) -> None:
        if not self._failure_reported:
            self._failure_reported = True
            logger.warning(
                "%s cannot be used, so it is not known which service made "
                "a translation: %s",
                self.path,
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
            with self._database() as connection:
                connection.execute(
                    "INSERT OR REPLACE INTO origins VALUES (?, ?)",
                    (
                        _translation_id(text, translation, target_lang, source_lang),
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
        if not self.path.exists():
            return None

        try:
            with self._database() as connection:
                row = connection.execute(
                    "SELECT service FROM origins WHERE translation_id = ?",
                    (_translation_id(text, translation, target_lang, source_lang),),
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
