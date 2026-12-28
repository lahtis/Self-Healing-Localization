"""
Tests for provider-specific language code resolution in LanguageParser.

The provider codes are a sample of the languages LibreTranslate reports.
"""

import json

import pytest

from shl.language_parser import LanguageParser


LIBRETRANSLATE_CODES = {
    "en": "English",
    "fi": "Finnish",
    "nb": "Norwegian",
    "sv": "Swedish",
    "zh-hans": "Chinese",
    "zh-hant": "Chinese (traditional)",
}


@pytest.fixture
def provider_codes():
    return LIBRETRANSLATE_CODES


@pytest.fixture
def parser(tmp_path):
    cache_file = tmp_path / "languages_cache.json"
    cache_file.write_text(
        json.dumps({"providers": {"libretranslate": LIBRETRANSLATE_CODES}}),
        encoding="utf-8",
    )
    return LanguageParser(cache_path=cache_file)


def test_basic_provider_language_codes(parser, provider_codes):
    assert parser.get_provider_code("eng", "LibreTranslate") in provider_codes
    assert parser.get_provider_code("fin", "LibreTranslate") in provider_codes
    assert parser.get_provider_code("swe", "LibreTranslate") in provider_codes


def test_chinese_default_provider_code(parser, provider_codes):
    result = parser.get_provider_code("zho", "LibreTranslate")

    assert result in provider_codes


def test_chinese_region_variant(parser, provider_codes):
    result = parser.get_provider_code("zh-CN", "LibreTranslate")

    assert result in provider_codes


def test_chinese_script_region_variant(parser, provider_codes):
    result = parser.get_provider_code(
        "zh-Hans-CN",
        "LibreTranslate",
    )

    assert result in provider_codes


def test_norwegian_provider_language_code(parser, provider_codes):
    result = parser.get_provider_code("nor", "LibreTranslate")

    assert result in provider_codes


def test_norwegian_bcp47_variants(parser, provider_codes):
    assert parser.get_provider_code(
        "no",
        "LibreTranslate",
    ) in provider_codes

    assert parser.get_provider_code(
        "no-NO",
        "LibreTranslate",
    ) in provider_codes


def test_norwegian_resolves_to_provider_language_name(parser, provider_codes):
    result = parser.get_provider_code(
        "nor",
        "LibreTranslate",
    )

    assert result in provider_codes
    assert provider_codes[result] == "Norwegian"


@pytest.mark.parametrize("language", ["no", "nor", "nb", "nob", "no-NO"])
@pytest.mark.parametrize("code", ["no", "nb"])
def test_norwegian_matches_the_only_code_of_a_provider(parser, language, code):
    assert parser.match_code(language, ["da", "en", code, "sv"]) == code


def test_provider_with_both_norwegian_codes_keeps_them_apart(parser):
    codes = ["nb", "nn", "no"]

    assert parser.match_code("nor", codes) == "no"
    assert parser.match_code("nob", codes) == "nb"


def test_nynorsk_is_not_replaced_with_bokmal(parser):
    assert parser.match_code("nno", ["nb", "no"]) is None


def test_norwegian_is_not_replaced_with_a_related_language(parser):
    assert parser.match_code("nor", ["da", "sv"]) is None


@pytest.mark.parametrize(
    "language, code",
    [
        ("zul", "nbl"),  # different languages
        ("kur", "ckb"),  # different scripts
        ("swe", "da"),  # near, but not a variety
    ],
)
def test_different_languages_are_not_matched(parser, language, code):
    assert parser.match_code(language, [code]) is None


@pytest.mark.parametrize(
    "language, expected",
    [("no", True), ("no-NO", True), ("zh-Hant", False), ("en-GB", False)],
)
def test_default_variant_comes_from_glfm(parser, language, expected):
    assert parser.is_default_variant(language) is expected
