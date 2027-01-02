"""
File: shl/date_format.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Writes a date or a time by a pattern of CLDR, such as "d.M.y". The
    patterns of the languages come from GLFM.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time

LENGTHS = ("full", "long", "medium", "short")

# A text in quotes, the same letter one or more times, or another character.
_PARTS = re.compile(r"'((?:[^']|'')*)'|(([A-Za-z])\3*)|(.)", re.DOTALL)


@dataclass(frozen=True)
class FormatRule:
    """The rule for writing a date or a time in a language.

    Attributes:
        pattern: The pattern of CLDR, such as "d.M.y".
        language: The language in GLFM whose rule it is.
        is_borrowed: True if the language has no rule of its own, and this is
            the one of the main language of the region.
        numbers: The number system if it is not the usual one, such as
            "M=romanlow" for the months in Roman numerals.
    """

    pattern: str
    language: str
    is_borrowed: bool = False
    numbers: str = ""


def has_words(pattern: str) -> bool:
    """Return True if a pattern itself has words, and not only their places."""
    return any(
        character.isalpha()
        for quoted, _, _, other in _PARTS.findall(pattern)
        for character in quoted + other
    )


def _get_numbers(value: date | time) -> dict[str, int]:
    """Return the numbers that the letters of a pattern mean."""
    numbers: dict[str, int] = {}

    if isinstance(value, date):
        numbers |= {"y": value.year, "M": value.month, "d": value.day}

    if isinstance(value, (datetime, time)):
        numbers |= {
            "H": value.hour,
            "k": value.hour or 24,
            "K": value.hour % 12,
            "h": value.hour % 12 or 12,
            "m": value.minute,
            "s": value.second,
        }

    return numbers


def format_pattern(pattern: str, value: date | time) -> str | None:
    """Write a date or a time by a pattern of CLDR.

    Returns:
        The text, or None if the pattern needs a word that GLFM does not have,
        such as the name of a month, or something that the value does not have.
    """
    numbers = _get_numbers(value)
    written = []

    for quoted, symbol, letter, other in _PARTS.findall(pattern):
        if other:
            written.append(other)
        elif not symbol:
            # Two quotes mean the character itself, also without a text.
            written.append(quoted.replace("''", "'") or "'")
        elif letter not in numbers or (letter != "y" and len(symbol) > 2):
            return None
        elif symbol == "yy":
            written.append(f"{numbers['y'] % 100:02}")
        else:
            written.append(str(numbers[letter]).zfill(len(symbol)))

    return "".join(written)
