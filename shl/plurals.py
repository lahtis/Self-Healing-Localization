"""
File: shl/plurals.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Translates a text that has a number in all plural forms of a language.

    A service gives the wrong form for "{count} files", because it does not know
    the number. It gets "22 files" instead, with a number that has the wanted
    form in the target language, and the number is changed back to {count} in the
    translation. Each form has a key of its own in the language file, such as
    "files.one" and "files.few".
"""

import logging
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from shl.audit import get_translation_service, save_translation_service
from shl.language_validator import LanguageValidator
from shl.plural_rules import FORMS, OTHER, PluralRuleError, choose_form

logger = logging.getLogger(__name__)

COUNT = "{count}"
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")

# How many numbers are tried if the number is lost in the translation.
MAX_EXAMPLES = 3

# The numbers from which the examples are chosen. The usual ones are first.
# Small numbers are last, because they are often written as words, and a number
# with decimals is used only for a form that no whole number has.
_WHOLE_NUMBERS = (*range(5, 200), 3, 4, 1, 2, 0)
_OTHER_NUMBERS = ("1000000", "1.5", "0.5", "1.0", "0.0", "10.0")

Rules = Mapping[str, str]


def make_key(key: str, form: str) -> str:
    """Return the key of one form in a language file."""
    return f"{key}.{form}"


def find_form(rules: Rules, number: int | str) -> str:
    """Return the form of a number, or "other" if the rules are not known."""
    return choose_form(dict(rules), number)


@lru_cache(maxsize=256)
def _find_numbers(rules: tuple[tuple[str, str], ...], form: str) -> tuple[str, ...]:
    """Return the numbers that have a form, the best examples first."""
    return tuple(
        str(number)
        for number in (*_WHOLE_NUMBERS, *_OTHER_NUMBERS)
        if find_form(dict(rules), number) == form
    )


def find_needed_forms(rules: Rules) -> list[str]:
    """Return the forms that whole numbers have, and "other"."""
    used = {find_form(rules, number) for number in _WHOLE_NUMBERS}
    return [form for form in FORMS if form in used or form == OTHER]


def _make_ascii_digits(text: str) -> str:
    return "".join(
        str(unicodedata.decimal(character)) if character.isdecimal() else character
        for character in text
    )


def _make_number_pattern(number: str) -> re.Pattern[str]:
    """Return a pattern that finds a number, also as other languages write it."""
    whole, _, decimals = number.partition(".")
    # 1000000 can be 1,000,000 or 1 000 000.
    pattern = r"[\s.,'’٬]?".join(
        re.findall(r"\d{1,3}(?=(?:\d{3})*$)", whole)
    )

    if decimals:
        pattern += rf"[.,٫]{decimals}"

    return re.compile(rf"(?<!\d)(?<!\d[.,]){pattern}(?![.,]?\d)")


def _has_letters(text: str) -> bool:
    return any(map(str.isalpha, _PLACEHOLDER.sub("", text)))


@dataclass(frozen=True)
class PluralText:
    """One plural form of a text in the target language.

    Attributes:
        original: The text in the code that is the nearest to the form.
        is_exact: True if the code has the same form. Only then is a
            translation of the original in the glossary right for the form.
        sources: The texts for the services by their numbers, the best first.
        is_single: True if the form has only one number, such as "two" in
            Arabic. The translation can then be without the number.
    """

    original: str
    is_exact: bool
    sources: Mapping[str, str]
    is_single: bool

    def restore(self, number: str, translation: str) -> str | None:
        """Change the number back to {count}, or return None if it was lost."""
        expected = self.original.count(COUNT)
        # Every digit is one character, so the places stay the same.
        places = list(
            _make_number_pattern(number).finditer(_make_ascii_digits(translation))
        )

        if not expected:
            return translation

        if _has_letters(self.original) and not _has_letters(translation):
            # The service has dropped the word.
            return None

        if not places and self.is_single:
            return translation

        if len(places) != expected:
            return None

        for place in reversed(places):
            translation = (
                translation[: place.start()] + COUNT + translation[place.end() :]
            )

        return translation

    @property
    def source(self) -> str:
        """The text that is sent first."""
        return next(iter(self.sources.values()), self.original)

    def translate(
        self,
        translate: Callable[[str], str | None],
        source_lang: str,
        target_lang: str,
    ) -> str | None:
        """Translate the text with a number, and with another if it is lost."""
        for number, source in self.sources.items():
            translated = translate(source)

            if not translated:
                return None

            restored = self.restore(number, translated)

            if restored:
                # The audit knows the text with {count}, not with the number.
                service = get_translation_service(
                    source, translated, target_lang, source_lang
                )

                if service:
                    save_translation_service(
                        self.original, restored, target_lang, source_lang, service
                    )

                return restored

        return None


