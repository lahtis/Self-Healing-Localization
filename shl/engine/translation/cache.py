"""
File: cache.py — Translation cache for SHL.
Author: Tuomas Lähteenmäki
Version: 0.3.1
License: MIT
Description: Memory-backed translation cache with optional disk persistence.
             Prevents duplicate remote API calls with TTL, max_size eviction,
             and optional JSON persistence for warm starts and debugging.
"""

import atexit
import contextlib
import hashlib
import json
import logging
import os
import threading
import time
import weakref
from pathlib import Path
from typing import TYPE_CHECKING

from shl.utils.language_file import file_state, locked_folder

if TYPE_CHECKING:
    # Python 3.10 has no typing.Self.
    from typing_extensions import Self

logger = logging.getLogger(__name__)

TRANSLATION_CACHE_TTL = 3600


def _save_at_exit(reference: "weakref.ref[TranslationCache]") -> None:
    """Save the translations that were made after the last save."""
    cache = reference()

    if cache is not None and cache.is_dirty():
        cache.save_to_disk()


class TranslationCache:
    """
    Translation cache with optional disk persistence.

    Args:
        ttl: Time-to-live in seconds (default 3600 = 1h).
        max_size: Maximum number of entries before eviction (default 10000).
        persist: Save cache to disk for warm starts (default True).
        persist_path: Path for persistence file.
            Default: ~/.cache/shl/shl_cache.json
    """

    def __init__(
        self,
        ttl: int = TRANSLATION_CACHE_TTL,
        max_size: int = 10000,
        persist: bool = True,
        persist_path: str | None = None,
    ):
        self.cache: dict[str, tuple[str, float]] = {}
        self.ttl = ttl
        self.max_size = max_size
        self.persist = persist
        self.persist_path = (Path(persist_path).expanduser() if persist_path else Path.home() / ".cache" / "shl" / "shl_cache.json")
        self._lock = threading.RLock()
        self._dirty = False
        self._last_save = 0.0
        self._file_state: tuple[int, int, int] | None = None

        if self.persist:
            self._load_from_disk()
            atexit.register(_save_at_exit, weakref.ref(self))

    # ------------------------------------------------------------------
    # KEY GENERATION (existing MD5 logic preserved)
    # ------------------------------------------------------------------

    def _generate_key(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        formality: str | None = None,
        context_type: str | None = None,
        style_id: str | None = None,
        glossary: str = "",
    ) -> str:
        """Create a unique deterministic MD5 hex digest."""
        raw_key = f"{text}:{source_lang}:{target_lang}:{formality or ''}:{context_type or ''}:{style_id or ''}"

        # Added only when set, so existing cache files stay valid.
        if glossary:
            raw_key += f":{glossary}"

        return hashlib.md5(raw_key.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------
    # DISK PERSISTENCE (new)
    # ------------------------------------------------------------------

    def _read_file(self) -> dict[str, tuple[str, float]]:
        """Return the entries of the file that have not expired."""
        try:
            with self.persist_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except (ValueError, OSError) as e:
            logger.warning(f"Failed to load cache from disk: {e}")
            return {}

        if not isinstance(data, dict):
            return {}

        oldest = time.time() - self.ttl
        entries = {}

        for key, entry in data.items():
            if not isinstance(entry, list) or len(entry) != 2:
                continue
            cached_text, timestamp = entry
            if (
                isinstance(cached_text, str)
                and isinstance(timestamp, (int, float))
                and timestamp >= oldest
            ):
                entries[key] = (cached_text, timestamp)

        return entries

    def _load_from_disk(self) -> None:
        """Take the entries that other programs have saved."""
        with self._lock:
            state = file_state(self.persist_path)

            if state == self._file_state:
                return

            self._file_state = state
            entries = self._read_file()
            self._merge(entries)

        if entries:
            logger.info(f"Loaded {len(entries)} entries from {self.persist_path}")

    def _merge(self, entries: dict[str, tuple[str, float]]) -> None:
        """Add entries to the cache. The newest translation is kept."""
        for key, entry in entries.items():
            if key not in self.cache or self.cache[key][1] < entry[1]:
                self.cache[key] = entry

        if len(self.cache) > self.max_size:
            newest = sorted(
                self.cache.items(),
                key=lambda item: item[1][1],
                reverse=True,
            )
            self.cache = dict(newest[: self.max_size])

    def save_to_disk(self) -> bool:
        """
        Save the cache to disk, together with the entries of other programs.

        Returns:
            True if successful.
        """
        if not self.persist:
            return False

        path = self.persist_path
        tmp_path = path.with_name(
            f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp"
        )

        try:
            path.parent.mkdir(parents=True, exist_ok=True)

            # The file is written under the lock as well. Two threads that
            # write it at the same time would break it.
            with self._lock, locked_folder(path.parent):
                self._load_from_disk()

                with tmp_path.open("w", encoding="utf-8") as f:
                    json.dump(self.cache, f, indent=2, ensure_ascii=False)

                os.replace(tmp_path, path)

                self._file_state = file_state(path)
                self._dirty = False
                self._last_save = time.time()
                logger.info(f"Saved {len(self.cache)} entries to {path}")

            return True

        except OSError as e:
            logger.error(f"Failed to save cache to disk: {e}")
            with contextlib.suppress(OSError):
                tmp_path.unlink()
            return False

    def _maybe_save(self, min_interval: float = 2.0) -> None:
        """Save to disk if enough time has passed since the last save."""
        now = time.time()
        if now - self._last_save >= min_interval:
            self.save_to_disk()

    # ------------------------------------------------------------------
    # PUBLIC API (existing logic preserved)
    # ------------------------------------------------------------------

    def get(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        formality: str | None = None,
        context_type: str | None = None,
        style_id: str | None = None,
        glossary: str = "",
    ) -> str | None:
        """
        Retrieve localized strings from memory if signature is fresh.
        Returns None if cache is missing or contents have expired past TTL boundary.
        """
        key = self._generate_key(
            text, source_lang, target_lang,
            formality, context_type, style_id, glossary,
        )

        with self._lock:
            if self.persist and key not in self.cache:
                # Another program may have translated the text.
                self._load_from_disk()

            if key in self.cache:
                cached_text, timestamp = self.cache[key]
                if time.time() - timestamp < self.ttl:
                    logger.debug(f"Cache hit: '{text[:50]}...'")
                    return cached_text

                # Evict stale entry
                del self.cache[key]
                self._dirty = True

        return None

    def set(
        self,
        text: str,
        translated: str | None,
        source_lang: str,
        target_lang: str,
        formality: str | None = None,
        context_type: str | None = None,
        style_id: str | None = None,
        glossary: str = "",
    ) -> None:
        """Commit a successful translation into the cache."""
        if translated is None:
            logger.debug(
                "CACHE SKIP: translation failed for text=%r source=%s target=%s",
                text,
                source_lang,
                target_lang,
            )
            return

        with self._lock:
            logger.debug(
                "CACHE SET: text=%r translated=%r source=%s target=%s",
                text,
                translated,
                source_lang,
                target_lang,
            )

            if len(self.cache) >= self.max_size:
                self._evict_stale_or_oldest()

            key = self._generate_key(
                text, source_lang, target_lang,
                formality, context_type, style_id, glossary,
            )
            self.cache[key] = (translated, time.time())
            self._dirty = True

            if self.persist:
                self._maybe_save()

    def _evict_stale_or_oldest(self) -> None:
        """Internal memory maintenance subroutine to free tracking indices."""
        now = time.time()
        stale_keys = [k for k, v in self.cache.items() if now - v[1] >= self.ttl]

        if stale_keys:
            for k in stale_keys:
                del self.cache[k]
            logger.debug(f"Evicted {len(stale_keys)} expired strings from cache memory footprint")
        else:
            oldest_key = min(self.cache, key=lambda k: self.cache[k][1])
            del self.cache[oldest_key]

    def clear(self) -> None:
        """Flush all structural references inside the local context map."""
        with self._lock:
            self.cache.clear()
            self._dirty = True

            if self.persist:
                with (
                    locked_folder(self.persist_path.parent),
                    contextlib.suppress(OSError),
                ):
                    self.persist_path.unlink()

        logger.info("Translation cache fully cleared")

    def size(self) -> int:
        """Return the current cumulative index assignment count."""
        with self._lock:
            return len(self.cache)

    def is_dirty(self) -> bool:
        """Return True if cache has changes not yet saved to disk."""
        return self._dirty

    # ------------------------------------------------------------------
    # CONTEXT MANAGER (new)
    # ------------------------------------------------------------------

    def __enter__(self) -> "Self":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Auto-save to disk on exit if persist is enabled and dirty."""
        if self.persist and self._dirty:
            self.save_to_disk()
