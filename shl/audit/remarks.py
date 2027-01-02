"""
File: remarks.py — What the GLFM data tells about a translation.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Finds letters, quotation marks and dates that are not usual in the
    language. It needs no language model, and it does not change the scores,
    because a name or a foreign word can have any letters.
"""

import re
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from shl.date_format import format_pattern
from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator

from .auditor import get_language_name
from .texts import AuditText

# A date in numbers that has the year with four digits. Without it a version
# number, such as 1.2.3, would look like a date.
_DATE = re.compile(
    r"(?<![\w./-])(?:\d{4}([./-]) ?\d{1,2}\1 ?\d{1,2}|\d{1,2}([./-]) ?\d{1,2}\2 ?\d{4})"
    r"(?![/-]?\w)(?!\.\d)"
)

# The same form in every language (ISO 8601).
_INTERNATIONAL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# The parts of a date pattern of CLDR. A month with three letters or more is a
# word. The year of a date has always four digits here.
_DATE_PARTS = {
    "d": r"(?:3[01]|[12]\d|0?[1-9])",
    "M": r"(?:1[0-2]|0?[1-9])",
    "y": r"\d{4}",
}


@dataclass(frozen=True)
class WritingRules:
    """How a language is written in one script. Empty means not known.

    Attributes:
        letters: The letters of the language.
        foreign_letters: Letters that it has only in foreign words and names.
        quotation_marks: The marks, the usual ones first.
        date_patterns: The patterns of CLDR for a date in numbers, the usual
            one first.
    """

    letters: frozenset[str] = frozenset()
    foreign_letters: frozenset[str] = frozenset()
    quotation_marks: tuple[str, ...] = ()
    date_patterns: tuple[str, ...] = ()


def _simplify(text: str) -> str:
    """Return the text in lower case, without invisible characters."""
    return "".join(
        character
        for character in unicodedata.normalize("NFC", text.lower())
        if unicodedata.category(character) != "Cf"
    )


def _find_letters(text: str) -> set[str]:
    """Return the letters, but not signs such as º, which only look like them."""
    return {
        character
        for character in _simplify(text)
        if character.isalpha()
        and not unicodedata.decomposition(character).startswith("<")
    }


def _read_date_pattern(pattern: str) -> str | None:
    """Return the numbers of a date pattern, or None if it has words."""
    pattern = re.sub(r"'[^']*'", "", pattern)
    found = re.search(r"[dMy].*[dMy]", _clean_spaces(pattern))

    if not found:
        return None

    numbers = found.group()
    has_words = "MMM" in numbers or re.search(r"[^\WdMy]", numbers)

    return None if has_words or not set("dMy") <= set(numbers) else numbers


def _clean_spaces(text: str) -> str:
    """Return the text with usual spaces, and without invisible characters."""
    return "".join(
        " " if character.isspace() else character
        for character in text
        if unicodedata.category(character) != "Cf"
    )


def _has_form(written: str, pattern: str) -> bool:
    form = "".join(
        _DATE_PARTS.get(part[0], re.escape(part))
        for part in re.findall(r"d+|M+|y+|[^dMy]", pattern)
    )
    return re.fullmatch(form, written) is not None


def _correct(written: str, patterns: tuple[str, ...]) -> str:
    """Return a date in the right form, or the pattern if the date is not clear.

    12/31/2026 has only one meaning, but 02/03/2026 can be in two months.
    """
    pattern = next((item for item in patterns if "yy" not in item), patterns[0])
    numbers = [int(number) for number in re.findall(r"\d+", written)]
    is_year_first = numbers[0] > 31
    year = numbers.pop(0 if is_year_first else 2)
    meanings = {(numbers[0], numbers[1])}

    if not is_year_first:
        meanings.add((numbers[1], numbers[0]))

    dates = []

    for month, day in meanings:
        # There is no such day in the other order.
        with suppress(ValueError):
            dates.append(date(year, month, day))

    text = format_pattern(pattern, dates[0]) if len(dates) == 1 else None
    return text or f"as {pattern}"


@lru_cache(maxsize=64)
def _make_rules(language: str) -> WritingRules:
    validator = LanguageValidator()
    letters: set[str] = set()
    foreign: set[str] = set()
    marks: dict[str, None] = {}
    patterns: dict[str, None] = {}

    # A language file has no region, so the forms of all regions are right.
    for alphabet in validator.find_locales(
        language, "alphabets", "alphabet_locale"
    ).values():
        letters |= _find_letters(alphabet.get("letters") or "")
        foreign |= _find_letters(alphabet.get("other_letters") or "")

    for punctuation in validator.find_locales(
        language, "punctuation", "punctuation_locale"
    ).values():
        marks |= dict.fromkeys((punctuation.get("quotation_marks") or {}).values())

    for formats in validator.find_locales(
        language, "region_formats", "date_locale"
    ).values():
        for pattern in (formats.get("date_formats") or {}).values():
            numbers = _read_date_pattern(pattern)

            if numbers:
                patterns[numbers] = None

    # A script without capital letters does not tell the foreign ones so well.
    if not validator.get_script_properties(language).get("has_case"):
        letters |= foreign if letters else set()

    return WritingRules(
        letters=frozenset(letters),
        foreign_letters=frozenset(foreign - letters),
        quotation_marks=tuple(mark for mark in marks if mark),
        date_patterns=tuple(patterns),
    )


