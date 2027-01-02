"""
File: shl/language_validator.py
Author: Tuomas Lähteenmäki
Version: 0.2.12
License: MIT
Description:
    Optional language validation using GLFM (Global Language Family Mapper).
    Provides language code validation, BCP-47 tags, and fallback chains.

    The language data is GLFM Lite, which comes with SHL and has the
    related languages of each language.
"""

import logging
import threading
import unicodedata
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

from shl.date_format import LENGTHS, FormatRule, format_pattern, has_words
from shl.plural_rules import KINDS, PluralRuleError, choose_form
from shl.utils.defaults import DEFAULT_LANGUAGE
from shl.utils.lang_utils import base_language as extract_base_language
from shl.utils.lang_utils import (
    normalize_full_tag,
    parse_bcp47,
    split_tag,
)

logger = logging.getLogger(__name__)


def _simplify(text: str) -> str:
    """Return a name without accents, punctuation and upper case letters."""
    letters = "".join(
        letter if letter.isalnum() else " "
        for letter in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(letter)
    )
    return " ".join(letters.casefold().split())


class LanguageValidator:
    """Reads the languages of the GLFM database.

    A language can be given as an ISO 639-1, ISO 639-3 or BCP 47 code.

    Args:
        glfm_path: Another GLFM database file. By default the one that GLFM
            has saved for the user, or the one that comes with SHL.
        base_language: Language that is the last one in the fallback chain.
    """

    def __init__(
        self,
        glfm_path: str | None = None,
        base_language: str = DEFAULT_LANGUAGE,
    ):
        """
        Initialize language validator.

        Args:
            glfm_path: Custom path to GLFM database (if None, uses default)
            base_language: Default fallback language
        """
        self.base_language = base_language
        self._loaded = False
        self.languages: dict[str, Any] = {}
        self._glfm_path = glfm_path

        # O(1) lookup index ISO 639-1 -> language ID
        self._iso1_index: dict[str, str] = {}

        # Results of _find_language() in the database they came from
        self._found: dict[str, dict[str, Any] | None] = {}
        self._found_in: dict[str, Any] | None = None

        # Threads must not search while reload() replaces the data.
        self._lock = threading.RLock()

        # Load GLFM
        self._load_glfm()

    def _load_glfm(self) -> None:
        """Load GLFM database from gzipped JSON."""
        try:
            from shl.utils.glfm_load_database import load_language_data

            # None loads the database of the user, or the one of SHL.
            self.languages = load_language_data(
                Path(self._glfm_path) if self._glfm_path else None
            )
            self._loaded = True

            # Build O(1) lookup index
            self._build_iso1_index()

            logger.debug(f"GLFM loaded: {len(self.languages)} languages")

        except FileNotFoundError as e:
            logger.debug(f"GLFM not found, validation disabled: {e}")
            self.languages = {}
            self._loaded = False
        except Exception as e:
            logger.warning(f"Failed to load GLFM: {e}")
            self.languages = {}
            self._loaded = False

    def reload(self) -> bool:
        """Read the database file again.

        Without glfm_path the file is also chosen again, so the data that
        GLFM has downloaded after the start is found.

        Returns False and keeps the data in use if the file cannot be read.
        """
        from shl.utils.glfm_load_database import clear_glfm_cache

        # Without this the loader returns the data it read the last time.
        clear_glfm_cache(Path(self._glfm_path) if self._glfm_path else None)
        new = LanguageValidator(self._glfm_path, self.base_language)

        if not new._loaded:
            logger.warning("GLFM was not reloaded, the old data is kept")
            return False

        with self._lock:
            self.languages = new.languages
            self._iso1_index = new._iso1_index
            self._found = {}
            self._found_in = None
            self._loaded = True

        return True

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

    def _find_language(self, lang_code: str) -> dict[str, Any] | None:
        """
        Find a language in GLFM, and remember the result.

        The search goes through the whole database, and the same few
        languages are looked up for every UI text.
        """
        if not isinstance(lang_code, str):
            return None

        with self._lock:
            if self._found_in is not self.languages:
                self._found_in = self.languages
                self._found = {}

            if lang_code not in self._found:
                self._found[lang_code] = self._search_language(lang_code)

            return self._found[lang_code]

    def _search_language(self, lang_code: str) -> dict[str, Any] | None:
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

    def search(self, text: str) -> list[dict[str, Any]]:
        """Find languages by a code, or by the words of the English name.

        "sami" finds Northern Sami and Inari Sami. The start of a word is
        enough. The languages with exactly this code or name are first, and
        the others are in the order of their names.

        Args:
            text: The code or the words. Upper case letters and accents do not
                matter.

        Returns:
            The GLFM records of the languages.
        """
        words = _simplify(text)
        found = []

        for info in self.languages.values():
            name = _simplify(info.get("name") or "")
            codes = {
                _simplify(info.get(field) or "")
                for field in ("id", "iso639_1", "iso639_3", "bcp47")
            }

            if words and (words in codes or f" {words}" in f" {name}"):
                found.append((words != name and words not in codes, name, info))

        return [info for *_, info in sorted(found, key=lambda row: row[:2])]

    def is_valid(self, lang_code: str, strict: bool = False) -> bool:
        """Return True when GLFM has the language.

        If the database could not be read, every language is accepted, or none
        with strict.
        """
        if not lang_code or not isinstance(lang_code, str):
            return False

        if not self.is_loaded:
            return not strict

        return self._find_language(lang_code) is not None

    def get_bcp47(self, lang_code: str) -> str | None:
        """Get BCP-47 tag for a language code."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info and info.get('bcp47'):
            return str(info['bcp47'])

        return normalize_full_tag(lang_code)

    def get_fallback(self, lang_code: str) -> str | None:
        """
        Get fallback language from GLFM.

        A fallback in another script than the one in lang_code is not
        returned.
        """
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if not info:
            return None

        fallback: str = info.get('fallback', '')
        if not fallback or fallback == lang_code:
            return None

        _, script, _ = parse_bcp47(lang_code)
        fallback_info = self._find_language(fallback) or {}

        if script and script != (
            fallback_info.get('default_script') or ''
        ).lower():
            return None

        # If fallback is already ISO 639-1, return it directly
        if len(fallback) == 2:
            return fallback

        # Try to resolve fallback to ISO 639-1
        if fallback in self.languages:
            fb_info = self.languages[fallback]
            fb_iso1: str = fb_info.get('iso639_1', '')
            if fb_iso1:
                return fb_iso1

        return fallback

    def get_language_info(self, lang_code: str) -> dict[str, Any] | None:
        """Get full language information from GLFM."""
        if not lang_code or not isinstance(lang_code, str):
            return None
        return self._find_language(lang_code)

    def get_name(self, lang_code: str) -> str | None:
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

    def get_region(self, lang_code: str) -> str | None:
        """
        Get region from language code.

        Note: This is a convenience wrapper around parse_bcp47.
        For more detailed region data, use get_language_info().
        """
        _, _, region = parse_bcp47(lang_code)
        return region

    def get_written_scripts(self, lang_code: str) -> list[str] | None:
        """Get scripts used to write this language."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            scripts: list[str] = info.get('written_scripts', [])
            return scripts
        return None

    def get_default_script(self, lang_code: str) -> str | None:
        """Get default script for a language."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            script: str | None = info.get('default_script')
            return script
        return None

    def get_direction(self, lang_code: str) -> str | None:
        """
        Get the writing direction of a language, "ltr" or "rtl".

        The script decides it. It is the default script of the language,
        unless lang_code has another one, such as in "az-Arab". None
        means that GLFM does not know the direction.
        """
        info = self.get_language_info(lang_code)
        if not info:
            return None

        _, tag_script, _ = parse_bcp47(lang_code)
        if not tag_script:
            return info.get('text_direction') or None

        script = tag_script.title()

        # The direction of a script is the same in every language, so
        # another language can tell it if this one does not have the script.
        for language in (info, *self.languages.values()):
            properties = language.get('script_properties') or {}
            direction: str = (properties.get(script) or {}).get('direction', '')
            if direction:
                return direction

        return None

    def get_native_name(self, lang_code: str) -> str | None:
        """Get the name of a language in the language itself, such as "suomi"."""
        info = self.get_language_info(lang_code) or {}
        return info.get('native_name') or None

    def get_scripts(self, lang_code: str) -> list[str]:
        """Get the scripts of a language as ISO 15924 codes, the default first."""
        info = self.get_language_info(lang_code) or {}
        return list(info.get('written_scripts') or [])

    def get_script_properties(self, lang_code: str) -> dict[str, Any]:
        """
        Get the properties of the script of a language.

        They are direction, has_case, needs_ime and breaks_between_letters.
        The script is the default one, unless lang_code has another.
        """
        info = self.get_language_info(lang_code) or {}
        _, tag_script, _ = parse_bcp47(lang_code)
        script = tag_script.title() if tag_script else info.get('default_script')
        return dict((info.get('script_properties') or {}).get(script) or {})

    def get_alphabet(self, lang_code: str) -> dict[str, list[str]]:
        """
        Get the letters of a language.

        "letters" are needed to write the language, "other_letters" are in
        foreign words and names, and "index_letters" are the headings of an
        alphabetical list. It is empty if GLFM does not know the letters.
        """
        alphabet = self._get_locale_data(lang_code, 'alphabets', 'alphabet_locale')
        return {name: (text or '').split() for name, text in alphabet.items()}

    def get_quotation_marks(self, lang_code: str) -> dict[str, str]:
        """
        Get the quotation marks: start, end, inner_start and inner_end.

        The inner ones are for a quotation inside another one. It is empty if
        GLFM does not know them.
        """
        marks = self._get_locale_data(lang_code, 'punctuation', 'punctuation_locale')
        return dict(marks.get('quotation_marks') or {})

    def get_punctuation_marks(self, lang_code: str) -> list[str]:
        """Get the punctuation marks that are usual in a language."""
        marks = self._get_locale_data(lang_code, 'punctuation', 'punctuation_locale')
        return (marks.get('punctuation_marks') or '').split()

    def get_date_formats(self, lang_code: str) -> dict[str, str]:
        """
        Get the date patterns of a language: full, long, medium and short.

        They are patterns of CLDR, such as "d.M.y", and not of strftime(). A
        region in lang_code matters: "en-GB" and "en" are different.
        """
        formats = self._get_locale_data(lang_code, 'region_formats', 'date_locale')
        return dict(formats.get('date_formats') or {})

    def get_time_formats(self, lang_code: str) -> dict[str, str]:
        """Get the time patterns of a language, like get_date_formats()."""
        formats = self._get_locale_data(lang_code, 'region_formats', 'date_locale')
        return dict(formats.get('time_formats') or {})

    def format_date(
        self, value: date, lang_code: str, length: str = 'short'
    ) -> str | None:
        """
        Write a date as it is written in a language, such as "31.12.2026".

        A region in lang_code matters. The short form has only numbers in every
        language. If GLFM does not know the form, it is that of the main language
        of the region. None means that it is not known either, or that the form
        needs a word, such as the name of a month, which GLFM does not have.

        Args:
            value: The date.
            lang_code: The language, with or without a script and a region.
            length: "full", "long", "medium" or "short".
        """
        return self._format(value, lang_code, length, 'date')

    def format_time(
        self, value: time | datetime, lang_code: str, length: str = 'short'
    ) -> str | None:
        """
        Write a time as it is written in a language, such as "14.05".

        If GLFM does not know the form, it is that of the main language of the
        region. None means that it is not known either, or that the form needs a
        word that GLFM does not have, such as AM and PM of the 12-hour clock.

        Args:
            value: The time.
            lang_code: The language, with or without a script and a region.
            length: "full", "long", "medium" or "short".
        """
        return self._format(value, lang_code, length, 'time')

    def get_date_rule(
        self, lang_code: str, length: str = 'short'
    ) -> FormatRule | None:
        """
        Get the rule for writing a date, for a program that writes it itself.

        It is the rule that format_date() uses. Its is_borrowed tells that it is
        the one of the main language of the region. It can have the place of a
        word, such as MMMM for the name of the month. None means that no rule
        is known.

        Args:
            lang_code: The language, with or without a script and a region.
            length: "full", "long", "medium" or "short".
        """
        return self._find_rule(lang_code, length, 'date')

    def get_time_rule(
        self, lang_code: str, length: str = 'short'
    ) -> FormatRule | None:
        """Get the rule for writing a time, like get_date_rule()."""
        return self._find_rule(lang_code, length, 'time')

    def _format(
        self, value: date | time, lang_code: str, length: str, kind: str
    ) -> str | None:
        rule = self._find_rule(lang_code, length, kind)

        # The form can have other numbers than 0 to 9, such as Roman ones.
        if rule is None or rule.numbers:
            return None

        return format_pattern(rule.pattern, value)

    def _find_rule(self, lang_code: str, length: str, kind: str) -> FormatRule | None:
        """Return the rule of the language, or of the main language of its region."""
        if length not in LENGTHS:
            raise ValueError(f"length must be one of {', '.join(LENGTHS)}")

        info = self.get_language_info(lang_code)

        if info is None:
            return None

        own = self._read_rule(lang_code, info['id'], length, kind)

        if own:
            return own

        region, language = self._find_region(lang_code, info)

        if not language or language == info['id']:
            return None

        rule = self._read_rule(f'{language}-{region}', language, length, kind)

        # The words of another language do not belong to the text.
        if rule is None or has_words(rule.pattern):
            return None

        return replace(rule, is_borrowed=True)

    def _read_rule(
        self, lang_code: str, language: str, length: str, kind: str
    ) -> FormatRule | None:
        formats = self._get_locale_data(lang_code, 'region_formats', 'date_locale')
        pattern = (formats.get(f'{kind}_formats') or {}).get(length)

        if not pattern:
            return None

        numbers = (formats.get(f'{kind}_numbers') or {}).get(length) or ''
        return FormatRule(pattern, language, numbers=numbers)

    def _find_region(
        self, lang_code: str, info: dict[str, Any]
    ) -> tuple[str, str | None]:
        """Return the region of a language code, and the main language of it."""
        default_region = info.get('default_region') or ''
        _, _, tag_region = parse_bcp47(lang_code)
        region = (tag_region or default_region).upper()

        if region == default_region:
            return region, info.get('region_language')

        # Every region has one main language in GLFM.
        for other in self.languages.values():
            if region and other.get('default_region') == region:
                return region, other.get('region_language')

        return region, None

    def get_plural_rules(self, lang_code: str) -> dict[str, dict[str, str]]:
        """
        Get the plural rules of CLDR.

        "cardinal" is for amounts and "ordinal" for the order. Each has the
        rules by the form, such as "one" and "other".
        """
        rules = self._get_locale_data(lang_code, 'plural_rules', 'plural_locale')

        if not rules:
            # The rules are about the language, so another script has the same.
            info = self.get_language_info(lang_code) or {}
            locale = info.get('plural_locale') or ''
            rules = (info.get('plural_rules') or {}).get(locale) or {}

        return {name: dict(forms or {}) for name, forms in rules.items()}

    def get_plural_form(
        self, number: int | str | Decimal, lang_code: str, kind: str = 'cardinal'
    ) -> str | None:
        """
        Choose the plural form that goes with a number in a language.

        It is "zero", "one", "two", "few", "many" or "other". The names are
        those of CLDR: "one" can be used also for 21, as in Russian. None means
        that GLFM does not know the rules. They are not borrowed from another
        language.

        Args:
            number: The number as it is shown. Give decimals as text, because
                "1" and "1.0" can have different forms.
            lang_code: The language.
            kind: "cardinal" for an amount (2 days), or "ordinal" for the order
                (the 2nd day).

        Raises:
            TypeError: The number is a float.
            ValueError: The text is not a number, or the kind is unknown.
        """
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")

        rules = self.get_plural_rules(lang_code).get(kind)

        if not rules:
            return None

        try:
            return choose_form(rules, number)
        except PluralRuleError as error:
            logger.warning("The plural form of %s is not known: %s", lang_code, error)
            return None

    def get_region_language(self, lang_code: str) -> str | None:
        """Get the main language of the region, which is usually not a relative."""
        info = self.get_language_info(lang_code) or {}
        return info.get('region_language') or None

    def _get_locale_data(
        self, lang_code: str, field: str, locale_field: str
    ) -> dict[str, Any]:
        """
        Return the data of the locale that is the nearest to a language code.

        The order is that of the GLFM guide: script and region, region,
        script, and then the default locale.

        Args:
            lang_code: The language, with or without a script and a region.
            field: The field that has the data by the locale.
            locale_field: The field that tells the default locale.
        """
        info = self.get_language_info(lang_code) or {}
        values = info.get(field) or {}

        if not values:
            return {}

        default = info.get(locale_field) or ''
        language = next(iter(values)).split('-')[0]
        _, tag_script, tag_region = parse_bcp47(lang_code)
        region = (tag_region or '').upper()
        script = (tag_script or info.get('default_script') or '').title()
        # A locale without a script has the one that is the most usual in CLDR.
        # It is the script of the language only if the default locale has none.
        is_usual = script == info.get('default_script') and not split_tag(default)['script']
        locales = [f'{language}-{script}-{region}'] if region else []

        if region and is_usual:
            locales.append(f'{language}-{region}')

        locales.append(f'{language}-{script}')

        if script == info.get('default_script'):
            locales.append(default)

        for locale in locales:
            if locale in values:
                return dict(values[locale] or {})

        return {}

    def find_locales(
        self, lang_code: str, field: str, locale_field: str
    ) -> dict[str, Any]:
        """
        Return the data of every region of a language, by the locale.

        Only the locales in the script of lang_code are given.

        Args:
            lang_code: The language, with or without a script.
            field: The field that has the data by the locale.
            locale_field: The field that tells the default locale.
        """
        info = self.get_language_info(lang_code) or {}
        default_script = info.get('default_script')
        _, tag_script, _ = parse_bcp47(lang_code)
        script = tag_script.title() if tag_script else default_script
        has_script = split_tag(info.get(locale_field) or '')['script']
        unmarked = None if has_script else default_script

        return {
            locale: value or {}
            for locale, value in (info.get(field) or {}).items()
            if ((split_tag(locale)['script'] or '').title() or unmarked) == script
        }

    def get_family(self, lang_code: str) -> str | None:
        """Get language family."""
        if not lang_code or not isinstance(lang_code, str):
            return None

        info = self._find_language(lang_code)
        if info:
            return info.get('family') or None
        return None

    def _language_group(self, info: dict[str, Any]) -> str:
        """
        Return the ISO 639-5 group of a language, or its family.

        Macrolanguages such as Estonian (est) have neither in GLFM, so
        they get the group of their nearest relative that has one.
        """
        relatives = (
            self.languages.get(related.get('lang')) or {}
            for related in info.get('related_languages') or []
        )

        for record in (info, *relatives):
            group: str = record.get('iso639_5') or record.get('family') or ''
            if group:
                return group

        return ''

    def get_nearest_languages(
        self,
        lang_code: str,
        base_language: str | None = None,
    ) -> list[str]:
        """
        Get the nearest languages whose texts can stand in for a language.

        They come from the related languages of GLFM, which are in the
        order of the family tree and the map. Distant relatives are among
        them, so only languages of the same language group that are
        written in the script of lang_code are returned.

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
        _, tag_script, _ = parse_bcp47(lang_code)
        script = (tag_script or info.get('default_script') or '').title()
        languages: list[str] = []

        for related in info.get('related_languages') or []:
            lang = related.get('lang')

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
        base_language: str | None = None,
        max_nearest: int | None = None,
    ) -> list[str]:
        """
        Get complete fallback chain for a language.

        Order:
        1. Full normalized tag (e.g., 'zh-TW')
        2. Base language (e.g., 'zh')
        3. GLFM fallback (if defined)
        4. Nearest languages (at most max_nearest)
        5. ISO 639-5 family (if available)
        6. User's base_language (from SHL)
        7. English (absolute last resort)

        Args:
            lang_code: Language to find fallback for
            base_language: SHL's base language (developer-defined)
            max_nearest: Number of nearest languages to include
                        (None = all that GLFM has)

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
            fallback: str = info.get('fallback', '')
            if fallback and fallback not in seen:
                chain.append(fallback)
                seen.add(fallback)

        # 4. Nearest languages
        if info:
            for related in (info.get('related_languages') or [])[:max_nearest]:
                lang = related.get('lang')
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
        available_languages: list[str],
        base_language: str | None = None
    ) -> str | None:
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
