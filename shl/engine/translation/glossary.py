"""
File: glossary.py — The user's own words and translations.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Two lists: words that are never translated, such as the names of
    programs, and translations that are used instead of a service when the
    whole text is the same. In a longer text they help the language models.

    They are in the SQLite database ~/.config/shl/glossary.sql, which all
    programs that use SHL share. It is empty until the user adds something.
"""

import contextlib
import logging
import re
import sqlite3
import threading
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import NamedTuple

from .html import HTMLIntegrityError, TranslationIntegrityValidator
from .placeholder import DEFAULT_PLACEHOLDER_PATTERN, same_placeholders

logger = logging.getLogger(__name__)

GLOSSARY_FILE = Path.home() / ".config" / "shl" / "glossary.sql"

# How long to wait for another program that is using the database.
LOCK_TIMEOUT_SECONDS = 10.0

# Increase when the tables change, and convert the old ones in _database().
SCHEMA_VERSION = 1

# An empty target_lang means every language.
SCHEMA = (
    """
    CREATE TABLE kept_words (
        word TEXT NOT NULL,
        target_lang TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (word, target_lang)
    )
    """,
    """
    CREATE TABLE translations (
        source_lang TEXT NOT NULL,
        text TEXT NOT NULL,
        target_lang TEXT NOT NULL,
        translation TEXT NOT NULL,
        PRIMARY KEY (source_lang, text, target_lang)
    )
    """,
)

# SQLite increases this number in the header of the file at every change.
_CHANGE_COUNTER = slice(24, 28)


class GlossaryContent(NamedTuple):
    """Everything in the glossary.

    Attributes:
        kept_words: Pairs of a word and a language. The language is "" when
            the word is kept in all of them.
        translations: The translations by source language, text and target
            language.
    """

    kept_words: frozenset[tuple[str, str]]
    translations: dict[tuple[str, str, str], str]


def _continues_word(character: str) -> bool:
    # The letters of a language without spaces between the words, such as
    # Chinese, have no case. They do not make the word longer.
    return (
        character.isdigit()
        or character == "_"
        or character.lower() != character.upper()
    )


def find_words(text: str, words: Collection[str]) -> list[tuple[int, int]]:
    """Return where the words are in a text, as whole words.

    Upper and lower case are different. Of overlapping words the first one
    is chosen, and of those that start at the same place the longest.
    """
    found = []

    for word in words:
        start = text.find(word)

        while word and start >= 0:
            end = start + len(word)

            if not (
                _continues_word(word[0]) and _continues_word(text[start - 1 : start])
                or _continues_word(word[-1]) and _continues_word(text[end : end + 1])
            ):
                found.append((start, end))

            start = text.find(word, start + 1)

    spans: list[tuple[int, int]] = []

    for start, end in sorted(found, key=lambda span: (span[0], -span[1])):
        if not spans or start >= spans[-1][1]:
            spans.append((start, end))

    return spans


def check_translation(text: str, translation: str) -> None:
    """Raise ValueError if a translation could break the text."""
    if not text or not translation:
        raise ValueError("The text or the translation is empty")

    if not same_placeholders(text, translation):
        raise ValueError("The placeholders, such as {name}, must be the same")

    try:
        TranslationIntegrityValidator.validate_html(text, translation)
    except HTMLIntegrityError:
        raise ValueError("The HTML tags must be the same") from None


