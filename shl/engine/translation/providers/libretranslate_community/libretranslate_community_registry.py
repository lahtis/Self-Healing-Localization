"""
File: shl/engine/translation/providers/libretranslate_community/libretranslate_community_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Manages LibreTranslate Community language validation and runtime
    learning for unsupported language pairs.

    Supported languages are loaded from the shared provider language
    cache. No network requests are performed by this registry.

    Runtime unsupported-pair blacklist TTL is controlled through the
    central SHL configuration.

    This module performs no HTTP calls. It only reads a local cache
    file and tracks rejected pairs at runtime.
"""

import json
import logging
from pathlib import Path

from ..pair_registry import PairRegistry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# PATHS
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[5]
LANGUAGE_CACHE_FILE = Path.home() / ".cache" / "shl" / "languages_cache.json"


class LibreTranslateCommunityRegistry(PairRegistry):
    """Language support validation and runtime pair blacklisting for
    LibreTranslate Community.

    Supported languages are loaded from the shared provider language
    cache. The registry never performs network requests.

    The runtime unsupported-pair blacklist prevents repeated API calls
    for language pairs that LibreTranslate Community has previously
    rejected.
    """

    service = "libretranslate_community"

    def __init__(self) -> None:
        super().__init__()

        # Load provider languages from the shared cache.
        self.supported_languages = self._load_supported_languages()

        logger.debug(
            "LibreTranslate Community registry loaded "
            "%d supported languages",
            len(self.supported_languages),
        )

    def _load_supported_languages(self) -> frozenset[str]:
        """Load LibreTranslate Community supported language codes from
        the shared provider language cache.

        Expected cache structure::

            {
                "providers": {
                    "libretranslate_community": ["en", "fi", "de", ...]
                }
            }

        Returns:
            frozenset[str]: Normalized language codes. Empty set on any
            read, parse, or structure error (fail-closed).
        """

        try:
            with LANGUAGE_CACHE_FILE.open(
                "r",
                encoding="utf-8",
            ) as file:
                data = json.load(file)

        except FileNotFoundError:
            logger.warning(
                "LibreTranslate Community language cache not found: %s",
                LANGUAGE_CACHE_FILE,
            )
            return frozenset()

        except json.JSONDecodeError:
            logger.warning(
                "LibreTranslate Community language cache contains "
                "invalid JSON: %s",
                LANGUAGE_CACHE_FILE,
            )
            return frozenset()

        except OSError as exc:
            logger.warning(
                "Unable to read LibreTranslate Community language "
                "cache: %s",
                exc,
            )
            return frozenset()

        providers = data.get("providers", {})

        if not isinstance(providers, dict):
            logger.warning(
                "Invalid provider section in language cache."
            )
            return frozenset()

        languages = providers.get(
            "libretranslate_community",
            [],
        )

        if not isinstance(languages, list):
            logger.warning(
                "Invalid LibreTranslate Community language cache "
                "structure."
            )
            return frozenset()

        return frozenset(
            code.strip().lower()
            for code in languages
            if isinstance(code, str) and code.strip()
        )

    def is_pair_supported(
        self,
        source_lang: str,
        target_lang: str,
    ) -> bool:
        """Check whether a LibreTranslate Community language pair is
        currently supported.

        First checks the runtime unsupported-pair blacklist. If the
        pair is not blacklisted, both language codes are checked
        against the provider language cache.

        Args:
            source_lang: Source language code.
            target_lang: Target language code.

        Returns:
            True if both languages are available and the pair is not
            currently blacklisted.
        """

        if not super().is_pair_supported(source_lang, target_lang):
            return False

        src, tgt = self._pair(source_lang, target_lang)

        # Check the provider language cache.
        return (
            src in self.supported_languages
            and tgt in self.supported_languages
        )
