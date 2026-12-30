"""
File: checks.py — Is a translation safe to use.
Author: Tuomas Lähteenmäki
License: MIT
"""

import unicodedata
from collections.abc import Iterable

from .html import has_hidden_markup, same_html_tags
from .placeholder import same_placeholders

# Controls, line separators, and characters that have no meaning in Unicode.
_CONTROL_CATEGORIES = {"Cc", "Cs", "Co", "Cn", "Zl", "Zp"}

# Controls of the writing direction can make a text look like another one.
_DIRECTION_CONTROLS = {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}


def is_control(character: str) -> bool:
    """Return True for a character that does not belong to a translation.

    Invisible characters that languages need are not controls: Persian has
    joiners inside words, and French has spaces that do not break the line.
    """
    return (
        unicodedata.category(character) in _CONTROL_CATEGORIES
        or unicodedata.bidirectional(character) in _DIRECTION_CONTROLS
    )


def find_problem(
    original: str,
    translation: str,
    keep: Iterable[str] = (),
    placeholder_pattern: str | None = None,
) -> str:
    """Return why a translation cannot be used, or "" if it can.

    It does not tell if the translation is right.

    Args:
        original: The original text.
        translation: The translation.
        keep: Words of the original text that must stay as they are.
        placeholder_pattern: Regular expression for the placeholders. By default
            those in braces.
    """
    if not translation.strip():
        return "It is empty"

    if any(is_control(letter) and letter not in original for letter in translation):
        return "It has control characters"

    if not same_placeholders(original, translation) or not same_placeholders(
        original, translation, placeholder_pattern
    ):
        return "The placeholders, such as {name}, must be the same"

    if not same_html_tags(original, translation) or (
        has_hidden_markup(translation) and not has_hidden_markup(original)
    ):
        return "The HTML tags must be the same"

    lost = [word for word in keep if word not in translation]

    if lost:
        return f"The word must stay as it is: {', '.join(lost)}"

    return ""
