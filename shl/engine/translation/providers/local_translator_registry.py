"""
File: shl/engine/translation/providers/local_translator_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime registry of (source_lang, target_lang) support status.

    Registry state is shared between LocalRegistry instances so that
    runtime language-pair knowledge survives adapter recreation.

    This module performs no HTTP calls. It only tracks which pairs the
    caller has observed to work or fail.
"""

import threading
import time
from dataclasses import dataclass, field
from typing import ClassVar

from shl.config import get_ttl


@dataclass
class PairStatus:
    """Support status for a single (source, target) language pair."""

    supported: bool = True
    last_checked: float = field(default_factory=time.time)
    failure_count: int = 0


class LocalRegistry:
    """Shared runtime registry of language-pair support per engine.

    All instances share the same underlying state, so adapters can be
    recreated without losing runtime knowledge about which pairs work.
    """

    _shared_status: ClassVar[
        dict[str, dict[tuple[str, str], PairStatus]]
    ] = {}

    # All instances share the status, so they share the lock as well.
    _lock: ClassVar[threading.RLock] = threading.RLock()

    def __init__(
        self,
        blacklist_threshold: int = 3,
        retry_after_seconds: float | None = None,
    ):
        self._status = LocalRegistry._shared_status
        self._blacklist_threshold = blacklist_threshold
        self._retry_after_seconds = retry_after_seconds

    def _retry_after(self) -> float:
        """Return the time from shl-config.json unless one was given."""
        if self._retry_after_seconds is not None:
            return self._retry_after_seconds

        seconds: float = get_ttl("local")
        return seconds

    @classmethod
    def shared(
        cls,
        blacklist_threshold: int = 3,
        retry_after_seconds: float | None = None,
    ) -> "LocalRegistry":
        """Return a registry using the shared runtime state."""
        return cls(
            blacklist_threshold=blacklist_threshold,
            retry_after_seconds=retry_after_seconds,
        )

    def _pair_key(
        self,
        source_lang: str | None,
        target_lang: str,
    ) -> tuple[str, str]:
        """Normalize a language pair into a stable key."""
        return (
            (source_lang or "auto").strip().lower(),
            target_lang.strip().lower(),
        )

    def is_supported(
        self,
        engine: str,
        source_lang: str | None,
        target_lang: str,
    ) -> bool:
        """Return whether the engine is believed to support the pair.

        An unknown pair is treated as supported (optimistic). A pair
        blacklisted by repeated failures is re-enabled after the
        retry window elapses.
        """
        pair = self._pair_key(source_lang, target_lang)

        with self._lock:
            status = self._status.get(engine, {}).get(pair)

            if status is None:
                return True

            if not status.supported and (
                time.time() - status.last_checked
                > self._retry_after()
            ):
                status.supported = True
                status.failure_count = 0
                status.last_checked = time.time()
                return True

            return status.supported

    def mark_failure(
        self,
        engine: str,
        source_lang: str | None,
        target_lang: str,
    ) -> None:
        """Record a failure; blacklist after the threshold."""
        pair = self._pair_key(source_lang, target_lang)

        with self._lock:
            engine_map = self._status.setdefault(engine, {})
            status = engine_map.setdefault(pair, PairStatus())

            status.failure_count += 1
            status.last_checked = time.time()

            if status.failure_count >= self._blacklist_threshold:
                status.supported = False

    def mark_success(
        self,
        engine: str,
        source_lang: str | None,
        target_lang: str,
    ) -> None:
        """Reset failure state and mark the pair as supported."""
        pair = self._pair_key(source_lang, target_lang)

        with self._lock:
            engine_map = self._status.setdefault(engine, {})

            engine_map[pair] = PairStatus(
                supported=True,
                last_checked=time.time(),
                failure_count=0,
            )

    def count_pairs(self, engine: str) -> tuple[int, int]:
        """Return how many pairs are known and how many of them are avoided."""
        with self._lock:
            pairs = self._status.get(engine, {}).values()
            return len(pairs), sum(not status.supported for status in pairs)

    def clear(self, engine: str | None = None) -> None:
        """Clear runtime registry state for one engine or all engines."""
        with self._lock:
            if engine is None:
                self._status.clear()
                return

            self._status.pop(engine, None)
