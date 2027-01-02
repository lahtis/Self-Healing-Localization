"""The plural form that goes with a number."""

from decimal import Decimal

import pytest

from shl import LanguageValidator
from shl.engine import LocalizationEngine
from shl.plural_rules import PluralRuleError, choose_form


@pytest.fixture(scope="module")
def languages():
    return LanguageValidator()


@pytest.mark.parametrize(
    "language, forms",
    [
        # The forms of 0, 1, 2, 5, 21 and "1.5"
        ("fi", "other one other other other other"),
        ("fr", "one one other other other one"),
        ("ru", "many one few many one other"),
        ("pl", "many one few many many other"),
        ("ar", "zero one two few many other"),
        ("ja", "other other other other other other"),
        ("smn", "other one two other other other"),
        ("sr-Latn", "other one few other one other"),
    ],
)
def test_form_of_a_number(languages, language, forms):
    numbers = (0, 1, 2, 5, 21, "1.5")

    assert [
        languages.get_plural_form(number, language) for number in numbers
    ] == forms.split()


def test_order_has_rules_of_its_own(languages):
    assert [
        languages.get_plural_form(number, "en", "ordinal") for number in (1, 2, 3, 4, 11)
    ] == ["one", "two", "few", "other", "other"]


def test_decimals_matter(languages):
    assert languages.get_plural_form("1", "fi") == "one"
    assert languages.get_plural_form("1.0", "fi") == "other"
    assert languages.get_plural_form(Decimal("1.0"), "fi") == "other"
    assert languages.get_plural_form(-1, "fi") == "one"
    assert languages.get_plural_form(10**60 + 2, "pl") == "few"


def test_every_language_with_rules_gets_a_form(languages):
    """The code knows every rule that GLFM has."""
    for language, info in languages.languages.items():
        for rules in (info.get("plural_rules") or {}).values():
            for forms in filter(None, rules.values()):
                for number in (0, 1, 2, 3, 11, 100, 10**6, "0.5", "1.0", "2.10"):
                    assert choose_form(forms, number) in forms, language


def test_unknown_rules_are_not_borrowed(languages):
    assert languages.get_plural_form(1, "qqq") is None
    assert languages.get_plural_form(1, "sms", "ordinal") is None


@pytest.mark.parametrize("number", [1.5, 1.0, True])
def test_float_is_not_accepted(languages, number):
    with pytest.raises(TypeError, match="as text"):
        languages.get_plural_form(number, "fi")


@pytest.mark.parametrize("number", ["", "many", "1,5", "1.", "1e3", "٣"])
def test_text_must_be_a_number(languages, number):
    with pytest.raises(ValueError, match="Not a number"):
        languages.get_plural_form(number, "fi")


def test_unknown_kind_is_an_error(languages):
    with pytest.raises(ValueError, match="cardinal"):
        languages.get_plural_form(1, "fi", "other")


@pytest.mark.parametrize(
    "rule, right, wrong",
    [
        ("n % 10 = 2..4,9 and n % 100 != 12..14", [2, 9, 23], [1, 12, "2.5"]),
        ("i = 1 and v = 0 or t != 0", [1, "0.1"], ["1.0", 2]),
        ("f % 10 = 3", ["1.3"], [3, "1.30"]),
        ("w = 1", ["1.50"], ["1.55", 1]),
    ],
)
def test_syntax_of_the_rules(rule, right, wrong):
    rules = {"few": rule, "other": ""}

    assert {choose_form(rules, number) for number in right} == {"few"}
    assert {choose_form(rules, number) for number in wrong} == {"other"}


def test_rule_that_cannot_be_read_does_not_stop_the_program(
    languages, monkeypatch, caplog
):
    rules = {"one": "n is 1", "other": ""}

    with pytest.raises(PluralRuleError):
        choose_form(rules, 1)

    monkeypatch.setattr(languages, "get_plural_rules", lambda _: {"cardinal": rules})
    assert languages.get_plural_form(1, "fi") is None
    assert "n is 1" in caplog.text


def test_engine_uses_the_active_language():
    engine = LocalizationEngine(base_lang="eng", lang_code="fin")
    assert engine.get_plural_form(2) == "other"

    engine.set_language("pol")
    assert engine.get_plural_form(2) == "few"
    assert engine.get_plural_form(2, "ordinal") == "other"
