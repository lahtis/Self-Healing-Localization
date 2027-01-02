"""
File: shl/plural_rules.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Chooses the plural form that goes with a number, such as "one" or "few".
    The rules of the languages come from GLFM, and their syntax is that of
    CLDR: https://unicode.org/reports/tr35/tr35-numbers.html
"""

import re
from decimal import Decimal
from fractions import Fraction

KINDS = ("cardinal", "ordinal")

# The form that is used when no rule fits. It has no rule.
OTHER = "other"

# The names of the forms in CLDR.
FORMS = ("zero", "one", "two", "few", "many", OTHER)

_NUMBER = re.compile(r"-?(\d+)(?:\.(\d+))?", re.ASCII)

# For example "i % 100 != 12..14,20"
_RELATION = re.compile(
    r"([nivwftce])(?: % (\d+))? (=|!=) (\d+(?:\.\.\d+)?(?:,\d+(?:\.\.\d+)?)*)",
    re.ASCII,
)


class PluralRuleError(ValueError):
    """A rule has a form that SHL does not know."""


def _get_operands(number: int | str | Decimal) -> dict[str, Fraction]:
    """Return the values that the letters of a rule mean.

    n is the number, i its whole part, v and w the count of the decimals with
    and without the zeros at the end, and f and t the decimals themselves. c and
    e are for short forms such as "1.2 M", which SHL does not write.
    """
    if isinstance(number, (bool, float)):
        # "1" and "1.0" can have different forms, and a float does not tell
        # which one is shown.
        raise TypeError("Give a number with decimals as text, such as '1.50'")

    text = format(number, "f") if isinstance(number, Decimal) else str(number)
    match = _NUMBER.fullmatch(text)

    if not match:
        raise ValueError(f"Not a number: {number!r}")

    whole, decimals = match[1], match[2] or ""
    shortened = decimals.rstrip("0")

    return {
        "n": Fraction(f"{whole}.{decimals or 0}"),
        "i": Fraction(whole),
        "v": Fraction(len(decimals)),
        "w": Fraction(len(shortened)),
        "f": Fraction(decimals or 0),
        "t": Fraction(shortened or 0),
        "c": Fraction(0),
        "e": Fraction(0),
    }


def _is_true(relation: str, operands: dict[str, Fraction]) -> bool:
    match = _RELATION.fullmatch(relation.strip())

    if not match:
        raise PluralRuleError(f"Unknown plural rule: {relation!r}")

    letter, divisor, sign, values = match.groups()
    value = operands[letter]

    if divisor:
        value %= int(divisor)

    found = False

    for item in values.split(","):
        first, _, last = item.partition("..")
        # A range has only whole numbers.
        if value.denominator == 1 and int(first) <= value <= int(last or first):
            found = True

    return found == (sign == "=")


def choose_form(rules: dict[str, str], number: int | str | Decimal) -> str:
    """Return the form of a number by the rules, such as "one" or "other".

    Raises:
        TypeError: The number is a float.
        PluralRuleError: A rule is not in the syntax of CLDR.
    """
    operands = _get_operands(number)

    for form, rule in rules.items():
        if form != OTHER and any(
            all(_is_true(relation, operands) for relation in condition.split(" and "))
            for condition in rule.split(" or ")
        ):
            return form

    return OTHER
