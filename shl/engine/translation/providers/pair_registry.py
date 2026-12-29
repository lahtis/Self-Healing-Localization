"""
File: shl/engine/translation/providers/pair_registry.py
License: MIT
Description:
    Remembers which language pairs a service has refused, so that the
    service is not asked for them again and again.

    A pair is avoided for the time in the "ttl" section of
    shl-config.json. After that the service is asked again. The pairs are
    kept in memory only.

    This module performs no HTTP calls.
"""

import logging
import time

from shl.config import get_ttl

logger = logging.getLogger(__name__)


class PairRegistry:
    """The language pairs that one service has refused."""

    # Name of the service in the "ttl" section
    service: str

    def __init__(self, cache_ttl: float | None = None):
        """Without cache_ttl the time comes from shl-config.json."""
        self.cache_ttl = cache_ttl

        # (source, target) -> time when the service may be asked again
        self._unsupported_pairs_cache: dict[tuple[str, str], float] = {}

    @staticmethod
    def _pair(source_lang: str, target_lang: str) -> tuple[str, str]:
        return source_lang.strip().lower(), target_lang.strip().lower()

    def is_pair_supported(self, source_lang: str, target_lang: str) -> bool:
        """Return False if the service has refused the pair recently."""
        pair = self._pair(source_lang, target_lang)

        if time.time() < self._unsupported_pairs_cache.get(pair, 0.0):
            logger.debug("%s: pair %s is avoided", self.service, pair)
            return False

        self._unsupported_pairs_cache.pop(pair, None)
        return True

    def mark_pair_unsupported(self, source_lang: str, target_lang: str) -> None:
        """Avoid the pair from now on.

        A pair that is already avoided keeps its time. Otherwise the time
        would start again at every attempt and never end.
        """
        if not self.is_pair_supported(source_lang, target_lang):
            return

        # Read here, because the file may change while SHL is running.
        ttl = get_ttl(self.service) if self.cache_ttl is None else self.cache_ttl
        pair = self._pair(source_lang, target_lang)
        self._unsupported_pairs_cache[pair] = time.time() + ttl

        logger.warning(
            "%s refused the language pair %s; it is avoided for %.0f seconds",
            self.service,
            pair,
            ttl,
        )

    def clear_blacklist(self) -> None:
        """Forget all refused pairs."""
        self._unsupported_pairs_cache.clear()
