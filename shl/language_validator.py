"""
File: shl/language_validator.py
Author: Tuomas Lähteenmäki
Version: 0.2.12
License: MIT
Description:
    Optional language validation using GLFM (Global Language Family Mapper).
    Provides language code validation, BCP-47 tags, and fallback chains.

    Two modes:
    1. GLFM Lite (default): Uses languages_top20.json.gz (~428 KB)
       - Fallback: 20 nearest related languages
    2. Full GLFM: Uses unified_languages.json.gz (~51.6 MB)
       - Fallback: All 7,900+ related languages

    The full GLFM database can be enabled via configuration.
"""

import logging
import os
from pathlib import Path
from typing import Optional, Dict, Any, List

from shl.utils.defaults import DEFAULT_LANGUAGE
from shl.utils.lang_utils import (
    base_language as extract_base_language,
    normalize_full_tag,
    parse_bcp47,
    split_tag,
)

from shl.utils.glfm_load_database import load_language_data
from shl.utils.glfm_scripts import get_region_script

logger = logging.getLogger(__name__)


class LanguageValidator:
    """Validates language codes against GLFM database (optional)."""

    def __init__(
        self,
        glfm_path: Optional[str] = None,
        base_language: str = DEFAULT_LANGUAGE,
        use_lite: bool = True,
    ):
        """
        Initialize language validator.

        Args:
            glfm_path: Custom path to GLFM database (if None, uses default)
            base_language: Default fallback language
            use_lite: Use GLFM Lite (~428 KB) instead of full GLFM (~51.6 MB)
        """
        self.base_language = base_language
        self._loaded = False
        self.languages: Dict[str, Any] = {}
        self._use_lite = use_lite
        self._glfm_path = glfm_path

        # Lite: 20 nearest, Full: all (None = all)
        self._max_nearest = 20 if use_lite else None

        # O(1) lookup index ISO 639-1 -> language ID
        self._iso1_index: Dict[str, str] = {}

        # Results of _find_language() in the database they came from
        self._found: Dict[str, Optional[Dict[str, Any]]] = {}
        self._found_in: Optional[Dict[str, Any]] = None

        # Load GLFM
        self._load_glfm()

    def _load_glfm(self) -> None:
        """Load GLFM database from gzipped JSON."""
        try:
            from shl.utils.glfm_load_database import load_language_data

            # Determine which database to load
            if self._glfm_path:
                # Custom path (could be full or lite)
                db_path = Path(self._glfm_path)
            elif self._use_lite:
                # Default: GLFM Lite
                db_path = Path(__file__).resolve().parent / "data" / "languages_top20.json.gz"
            else:
                # Full GLFM (if available)
                db_path = Path(__file__).resolve().parent / "data" / "unified_languages.json.gz"

            self.languages = load_language_data(db_path)
            self._loaded = True

            # Build O(1) lookup index
            self._build_iso1_index()

            mode = 'Lite' if self._use_lite else 'Full'
            nearest = self._max_nearest if self._max_nearest is not None else 'all'
            logger.debug(
                f"GLFM loaded: {len(self.languages)} languages "
                f"(mode: {mode}, nearest: {nearest})"
            )

        except FileNotFoundError as e:
            if not self._use_lite:
                logger.warning(f"Full GLFM not found, falling back to Lite mode: {e}")
                # Try Lite as fallback
                self._use_lite = True
                self._max_nearest = 20
                self._load_glfm()
            else:
                logger.debug(f"GLFM Lite not found, validation disabled: {e}")
                self.languages = {}
                self._loaded = False
        except Exception as e:
            logger.warning(f"Failed to load GLFM: {e}")
            self.languages = {}
            self._loaded = False

    def _build_iso1_index(self) -> None:
        """Build ISO 639-1 index for O(1) lookups.

        When multiple GLFM records share the same ISO 639-1 code,
        prefer the record whose BCP-47 language subtag matches the
        ISO 639-1 code. This selects the canonical language record
        instead of an individual language variant.
        """
        self._iso1_index = {}

        for lang_id, info in self.languages.items():
            if not isinstance(info, dict):
                continue

            iso1 = info.get("iso639_1", "")
            if not isinstance(iso1, str):
                continue

            iso1 = iso1.strip().lower()

            if not iso1:
                continue

            current_id = self._iso1_index.get(iso1)

            if current_id is None:
                self._iso1_index[iso1] = lang_id
                continue

            current_info = self.languages.get(current_id, {})
            current_bcp47 = current_info.get("bcp47", "")

            if not isinstance(current_bcp47, str):
                current_bcp47 = ""

            current_base = current_bcp47.split("-", 1)[0].lower()

            bcp47 = info.get("bcp47", "")
            if not isinstance(bcp47, str):
                bcp47 = ""

            candidate_base = bcp47.split("-", 1)[0].lower()

            # Prefer the record whose BCP-47 language subtag is the
            # same as the ISO 639-1 identifier.
            if candidate_base == iso1 and current_base != iso1:
                self._iso1_index[iso1] = lang_id

        logger.debug(
            "Built ISO 639-1 index: %d entries",
            len(self._iso1_index),
        )

    @property
    def is_loaded(self) -> bool:
        """Check if GLFM database is loaded and contains data."""
        return self._loaded and len(self.languages) > 0

    @property
    def is_lite(self) -> bool:
        """Check if using GLFM Lite mode."""
        return self._use_lite

    @property
    def max_nearest(self) -> Optional[int]:
        """Maximum number of nearest languages in fallback chain."""
        return self._max_nearest

    def _find_language(self, lang_code: str) -> Optional[Dict[str, Any]]:
        """
        Find a language in GLFM, and remember the result.

        The search goes through the whole database, and the same few
        languages are looked up for every UI text.
        """
        if not isinstance(lang_code, str):
            return None

        if self._found_in is not self.languages:
            self._found_in = self.languages
            self._found = {}

        if lang_code not in self._found:
            self._found[lang_code] = self._search_language(lang_code)

        return self._found[lang_code]

    def _search_language(self, lang_code: str) -> Optional[Dict[str, Any]]:
        """
        Find a language in GLFM by language ID, ISO 639 codes, BCP-47 tag,
        or language name.

        The GLFM database is the authoritative source for language
        identification. No language-specific synonym tables are used.
        """
        if not self.is_loaded or not lang_code or not isinstance(lang_code, str):
            return None

        value = lang_code.strip()

        if not value:
            return None

        # Normalize separators and case for identifier comparison.
        normalized = value.replace("_", "-").lower()

        # Do not interpret ISO 639-1 or ISO 639-3 identifiers
        # as language names. GLFM may contain short language
        # names such as "En", which can collide with "en".
        is_language_identifier = (
            normalized in self._iso1_index
            or normalized in self.languages
            or any(
                isinstance(info, dict)
                and isinstance(info.get("iso639_3"), str)
                and info.get("iso639_3", "").lower() == normalized
                for info in self.languages.values()
            )
        )

        # ------------------------------------------------------------------
        # 1. Language name lookup
        #
        # Check names before parsing the value as a language code.
        # This prevents language names such as "Finnish" from being
        # interpreted as language identifiers by extract_base_language().
        # ------------------------------------------------------------------
        if not is_language_identifier:
            name_lower = value.casefold()

            for info in self.languages.values():
                if not isinstance(info, dict):
                    continue

                name = info.get("name", "")
                official_name = info.get("official_name", "")

                if isinstance(name, str) and name.casefold() == name_lower:
                    return info

                if (
                    isinstance(official_name, str)
                    and official_name.casefold() == name_lower
                ):
                    return info

        # ------------------------------------------------------------------
        # 2. Direct GLFM language ID lookup
        # ------------------------------------------------------------------
        info = self.languages.get(normalized)
        if isinstance(info, dict):
            return info

        for lang_id, info in self.languages.items():
            if not isinstance(info, dict):
                continue

            if str(lang_id).lower() == normalized:
                return info

        # ------------------------------------------------------------------
        # 3. ISO 639-1 lookup
        #
        # Only attempt this when the value is a real ISO 639-1 code
        # or a valid BCP-47 tag whose base language is ISO 639-1.
        # extract_base_language() falls back to its default when the
        # input is not valid BCP-47 (e.g. the name "Kven"), and that
        # default must never be used as a language lookup key.
        # ------------------------------------------------------------------
        if "-" not in normalized and normalized in self._iso1_index:
            lang_id = self._iso1_index[normalized]
            return self.languages.get(lang_id)

        base = extract_base_language(value, default="")
        base_lower = base.lower() if base else ""

        # Only accept the extracted base if it is a real ISO 639-1
        # identifier. This prevents unknown names from falling back
        # to the default language.
        if base_lower and len(base_lower) == 2 and base_lower in self._iso1_index:
            lang_id = self._iso1_index[base_lower]
            return self.languages.get(lang_id)

        # ------------------------------------------------------------------
        # 4. ISO 639-3 lookup
        # ------------------------------------------------------------------
        if base_lower and len(base_lower) == 3:
            for info in self.languages.values():
                if not isinstance(info, dict):
                    continue

                iso639_3 = info.get("iso639_3", "")

                if (
                    isinstance(iso639_3, str)
                    and iso639_3.lower() == base_lower
                ):
                    return info

        # ------------------------------------------------------------------
        # 5. Full BCP-47 lookup
        #
        # normalize_full_tag() also has a default, so guard against
        # using it when the input is not a valid BCP-47 tag.
        # ------------------------------------------------------------------
        full_tag = normalize_full_tag(value, default="")

        if full_tag and full_tag.lower() == full_tag.lower():
            full_tag_lower = full_tag.lower()

            for lang_id, info in self.languages.items():
                if not isinstance(info, dict):
                    continue

                bcp47 = info.get("bcp47", "")

                if (
                    isinstance(bcp47, str)
                    and bcp47.lower() == full_tag_lower
                ):
                    return info

                # Also allow the GLFM language ID itself to contain
                # a BCP-47-style tag.
                if (
                    isinstance(lang_id, str)
                    and lang_id.lower() == full_tag_lower
                ):
                    return info

        return None

    def is_valid(self, lang_code: str, strict: bool = False) -> bool:
        """
        Check if language code exists in GLFM.

        Args:
            lang_code: Language code to validate
            strict: If True, return False when GLFM is not loaded.
                    If False (default), pass-through (assume valid).

        Returns:
            True if found in GLFM or (not strict and GLFM not loaded)
            False if lang_code is empty, None, or (strict and GLFM not loaded)
        """
        if not lang_code or not isinstance(lang_code, str):
            return False

        if not self.is_loaded:
            return not strict

        return self._find_language(lang_code) is not None

    def get_bcp47(self, lang_code: str) -> Optional[str]:
        """Get BCP-47 tag for a language code."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info and info.get('bcp47'):
            return info['bcp47']

        return normalize_full_tag(lang_code)

    def get_fallback(self, lang_code: str) -> Optional[str]:
        """
        Get fallback language from GLFM.

        A fallback in another script than lang_code is not returned.
        """
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if not info:
            return None

        fallback = info.get('fallback', '')
        if not fallback or fallback == lang_code:
            return None

        script = self.get_script(lang_code)

        if script and script != self.get_script(fallback):
            return None

        # If fallback is already ISO 639-1, return it directly
        if len(fallback) == 2:
            return fallback

        # Try to resolve fallback to ISO 639-1
        if fallback in self.languages:
            fb_info = self.languages[fallback]
            fb_iso1 = fb_info.get('iso639_1', '')
            if fb_iso1:
                return fb_iso1

        return fallback

    def get_script(self, lang_code: str) -> Optional[str]:
        """
        Get the script of a language tag, or None when it is unknown.

        The script is in the tag, or GLFM tells it: "zh-TW" is "Hant",
        and a tag without a region has the default script.
        """
        info = self.get_language_info(lang_code)
        if not info:
            return None

        _, script, region = parse_bcp47(lang_code)
        if script:
            return script.title()

        default_script = info.get('default_script') or None
        if not region or region.upper() == info.get('default_region'):
            return default_script

        codes = [info.get('iso639_1'), info.get('iso639_3')]
        return get_region_script(filter(None, codes), region, default_script)

    def get_language_info(self, lang_code: str) -> Optional[Dict[str, Any]]:
        """Get full language information from GLFM."""
        if not lang_code or not isinstance(lang_code, str):
            return None
        return self._find_language(lang_code)

    def get_name(self, lang_code: str) -> Optional[str]:
        """Get language name from GLFM."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            return info.get('name')

        if self.is_loaded:
            return None

        parts = split_tag(lang_code)
        if parts.get("language"):
            return f"Language: {parts['language']}"
        return None

    def get_region(self, lang_code: str) -> Optional[str]:
        """
        Get region from language code.

        Note: This is a convenience wrapper around parse_bcp47.
        For more detailed region data, use get_language_info().
        """
        _, _, region = parse_bcp47(lang_code)
        return region

    def get_written_scripts(self, lang_code: str) -> Optional[List[str]]:
        """Get scripts used to write this language."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            return info.get('written_scripts', [])
        return None

    def get_default_script(self, lang_code: str) -> Optional[str]:
        """Get default script for a language."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            return info.get('default_script')
        return None

    def get_family(self, lang_code: str) -> Optional[str]:
        """Get language family."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            return info.get('family') or None
        return None

    def _language_group(self, info: Dict[str, Any]) -> str:
        """
        Return the ISO 639-5 group of a language, or its family.

        Macrolanguages such as Estonian (est) have neither in GLFM, so
        they get the group of their nearest language that has one.
        """
        relatives = (
            self.languages.get(nearest.get('lang')) or {}
            for nearest in info.get('nearest_languages') or []
        )

        for record in (info, *relatives):
            group = record.get('iso639_5') or record.get('family')
            if group:
                return group

        return ''

    def get_nearest_languages(
        self,
        lang_code: str,
        base_language: Optional[str] = None,
    ) -> List[str]:
        """
        Get the nearest languages whose texts can stand in for a language.

        GLFM distances compare grammar, so an unrelated language can rank
        high: Macedonian is among the 20 nearest to Finnish. Only
        languages of the same language group that are written in the
        script of lang_code are returned.

        Args:
            lang_code: Language to find neighbors for
            base_language: If given, only languages nearer than this one
                        are returned, and none for the language itself

        Returns:
            List of GLFM language codes (ISO 639-3), nearest first
        """
        info = self.get_language_info(lang_code)
        if not info:
            return []

        base_info = (
            self.get_language_info(base_language) if base_language else None
        )
        base_id = base_info.get('iso639_3') if base_info else None

        if base_id and base_id == info.get('iso639_3'):
            return []

        group = self._language_group(info)
        script = self.get_script(lang_code) or info.get('default_script')
        languages: List[str] = []

        for nearest in (info.get('nearest_languages') or [])[:self._max_nearest]:
            lang = nearest.get('lang')

            if base_id and lang == base_id:
                break

            candidate = self.languages.get(lang)

            if (
                candidate
                and group
                and self._language_group(candidate) == group
                and candidate.get('default_script') == script
            ):
                languages.append(lang)

        return languages

    def get_fallback_chain(
        self,
        lang_code: str,
        base_language: Optional[str] = None,
        max_nearest: Optional[int] = None,
    ) -> List[str]:
        """
        Get complete fallback chain for a language.

        Order:
        1. Full normalized tag (e.g., 'zh-TW')
        2. Base language (e.g., 'zh')
        3. GLFM fallback (if defined)
        4. Nearest languages (max_nearest: 20 for Lite, all for Full)
        5. ISO 639-5 family (if available)
        6. User's base_language (from SHL)
        7. English (absolute last resort)

        Args:
            lang_code: Language to find fallback for
            base_language: SHL's base language (developer-defined)
            max_nearest: Number of nearest languages to include
                        (None = use default: 20 for Lite, all for Full)

        Returns:
            List of language codes from most specific to most general
        """
        if not lang_code or not isinstance(lang_code, str):
            return [base_language or self.base_language or DEFAULT_LANGUAGE]

        chain = []
        seen = set()

        # 1. Full normalized tag first
        full_tag = normalize_full_tag(lang_code)
        if full_tag and full_tag not in seen:
            chain.append(full_tag)
            seen.add(full_tag)

        # 2. Base language (e.g., 'zh-TW' -> 'zh')
        base_tag = extract_base_language(lang_code)
        if base_tag and base_tag not in seen:
            chain.append(base_tag)
            seen.add(base_tag)

        info = self.get_language_info(lang_code)

        # 3. GLFM fallback
        if info:
            fallback = info.get('fallback', '')
            if fallback and fallback not in seen:
                chain.append(fallback)
                seen.add(fallback)

        # 4. Nearest languages
        # Lite: max 20, Full: all (None = all)
        limit = max_nearest if max_nearest is not None else self._max_nearest
        if info and 'nearest_languages' in info:
            nearest_langs = info['nearest_languages']
            if limit is not None:
                nearest_langs = nearest_langs[:limit]

            for nearest in nearest_langs:
                lang = nearest.get('lang')
                if lang and lang not in seen:
                    chain.append(lang)
                    seen.add(lang)

        # 5. ISO 639-5 family
        if info and info.get('iso639_5'):
            family = info['iso639_5']
            if family and family not in seen:
                chain.append(family)
                seen.add(family)

        # 6. Developer's base_language
        fallback_lang = base_language or self.base_language
        if fallback_lang:
            fallback_base = extract_base_language(fallback_lang)
            if fallback_base and fallback_base not in seen:
                chain.append(fallback_base)
                seen.add(fallback_base)

        # 7. The library's own base language (absolute last resort)
        if DEFAULT_LANGUAGE not in seen:
            chain.append(DEFAULT_LANGUAGE)

        return chain

    def get_best_available_fallback(
        self,
        lang_code: str,
        available_languages: List[str],
        base_language: Optional[str] = None
    ) -> Optional[str]:
        """
        Find the best available fallback language from a list of supported languages.

        Args:
            lang_code: Current language
            available_languages: List of languages supported by the provider/app
            base_language: SHL's base language

        Returns:
            Best matching language code or None
        """
        chain = self.get_fallback_chain(lang_code, base_language)

        for candidate in chain:
            if candidate in available_languages:
                return candidate

        # Last resort: any available language
        return available_languages[0] if available_languages else None