def make_plural_text(
    texts: Mapping[str, str], form: str, base_rules: Rules, target_rules: Rules
) -> PluralText:
    """Choose what is translated for one form of the target language.

    Args:
        texts: The texts in the code by their forms. "other" must be there.
        form: The form in the target language.
        base_rules: The rules of the language of the code.
        target_rules: The rules of the target language.
    """
    fitting = _find_numbers(tuple(target_rules.items()), form)
    # 1 and 1.0 are the same number.
    is_single = len({Fraction(number) for number in fitting}) == 1
    chosen: dict[str, str] = {}
    original = ""

    for number in fitting or ("5",):
        text = texts.get(find_form(base_rules, number)) or texts[OTHER]

        if COUNT not in text and not is_single:
            # "One file" is wrong for the other numbers of the form.
            text = texts[OTHER]

        # A number that is already in the text could not be told apart.
        if _make_number_pattern(number).search(text):
            continue

        original = original or text

        if text.count(COUNT) != original.count(COUNT):
            continue

        chosen[number] = text.replace(COUNT, number)

        if len(chosen) == MAX_EXAMPLES:
            break

    original = original or texts[OTHER]
    return PluralText(original, texts.get(form) == original, chosen, is_single)


def find_plurals(texts: Mapping[str, str]) -> dict[str, dict[str, str]]:
    """Find the plural texts in the file of the base language.

    They have a key for "other", with {count} in the text, and for at least one
    more form.
    """
    plurals = {}

    for name, text in texts.items():
        key, dot, form = name.rpartition(".")

        if not dot or not key or form != OTHER or COUNT not in text:
            continue

        forms = {
            item: texts[make_key(key, item)]
            for item in FORMS
            if texts.get(make_key(key, item))
        }

        if len(forms) > 1:
            plurals[key] = forms

    return plurals


def get_rules(validator: LanguageValidator, language: str) -> Rules:
    """Return the rules for amounts, or an empty one if they are not known."""
    rules = validator.get_plural_rules(language).get("cardinal") or {}

    try:
        _find_numbers(tuple(rules.items()), OTHER)
    except PluralRuleError as error:
        logger.warning("The plural forms of %s are not known: %s", language, error)
        return {}

    return rules


def plan_texts(
    keys: Mapping[str, str],
    plurals: Mapping[str, Mapping[str, str]],
    base_rules: Rules,
    target_rules: Rules,
) -> tuple[dict[str, str], dict[str, PluralText]]:
    """Return the texts that the target language needs, and the plural ones.

    The forms of the code are replaced with those of the target language.
    """
    code_keys = {
        make_key(key, form): key for key, forms in plurals.items() for form in forms
    }
    texts: dict[str, str] = {}
    plural_texts: dict[str, PluralText] = {}
    done: set[str] = set()

    for name, text in keys.items():
        key = code_keys.get(name)

        if key is None:
            texts[name] = text
        elif key not in done:
            done.add(key)

            for form in find_needed_forms(target_rules):
                plural = make_plural_text(plurals[key], form, base_rules, target_rules)
                texts[make_key(key, form)] = plural.original
                plural_texts[make_key(key, form)] = plural

    return texts, plural_texts


def add_contexts(
    contexts: dict[str, str],
    plurals: Mapping[str, Mapping[str, str]],
    plural_texts: Mapping[str, PluralText],
) -> None:
    """Give the context of a plural text to all forms of the target language."""
    for key in plurals:
        context = contexts.get(make_key(key, OTHER))

        for form in FORMS:
            if context and make_key(key, form) in plural_texts:
                contexts.setdefault(make_key(key, form), context)
