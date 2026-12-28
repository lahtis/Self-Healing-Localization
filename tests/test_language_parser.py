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


@pytest.mark.parametrize(
    "language, text_id, script",
    [
        ("zh", "zho", "Hans"),
        ("zh-CN", "zho", "Hans"),
        ("zh-Hans-CN", "zho", "Hans"),
        ("zh-Hant", "zho-Hant", "Hant"),
        ("zho_hant_tw", "zho-Hant", "Hant"),
        ("zh-TW", "zho-Hant", "Hant"),
        ("zh-HK", "zho-Hant", "Hant"),
        ("zh-SG", "zho", "Hans"),
        ("sr-Cyrl", "srp", "Cyrl"),
        ("sr-Latn", "srp-Latn", "Latn"),
        ("sr-ME", "srp-Latn", "Latn"),
        ("pt-PT", "por", "Latn"),
        ("fi", "fin", "Latn"),
    ],
)
def test_script_is_a_part_of_the_text_identity(parser, language, text_id, script):
    assert parser.get_text_id(language) == text_id
    assert parser.get_script(language) == script


SCRIPT_CODES = ["zh-hans", "zh-hant"]
REGION_CODES = ["zh-cn", "zh-tw"]


@pytest.mark.parametrize(
    "language, codes, expected",
    [
        ("zh-Hant", SCRIPT_CODES, "zh-hant"),
        ("zh-Hant-TW", SCRIPT_CODES, "zh-hant"),
        ("zh-Hant-TW", REGION_CODES, "zh-tw"),
        ("zh-TW", REGION_CODES, "zh-tw"),
        ("zh-CN", SCRIPT_CODES, "zh-hans"),
        ("sr-Latn", ["sr-cyrl", "sr-latn"], "sr-latn"),
        ("zh-TW", SCRIPT_CODES, "zh-hant"),
        ("zh-SG", SCRIPT_CODES, "zh-hans"),
        # A region of the provider tells its script.
        ("zh-Hant", REGION_CODES, "zh-tw"),
        ("zh-HK", REGION_CODES, "zh-tw"),
        ("zh-Hant-CN", REGION_CODES, "zh-tw"),
        # The wrong script must not be used.
        ("zh-Hant", ["zh-cn"], None),
        ("zh-Hant", ["zh"], None),
        ("sr-Latn", ["sr"], None),
        # One script only, so the region does not matter.
        ("en-GB", ["en"], "en"),
        ("pt-PT", ["pt"], "pt"),
    ],
)
def test_provider_code_has_the_script_of_the_language(
    parser, language, codes, expected
):
    assert parser.match_code(language, codes) == expected


def test_script_of_a_region_is_unknown_without_the_glfm_data(
    parser, tmp_path, monkeypatch
):
    """Nothing is guessed, but a script in the tag still works."""
    monkeypatch.setenv("GLFM_DATA_DIR", str(tmp_path / "missing"))

    assert parser.get_script("zh-TW") is None
    assert parser.match_code("zh-TW", SCRIPT_CODES) is None
    assert parser.match_code("zh-TW", REGION_CODES) == "zh-tw"
    assert parser.match_code("zh-Hant-TW", SCRIPT_CODES) == "zh-hant"
    assert parser.get_script("zh") == "Hans"