class Glossary:
    """The database of the glossary. The languages are ISO 639-3 identities."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._content = GlossaryContent(frozenset(), {})

        # State of the file when _content was read.
        self._version: object = None

    @property
    def path(self) -> Path:
        return self._path or GLOSSARY_FILE

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------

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

    def _file_version(self) -> object:
        """Return a value that changes when the file changes."""
        try:
            with open(self.path, "rb") as file:
                header = file.read(_CHANGE_COUNTER.stop)
        except FileNotFoundError:
            return None

        status = self.path.stat()
        return (
            self.path,
            status.st_ino,
            status.st_mtime_ns,
            header[_CHANGE_COUNTER],
        )

    def read(self) -> GlossaryContent:
        """Return the content. The file is read only when it has changed.

        A file that cannot be read is reported once, and the texts are
        translated without it.
        """
        with self._lock:
            try:
                version = self._file_version()

                if version == self._version:
                    return self._content

                self._version = version
                self._content = GlossaryContent(frozenset(), {})

                if version is not None:
                    self._content = self._read_file()
            except (sqlite3.Error, OSError) as error:
                logger.warning("%s cannot be used: %s", self.path, error)

            return self._content

    def _read_file(self) -> GlossaryContent:
        with self._database() as connection:
            return GlossaryContent(
                frozenset(
                    connection.execute("SELECT word, target_lang FROM kept_words")
                ),
                {
                    (source, text, target): translation
                    for source, text, target, translation in connection.execute(
                        "SELECT source_lang, text, target_lang, translation "
                        "FROM translations"
                    )
                },
            )

    # ------------------------------------------------------------------
    # Changes
    # ------------------------------------------------------------------

    def keep_word(self, word: str, target_lang: str = "") -> None:
        """Add a word that is not translated."""
        word = word.strip()

        if not word:
            raise ValueError("The word is empty")

        with self._database() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO kept_words (word, target_lang) VALUES (?, ?)",
                (word, target_lang),
            )

    def add_translation(
        self,
        text: str,
        translation: str,
        target_lang: str,
        source_lang: str,
    ) -> None:
        """Add a translation, or replace the previous one."""
        text = text.strip()
        translation = translation.strip()
        check_translation(text, translation)

        with self._database() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO translations "
                "(source_lang, text, target_lang, translation) VALUES (?, ?, ?, ?)",
                (source_lang, text, target_lang, translation),
            )

    def add_missing(self, content: GlossaryContent) -> None:
        """Add all the rows at once. Those that exist do not change."""
        with self._database() as connection:
            connection.executemany(
                "INSERT OR IGNORE INTO kept_words (word, target_lang) VALUES (?, ?)",
                content.kept_words,
            )
            connection.executemany(
                "INSERT OR IGNORE INTO translations "
                "(source_lang, text, target_lang, translation) VALUES (?, ?, ?, ?)",
                [(*key, value) for key, value in content.translations.items()],
            )

    def remove(self, text: str, target_lang: str | None = None) -> int:
        """Remove a word and its translations. Return how many there were.

        With a language only those of that language are removed.
        """
        condition, values = "", [text.strip()]

        if target_lang is not None:
            condition = " AND target_lang = ?"
            values.append(target_lang)

        with self._database() as connection:
            return sum(
                connection.execute(
                    f"DELETE FROM {table} WHERE {column} = ?{condition}", values
                ).rowcount
                for table, column in (("kept_words", "word"), ("translations", "text"))
            )

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get_translation(
        self,
        text: str,
        target_lang: str,
        source_lang: str,
    ) -> str | None:
        """Return the translation of exactly this text, or None."""
        words = text.strip()
        translation = self.read().translations.get((source_lang, words, target_lang))

        # The spaces around the text stay.
        return translation and text.replace(words, translation, 1)

    def find_translations(
        self,
        text: str,
        target_lang: str,
        source_lang: str,
    ) -> dict[str, str]:
        """Return the words that are in a text, with their translations.

        Upper and lower case are the same here, because "Branch" also helps
        with "Create a new branch".
        """
        # The name of a placeholder is not a word of the text.
        content = re.sub(DEFAULT_PLACEHOLDER_PATTERN, " ", text).casefold()
        translations = {
            word: translation
            for (source, word, target), translation in self.read().translations.items()
            if (source, target) == (source_lang, target_lang)
        }
        spans = find_words(content, {word.casefold() for word in translations})
        found = {content[start:end] for start, end in spans}

        return {
            word: translation
            for word, translation in sorted(translations.items())
            if word.casefold() in found
        }

    def get_kept_words(self, text: str, target_lang: str) -> tuple[str, ...]:
        """Return the words of a text that are not translated."""
        words = {
            word
            for word, language in self.read().kept_words
            if language in ("", target_lang)
        }
        found = {text[start:end] for start, end in find_words(text, words)}
        return tuple(sorted(found))
