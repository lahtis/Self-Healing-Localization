"""
File: shl/engine/translation/providers/mymemory_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported MyMemory language pairs to avoid wasteful network API
    calls.

    This module performs no HTTP calls. It only tracks which pairs
    MyMemory has rejected at runtime.
"""

import logging
import time


logger = logging.getLogger(__name__)


class MyMemoryRegistry:
    """Runtime language pair support tracking and blacklisting for
    MyMemory.

    A pair is considered supported unless it is currently blacklisted
    by a prior runtime failure. The service itself knows its languages.
    """

    def __init__(self, cache_ttl: float = 86400.0):
        # Runtime blacklist:
        # (source, target) -> expiry timestamp
        self._unsupported_pairs_cache: dict[
            tuple[str, str], float
        ] = {}
        self.cache_ttl = cache_ttl

    def is_pair_supported(
        self,
        source_lang: str,
        target_lang: str,
    ) -> bool:
        """Check a pair against the runtime blacklist. Zero network
        overhead.
        """

        src = source_lang.lower().strip()
        tgt = target_lang.lower().strip()
        pair = (src, tgt)
        now = time.time()

        if pair in self._unsupported_pairs_cache:
            expiry = self._unsupported_pairs_cache[pair]

            if now < expiry:
                logger.debug(
                    "MyMemory pair %s is currently blacklisted.",
                    pair,
                )
                return False

            # TTL expired; allow the pair to be tested again.
            del self._unsupported_pairs_cache[pair]

        return True

    def mark_pair_unsupported(
        self,
        source_lang: str,
        target_lang: str,
    ) -> None:
        """Blacklist an unmappable language pair for the TTL duration."""
        pair = (
            source_lang.lower().strip(),
            target_lang.lower().strip(),
        )
        self._unsupported_pairs_cache[pair] = (
            time.time() + self.cache_ttl
        )

        logger.warning(
            "Blacklisted MyMemory language pair %s for %.1f seconds "
            "due to API error.",
            pair,
            self.cache_ttl,
        )

    def clear_blacklist(self) -> None:
        """Reset the runtime tracking cache."""
        self._unsupported_pairs_cache.clear()
