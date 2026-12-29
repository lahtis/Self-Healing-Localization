"""
File: database.py — The database of the audit.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    ~/.config/shl/audits.sql is a SQLite database that all programs that use
    SHL share. It has no texts or translations, only a hash of each one. The
    reason of a score and the suggestion of a model are saved as they are.
"""

import contextlib
import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

AUDIT_FILE = Path.home() / ".config" / "shl" / "audits.sql"

# How long to wait for another program that is using the database.
LOCK_TIMEOUT_SECONDS = 10.0

# The changes from each version of the tables to the next one. A new database
# gets them all. Never change the old ones, only add.
MIGRATIONS = (
    """
    CREATE TABLE origins (
        translation_id TEXT PRIMARY KEY,
        service TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE results (
        audit_id TEXT PRIMARY KEY,
        fluency INTEGER NOT NULL,
        fidelity INTEGER NOT NULL,
        reason TEXT NOT NULL,
        source_lang TEXT NOT NULL,
        target_lang TEXT NOT NULL,
        service TEXT,
        audit_service TEXT NOT NULL,
        model TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE suggestions (
        suggestion_id TEXT PRIMARY KEY,
        suggestion TEXT NOT NULL
    )
    """,
)


def make_id(*parts: object) -> str:
    """Return a hash of texts, so that they are not saved themselves."""
    return hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()


class AuditDatabase:
    """The file. It is created when something is saved for the first time."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path or AUDIT_FILE

    @contextlib.contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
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
                version = connection.execute("PRAGMA user_version").fetchone()[0]

                if version < len(MIGRATIONS):
                    for change in MIGRATIONS[version:]:
                        connection.execute(change)

                    connection.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")

                yield connection
                connection.execute("COMMIT")
