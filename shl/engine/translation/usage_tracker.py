"""
File: usage_tracker.py — Characters that each service has translated.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Counts the characters and requests of each service, and starts from
    zero when the month changes. A service can have a monthly limit in the
    "usage" section of shl-config.json.

    All programs that use SHL share the count, which is in
    ~/.cache/shl/usage_stats.json.
"""

import contextlib
import json
import logging
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from shl.config import get_config_value
from shl.json_file import write_json
from shl.utils.language_file import file_state, locked_folder

from .exceptions import RateLimitExceededError, UnchangedTranslationError

logger = logging.getLogger(__name__)

USAGE_FILE = Path.home() / ".cache" / "shl" / "usage_stats.json"


def _current_month() -> str:
    return datetime.now().strftime("%Y-%m")


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class UsageTracker:
    """Counts what the services translate, and stops at the limits."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()

        # Content of the file. If the file cannot be written, the count
        # goes on here until the program ends.
        self._month = ""
        self._used: dict[str, dict[str, int]] = {}
        self._file_state: tuple[int, int, int] | None = None

        # (month, service) pairs whose full limit has been logged.
        self._reported: set[tuple[str, str]] = set()

    @property
    def path(self) -> Path:
        return self._path or USAGE_FILE

    # ------------------------------------------------------------------
    # File
    # ------------------------------------------------------------------

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """Keep other threads and programs from changing the counts."""
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(parents=True, exist_ok=True)

        with self._lock, locked_folder(self.path.parent):
            yield

    def _read(self) -> None:
        """Read the counts that other programs have saved."""
        state = file_state(self.path)

        if state != self._file_state:
            self._file_state = state
            self._month, self._used = self._read_file()

        month = _current_month()

        if self._month != month:
            self._month, self._used = month, {}

    def _read_file(self) -> tuple[str, dict[str, dict[str, int]]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            month, providers = data["month"], data["providers"]
            used = {
                service: {
                    name: counts[name]
                    for name in ("used_chars", "requests_count")
                }
                for service, counts in providers.items()
            }
        except FileNotFoundError:
            return "", {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning(
                "The usage file %s is broken, counting starts from zero: %r",
                self.path,
                error,
            )
            return "", {}

        return month, {
            service: counts
            for service, counts in used.items()
            if all(map(_is_count, counts.values()))
        }

    def _write(self) -> None:
        try:
            write_json(
                self.path,
                {"month": self._month, "providers": self._used},
                end="\n",
            )
        except OSError as error:
            logger.warning("Usage could not be saved: %s", error)

        self._file_state = file_state(self.path)

    # ------------------------------------------------------------------
    # Counting
    # ------------------------------------------------------------------

    @staticmethod
    def limit(service: str) -> float | None:
        """Return the monthly limit of a service, or None without one."""
        # Read every time, because the file may change while SHL is running.
        value: float | None = get_config_value(f"usage.{service}")
        return value

    @contextlib.contextmanager
    def count(self, service: str, text: str) -> Iterator[None]:
        """Count a text that is translated inside the with statement.

        The characters are reserved first, so that several threads or
        programs cannot exceed the limit together. They are given back if
        the service does not translate the text.

        Raises:
            RateLimitExceededError: The text does not fit in the limit.
        """
        month = self._reserve(service, len(text))

        try:
            yield
        except UnchangedTranslationError:
            # The service answered, with the original text.
            raise
        except BaseException:
            self._give_back(service, len(text), month)
            raise

    def _reserve(self, service: str, characters: int) -> str:
        with self._locked():
            self._read()
            counts = self._used.get(
                service, {"used_chars": 0, "requests_count": 0}
            )
            used = counts["used_chars"] + characters
            limit = self.limit(service)

            if limit is not None and used > limit:
                self._report(service, limit)
                raise RateLimitExceededError(
                    f"The monthly limit of '{service}' in shl-config.json "
                    f"does not allow {characters} more characters: "
                    f"{counts['used_chars']} of {limit} are used."
                )

            self._used[service] = {
                "used_chars": used,
                "requests_count": counts["requests_count"] + 1,
            }
            self._write()
            return self._month

    def _give_back(self, service: str, characters: int, month: str) -> None:
        with self._locked():
            self._read()
            counts = self._used.get(service)

            # The counts may have been reset in the meantime.
            if counts is None or self._month != month:
                return

            counts["used_chars"] = max(0, counts["used_chars"] - characters)
            counts["requests_count"] = max(0, counts["requests_count"] - 1)
            self._write()

    def _report(self, service: str, limit: float) -> None:
        """Log once a month that the limit of a service is full."""
        if (self._month, service) not in self._reported:
            self._reported.add((self._month, service))
            logger.warning(
                "The monthly limit of '%s' (%s characters) is full; "
                "the next service is used",
                service,
                limit,
            )

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_stats(self) -> dict[str, Any]:
        """Return the use of this month.

        A service is included if it has been used or has a limit. Without
        a limit, max_chars and remaining_chars are None.
        """
        with self._lock:
            self._read()
            month = self._month
            used = {name: dict(counts) for name, counts in self._used.items()}

        limits = get_config_value("usage")
        names = used.keys() | (limits if isinstance(limits, dict) else {})
        providers = {}

        for name in sorted(names):
            counts = used.get(name, {"used_chars": 0, "requests_count": 0})
            limit = self.limit(name)

            if name not in used and limit is None:
                continue

            providers[name] = {
                **counts,
                "max_chars": limit,
                "remaining_chars": (
                    None if limit is None
                    else max(0, limit - counts["used_chars"])
                ),
            }

        return {"month": month, "providers": providers}

    def reset(self, service: str | None = None) -> None:
        """Start one service, or all of them, from zero."""
        with self._locked():
            self._read()

            if service is None:
                self._used = {}
            else:
                self._used.pop(service, None)

            self._write()
