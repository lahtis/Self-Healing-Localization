"""
File: usage_tracker.py — Characters that each service has translated.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Counts the characters and requests of each service, and stops at its
    limits. A limit is for one day, one month, all time or one text.

    The limits and the counts are in the SQLite database
    ~/.config/shl/usages.sql, which all programs that use SHL share. A new
    database gets the known limits of the services from
    shl/data/usage_limits.json. After that the user decides them.
"""

import contextlib
import json
import logging
import sqlite3
import threading
from collections.abc import Collection, Iterator
from datetime import date
from pathlib import Path
from typing import Any

from shl.utils.env_loader import get_env_value

from .exceptions import (
    RateLimitExceededError,
    TextTooLongError,
    UnchangedTranslationError,
)

logger = logging.getLogger(__name__)

USAGE_FILE = Path.home() / ".config" / "shl" / "usages.sql"
KNOWN_LIMITS_FILE = Path(__file__).resolve().parents[2] / "data" / "usage_limits.json"

PERIODS = ("day", "month", "total", "text")

# How long to wait for another program that is using the database.
LOCK_TIMEOUT_SECONDS = 10.0

# Increase when the tables change, and convert the old ones in _prepare().
SCHEMA_VERSION = 1

# A limit with requires_env is used instead of the others of the same period
# when that variable is set in .env.
SCHEMA = (
    """
    CREATE TABLE limits (
        service TEXT NOT NULL,
        period TEXT NOT NULL CHECK (period IN ('day', 'month', 'total', 'text')),
        requires_env TEXT NOT NULL DEFAULT '',
        amount INTEGER NOT NULL CHECK (amount >= 0),
        PRIMARY KEY (service, period, requires_env)
    )
    """,
    """
    CREATE TABLE usage (
        service TEXT NOT NULL,
        day TEXT NOT NULL,
        characters INTEGER NOT NULL DEFAULT 0,
        requests INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (service, day)
    )
    """,
)


def _today() -> str:
    return date.today().isoformat()