_scripts: dict[str, set[str]] = {}
_scripts_lock = threading.Lock()


def _get_scripts() -> dict[str, set[str]]:
    """Return the scripts of every letter, from the alphabets of all languages."""
    with _scripts_lock:
        if not _scripts:
            validator = LanguageValidator()

            for language, info in validator.languages.items():
                if not info.get("alphabets"):
                    continue

                for script in validator.get_scripts(language):
                    for alphabet in validator.find_locales(
                        f"{language}-{script}", "alphabets", "alphabet_locale"
                    ).values():
                        for letter in _find_letters(alphabet.get("letters") or ""):
                            _scripts.setdefault(letter, set()).add(script)

        return _scripts


def _find_mixed_scripts(letters: set[str], language: str) -> set[str]:
    """Return the letters of the other scripts of a language like Chinese.

    GLFM does not have all of its thousands of letters, so an unknown one is
    not wrong. Simplified letters do not belong to a traditional text.
    """
    validator = LanguageValidator()
    script = LanguageParser().get_script(language)
    known = _get_scripts()
    name = language.split("-")[0]
    others = {
        other
        for other in validator.get_scripts(language)
        if other != script
        and validator.get_script_properties(f"{name}-{other}").get("needs_ime")
    }
    return {
        letter
        for letter in letters
        if script not in known.get(letter, set()) and known.get(letter, set()) & others
    }


def _find_other_script(letters: set[str], language: str) -> set[str]:
    """Return the letters of another script, for a language without an alphabet.

    Nothing is found if no alphabet in GLFM is in the script of the language.
    """
    script = LanguageParser().get_script(language)
    known = _get_scripts()

    if not any(script in scripts for scripts in known.values()):
        return set()

    return {
        letter for letter in letters if letter in known and script not in known[letter]
    }


def _find_user(letters: set[str], language: str) -> str | None:
    """Return the nearest language that has the letters in its alphabet."""
    validator = LanguageValidator()
    info = validator.get_language_info(language) or {}
    others = [row.get("lang") for row in info.get("related_languages") or []]
    others.append(info.get("region_language"))

    for other in others:
        if other and other != info.get("id") and letters <= _make_rules(other).letters:
            return validator.get_name(other)

    return None


def _check_letters(text: AuditText, name: str) -> Iterator[str]:
    rules = _make_rules(text.target_lang)
    # A name or a command of the original text stays as it is.
    letters = _find_letters(text.translation) - _find_letters(text.text)

    properties = LanguageValidator().get_script_properties(text.target_lang)

    if properties.get("needs_ime"):
        strange = _find_mixed_scripts(letters, text.target_lang)
    elif rules.letters:
        strange = letters - rules.letters
    else:
        strange = _find_other_script(letters, text.target_lang)

    if not strange:
        return

    shown = ", ".join(sorted(strange))
    # Another script of the same language is not another language.
    is_mixed = properties.get("needs_ime")
    user = None if is_mixed else _find_user(strange, text.target_lang)
    hint = f". {user} has {'it' if len(strange) == 1 else 'them'}" if user else ""

    if strange <= rules.foreign_letters:
        yield f"{name} has {shown} only in foreign words and names{hint}"
    else:
        yield f"{name} is not written with {shown}{hint}"


def _check_quotation_marks(text: AuditText, name: str) -> Iterator[str]:
    usual = _make_rules(text.target_lang).quotation_marks
    every_mark = {
        character
        for character in text.translation
        if unicodedata.category(character) in ("Pi", "Pf")
        or "QUOTATION MARK" in unicodedata.name(character, "")
    }
    # The marks of a keyboard are used in every language, and ’ is also an
    # apostrophe.
    strange = {
        mark
        for mark in every_mark
        if not mark.isascii() and mark != "’" and mark not in usual
    }

    if usual and strange:
        yield (
            f"The quotation marks of {name} are {' '.join(usual)}, "
            f"and not {' '.join(sorted(strange))}"
        )


def _check_dates(text: AuditText, name: str) -> Iterator[str]:
    patterns = _make_rules(text.target_lang).date_patterns

    if not patterns:
        return

    # Other digits, such as the Arabic ones, are compared as 0 to 9.
    translation = "".join(
        str(unicodedata.decimal(character)) if character.isdecimal() else character
        for character in _clean_spaces(text.translation)
    )

    for found in _DATE.finditer(translation):
        written = found.group()

        if not _INTERNATIONAL_DATE.fullmatch(written) and not any(
            _has_form(written, pattern) for pattern in patterns
        ):
            yield f"A date in {name} is written {_correct(written, patterns)}, not {written}"


def find_remarks(text: AuditText) -> list[str]:
    """Return what is not usual in the language of a translation.

    A remark is not always an error. Nothing is found if GLFM does not know how
    the language is written.
    """
    name = get_language_name(text.target_lang)
    return [
        *_check_letters(text, name),
        *_check_quotation_marks(text, name),
        *_check_dates(text, name),
    ]