class UsageTracker:
    """Counts what the services translate, and stops at the limits."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()

        # Used if the file cannot be used. It lasts until the program ends.
        self._memory: sqlite3.Connection | None = None

        # (day, service, period) of the full limits that have been logged.
        self._reported: set[tuple[str, str, str]] = set()

    @property
    def path(self) -> Path:
        return self._path or USAGE_FILE

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def _database(self) -> Iterator[sqlite3.Connection]:
        """Give the database, locked from other threads and programs."""
        with self._lock:
            connection = self._connect()

            try:
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            finally:
                if connection is not self._memory:
                    connection.close()

    def _connect(self) -> sqlite3.Connection:
        """Start a transaction in the file, or in memory if that fails."""
        connection = None

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                self.path, timeout=LOCK_TIMEOUT_SECONDS, isolation_level=None
            )
            self._prepare(connection)
            return connection
        except (sqlite3.Error, OSError) as error:
            if connection is not None:
                connection.close()

            if self._memory is None:
                logger.warning(
                    "%s cannot be used, so the use of the services is counted "
                    "only until the program ends: %s",
                    self.path,
                    error,
                )
                self._memory = sqlite3.connect(
                    ":memory:", isolation_level=None, check_same_thread=False
                )

        self._prepare(self._memory)
        return self._memory

    @staticmethod
    def _prepare(connection: sqlite3.Connection) -> None:
        """Start a transaction, and create the tables of a new database."""
        connection.execute("BEGIN IMMEDIATE")
        version = connection.execute("PRAGMA user_version").fetchone()[0]

        if version != 0:
            return

        for table in SCHEMA:
            connection.execute(table)

        known = json.loads(KNOWN_LIMITS_FILE.read_text(encoding="utf-8"))

        connection.executemany(
            "INSERT INTO limits (service, period, requires_env, amount) "
            "VALUES (?, ?, ?, ?)",
            [
                (service, row["period"], row.get("requires_env", ""), row["amount"])
                for service, rows in known.items()
                for row in rows
            ],
        )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _limits(
        connection: sqlite3.Connection,
        service: str,
        given: Collection[str] = (),
    ) -> dict[str, int]:
        """Return the limits of a service that are in force, by period."""
        limits = {}

        # The rows without a variable come first, and the others replace them.
        for period, variable, amount in connection.execute(
            "SELECT period, requires_env, amount FROM limits "
            "WHERE service = ? ORDER BY requires_env",
            (service,),
        ):
            if not variable or variable in given or get_env_value(variable):
                limits[period] = amount

        return limits

    @staticmethod
    def _used(
        connection: sqlite3.Connection,
        service: str,
        today: str,
    ) -> dict[str, tuple[int, int]]:
        """Return the characters and requests of the day, month and all time."""
        first_day = {"day": today, "month": f"{today[:7]}-01", "total": ""}

        return {
            period: connection.execute(
                "SELECT COALESCE(SUM(characters), 0), COALESCE(SUM(requests), 0) "
                "FROM usage WHERE service = ? AND day BETWEEN ? AND ?",
                (service, first, today),
            ).fetchone()
            for period, first in first_day.items()
        }

    # ------------------------------------------------------------------
    # Counting
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def count(
        self,
        service: str,
        text: str,
        given: Collection[str] = (),
    ) -> Iterator[None]:
        """Count a text that is translated inside the with statement.

        The characters are reserved first, so that several threads or
        programs cannot exceed a limit together. They are given back if
        the service does not translate the text.

        Args:
            service: Name of the service.
            text: The text that is sent.
            given: Names of the variables whose value was given in the
                call instead of .env.

        Raises:
            RateLimitExceededError: The text does not fit in a limit.
            TextTooLongError: The text alone is too long.
        """
        day = _today()

        try:
            self._reserve(service, len(text), day, given)
        except sqlite3.Error as error:
            # Translating is more important than counting.
            logger.warning("Usage could not be saved: %s", error)
            yield
            return

        try:
            yield
        except UnchangedTranslationError:
            # The service answered, with the original text.
            raise
        except BaseException:
            self._give_back(service, len(text), day)
            raise

    def _reserve(
        self,
        service: str,
        characters: int,
        day: str,
        given: Collection[str],
    ) -> None:
        with self._database() as connection:
            limits = self._limits(connection, service, given)

            if characters > limits.get("text", characters):
                raise TextTooLongError(
                    f"The text has {characters} characters, and '{service}' "
                    f"takes at most {limits['text']}."
                )

            for period, (used, _) in self._used(connection, service, day).items():
                limit = limits.get(period)

                if limit is not None and used + characters > limit:
                    self._report(service, period, limit, day)
                    raise RateLimitExceededError(
                        f"{characters} more characters do not fit in the limit "
                        f"of '{service}': {used} of {limit} are used ({period})."
                    )

            self._add(connection, service, characters, day)

    def check(self, service: str) -> None:
        """Raise RateLimitExceededError if a limit of the service is full.

        For a service that tells only afterwards how much was used. The last
        request can therefore go over the limit.
        """
        day = _today()

        try:
            with self._database() as connection:
                limits = self._limits(connection, service)
                all_used = self._used(connection, service, day)
        except sqlite3.Error as error:
            logger.warning("Usage could not be read: %s", error)
            return

        for period, (used, _) in all_used.items():
            limit = limits.get(period)

            if limit is not None and used >= limit:
                raise RateLimitExceededError(
                    f"The limit of '{service}' is full: {used} of {limit} "
                    f"are used ({period})."
                )

    def add(self, service: str, amount: int) -> None:
        """Count one request that has been made. See check()."""
        try:
            with self._database() as connection:
                self._add(connection, service, amount, _today())
        except sqlite3.Error as error:
            logger.warning("Usage could not be saved: %s", error)

    @staticmethod
    def _add(
        connection: sqlite3.Connection,
        service: str,
        amount: int,
        day: str,
    ) -> None:
        connection.execute(
            "INSERT INTO usage (service, day, characters, requests) "
            "VALUES (?, ?, ?, 1) ON CONFLICT (service, day) DO UPDATE SET "
            "characters = characters + excluded.characters, "
            "requests = requests + 1",
            (service, day, amount),
        )

    def _give_back(self, service: str, characters: int, day: str) -> None:
        try:
            with self._database() as connection:
                connection.execute(
                    "UPDATE usage SET characters = MAX(0, characters - ?), "
                    "requests = MAX(0, requests - 1) "
                    "WHERE service = ? AND day = ?",
                    (characters, service, day),
                )
        except sqlite3.Error as error:
            logger.warning("Usage could not be saved: %s", error)

    def _report(self, service: str, period: str, limit: int, day: str) -> None:
        """Log once a day that a limit is full."""
        if (day, service, period) not in self._reported:
            self._reported.add((day, service, period))
            logger.warning(
                "The limit of '%s' (%d characters, %s) is full; "
                "the next service is used",
                service,
                limit,
                period,
            )

    # ------------------------------------------------------------------
    # Limits and statistics
    # ------------------------------------------------------------------

    def set_limit(self, service: str, period: str, amount: int | None) -> None:
        """Set the limit of a service, or remove it with None.

        It replaces all limits of the period, also those that depend on a
        variable in .env.
        """
        if period not in PERIODS:
            raise ValueError(f"The period must be one of: {', '.join(PERIODS)}")

        if amount is not None and (
            not isinstance(amount, int) or isinstance(amount, bool) or amount < 0
        ):
            raise ValueError("The limit must be a whole number that is 0 or greater")

        with self._database() as connection:
            connection.execute(
                "DELETE FROM limits WHERE service = ? AND period = ?",
                (service, period),
            )

            if amount is not None:
                connection.execute(
                    "INSERT INTO limits (service, period, amount) VALUES (?, ?, ?)",
                    (service, period, amount),
                )

    def get_stats(self) -> dict[str, dict[str, Any]]:
        """Return the use and the limits of each service.

        A service is included if it has been used or has a limit. A limit
        that does not exist is None.
        """
        today = _today()
        stats = {}

        with self._database() as connection:
            services = connection.execute(
                "SELECT service FROM limits UNION "
                "SELECT service FROM usage ORDER BY 1"
            ).fetchall()

            for (service,) in services:
                limits = self._limits(connection, service)
                used = self._used(connection, service, today)
                stats[service] = {
                    "text": {"limit": limits.get("text")},
                    **{
                        period: {
                            "characters": characters,
                            "requests": requests,
                            "limit": limits.get(period),
                        }
                        for period, (characters, requests) in used.items()
                    },
                }

        return stats

    def reset(self, service: str | None = None) -> None:
        """Forget the use of one service, or of all. The limits stay."""
        with self._database() as connection:
            if service is None:
                connection.execute("DELETE FROM usage")
            else:
                connection.execute(
                    "DELETE FROM usage WHERE service = ?", (service,)
                )
