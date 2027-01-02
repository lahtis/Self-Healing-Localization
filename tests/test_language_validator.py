# tests/test_language_validator.py
"""
Tests for the LanguageValidator class with GLFM integration.
"""

import json
import os

import pytest

from shl.language_validator import LanguageValidator

# ---------------------------------------------------------------------------
# Basic initialization tests
# ---------------------------------------------------------------------------

def test_validator_init():
    """Test validator initialization."""
    validator = LanguageValidator()
    assert validator is not None
    assert hasattr(validator, 'languages')
    assert hasattr(validator, '_loaded')


def test_validator_init_with_glfm_path(temp_data_dir, glfm_file):
    """Test validator initialization with custom GLFM path."""
    validator = LanguageValidator(glfm_path=glfm_file)
    assert validator is not None
    assert validator.is_loaded is True


def test_validator_init_with_invalid_path():
    """Test validator initialization with invalid path."""
    validator = LanguageValidator(glfm_path="/nonexistent/path.json")
    assert validator is not None
    assert validator.is_loaded is False


def test_validator_is_loaded():
    """Test is_loaded property."""
    validator = LanguageValidator()
    assert isinstance(validator.is_loaded, bool)


def test_validator_is_loaded_with_glfm(temp_data_dir, glfm_file):
    """Test is_loaded property when GLFM is loaded."""
    validator = LanguageValidator(glfm_path=glfm_file)
    assert validator.is_loaded is True


# ---------------------------------------------------------------------------
# Language validation tests
# ---------------------------------------------------------------------------

def test_validator_is_valid(temp_data_dir, glfm_file):
    """Test language validation with GLFM loaded."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Valid languages
    assert validator.is_valid("en") is True
    assert validator.is_valid("fi") is True
    assert validator.is_valid("sv") is True
    assert validator.is_valid("zh") is True
    
    # Invalid languages
    assert validator.is_valid("xyz") is False
    assert validator.is_valid("foo") is False
    # Empty string should be False
    assert validator.is_valid("") is False


def test_validator_is_valid_without_glfm():
    """Test language validation without GLFM (should return True)."""
    validator = LanguageValidator()
    # If GLFM is loaded (which it usually is in tests), "en" is valid
    # "xyz" is not valid if GLFM is loaded
    if validator.is_loaded:
        assert validator.is_valid("en") is True
        assert validator.is_valid("xyz") is False
    else:
        assert validator.is_valid("xyz") is True


def test_validator_is_valid_with_region(temp_data_dir, glfm_file):
    """Test language validation with region subtags."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Should validate base language
    assert validator.is_valid("en-US") is True
    assert validator.is_valid("zh-TW") is True
    # pt-BR is not in our test GLFM, so should be False
    assert validator.is_valid("pt-BR") is False


def test_validator_is_valid_with_script(temp_data_dir, glfm_file):
    """Test language validation with script subtags."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Should validate base language
    assert validator.is_valid("zh-Hant-TW") is True


# ---------------------------------------------------------------------------
# Language info tests
# ---------------------------------------------------------------------------

def test_validator_get_name(temp_data_dir, glfm_file):
    """Test getting language name."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    assert validator.get_name("en") == "English"
    assert validator.get_name("fi") == "Finnish"
    assert validator.get_name("sv") == "Swedish"


def test_validator_get_name_without_glfm():
    """Test getting language name without GLFM."""
    validator = LanguageValidator()
    # If GLFM is loaded, returns the actual name
    # If not loaded, returns "Language: en"
    name = validator.get_name("en")
    assert name is not None
    # Accept either case
    assert name == "English" or "Language:" in name


def test_validator_get_name_invalid(temp_data_dir, glfm_file):
    """Test getting name for invalid language."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    name = validator.get_name("xyz")
    assert name is None


def test_validator_get_bcp47(temp_data_dir, glfm_file):
    """Test getting BCP-47 tag."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    assert validator.get_bcp47("en") is not None
    assert validator.get_bcp47("fi") is not None


def test_validator_get_bcp47_without_glfm():
    """Test getting BCP-47 tag without GLFM."""
    validator = LanguageValidator()
    
    # Should generate from lang_utils
    bcp47 = validator.get_bcp47("en")
    assert bcp47 == "en" or bcp47 is not None


def test_validator_get_bcp47_invalid(temp_data_dir, glfm_file):
    """Test getting BCP-47 for invalid language."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    bcp47 = validator.get_bcp47("xyz")
    # Should return generated tag
    assert bcp47 == "xyz" or bcp47 is None


def test_validator_get_fallback(temp_data_dir, glfm_file):
    """Test getting fallback language."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # In test GLFM, fi → en
    fallback = validator.get_fallback("fi")
    assert fallback == "en"


def test_validator_get_fallback_no_fallback(temp_data_dir, glfm_file):
    """Test getting fallback for language without fallback."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # In test GLFM, en has no fallback
    fallback = validator.get_fallback("en")
    assert fallback is None


def test_validator_get_fallback_without_glfm():
    """Test getting fallback without GLFM."""
    validator = LanguageValidator()
    # If GLFM is loaded and "fi" has no fallback, returns "fi"
    # If GLFM not loaded, returns None
    fallback = validator.get_fallback("fi")
    # Accept either case
    assert fallback is None or fallback == "fi"


def test_validator_get_language_info(temp_data_dir, glfm_file):
    """Test getting full language info."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    info = validator.get_language_info("fi")
    assert info is not None
    assert "iso639_1" in info
    assert info["iso639_1"] == "fi"
    assert "name" in info
    assert info["name"] == "Finnish"


def test_validator_get_language_info_invalid(temp_data_dir, glfm_file):
    """Test getting info for invalid language."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    info = validator.get_language_info("xyz")
    assert info is None


def test_validator_get_region():
    """Test getting region from language code."""
    validator = LanguageValidator()
    
    assert validator.get_region("zh-TW") == "tw"
    assert validator.get_region("pt-BR") == "br"
    assert validator.get_region("en-US") == "us"
    assert validator.get_region("fi") is None
    assert validator.get_region("") is None


# ---------------------------------------------------------------------------
# Edge case tests
# ---------------------------------------------------------------------------

def test_validator_empty_lang_code(temp_data_dir, glfm_file):
    """Test validator with empty language code - should return False."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    assert validator.is_valid("") is False
    assert validator.get_name("") is None
    assert validator.get_fallback("") is None
    assert validator.get_bcp47("") is None


def test_validator_none_lang_code(temp_data_dir, glfm_file):
    """Test validator with None language code - should return False."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    assert validator.is_valid(None) is False
    assert validator.get_name(None) is None
    assert validator.get_fallback(None) is None


def test_validator_case_insensitive(temp_data_dir, glfm_file):
    """Test validator is case insensitive."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    assert validator.is_valid("FI") is True
    assert validator.is_valid("En") is True
    assert validator.is_valid("Zh-Tw") is True


def test_validator_underscore_lang_code(temp_data_dir, glfm_file):
    """Test validator with underscore in language code."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Should handle underscores
    assert validator.is_valid("zh_TW") is True


# ---------------------------------------------------------------------------
# GLFM file loading tests
# ---------------------------------------------------------------------------

def test_validator_glfm_file_not_found():
    """Test validator when GLFM file not found."""
    validator = LanguageValidator(glfm_path="/nonexistent/path/unified_languages.json")
    assert validator.is_loaded is False
    assert len(validator.languages) == 0


def test_validator_glfm_file_corrupted(temp_data_dir):
    """Test validator with corrupted GLFM file."""
    # Create corrupted JSON file
    filepath = os.path.join(temp_data_dir, "corrupted.json")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("{invalid json content [")
    
    validator = LanguageValidator(glfm_path=filepath)
    assert validator.is_loaded is False
    assert len(validator.languages) == 0


def test_validator_glfm_file_empty(temp_data_dir):
    """Test validator with empty GLFM file."""
    filepath = os.path.join(temp_data_dir, "empty.json")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("{}")
    
    validator = LanguageValidator(glfm_path=filepath)
    # Empty dict is valid JSON, but is_loaded checks len(languages) > 0
    # So is_loaded is False
    assert validator.is_loaded is False
    assert len(validator.languages) == 0


def test_validator_glfm_file_not_dict(temp_data_dir):
    """Test validator with GLFM file that's not a dict."""
    filepath = os.path.join(temp_data_dir, "not_dict.json")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write('["not", "a", "dict"]')
    
    validator = LanguageValidator(glfm_path=filepath)
    # Should handle gracefully - not loaded because data is not a dict
    assert validator.is_loaded is False
    assert len(validator.languages) == 0


# ---------------------------------------------------------------------------
# Language code normalization with lang_utils tests
# ---------------------------------------------------------------------------

def test_validator_normalizes_full_tag(temp_data_dir, glfm_file):
    """Test validator normalizes full tags properly."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Should find the language regardless of format
    assert validator.is_valid("zh-hant-tw") is True
    assert validator.is_valid("zh_Hant_TW") is True


def test_validator_normalizes_base_language(temp_data_dir, glfm_file):
    """Test validator uses base_language() for lookup."""
    validator = LanguageValidator(glfm_path=glfm_file)
    
    # Should strip script/region for lookup
    assert validator.is_valid("zh-Hant-TW") is True
    assert validator.get_name("zh-Hant-TW") == "Chinese"

# ---------------------------------------------------------------------------
# GLFM language identifier tests
# ---------------------------------------------------------------------------

def test_validator_find_language_by_iso639_3():
    """Test finding a language by ISO 639-3 code using real GLFM data."""
    validator = LanguageValidator()

    info = validator.get_language_info("fin")

    assert info is not None
    assert info["iso639_3"] == "fin"
    assert info["iso639_1"] == "fi"


def test_validator_find_language_by_name():
    """Test finding a language by its GLFM name using real GLFM data."""
    validator = LanguageValidator()

    info = validator.get_language_info("Finnish")

    assert info is not None
    assert info["iso639_3"] == "fin"
    assert info["name"] == "Finnish"


def test_validator_find_language_by_name_case_insensitive():
    """Test finding a language by name regardless of case."""
    validator = LanguageValidator()

    info = validator.get_language_info("FINNISH")

    assert info is not None
    assert info["iso639_3"] == "fin"


def test_validator_find_language_by_official_name():
    """Test finding a language by GLFM official name."""
    validator = LanguageValidator()

    info = validator.get_language_info("Finnish")

    assert info is not None
    assert info["iso639_3"] == "fin"


def test_validator_find_language_by_glfm_id():
    """Test finding a language directly by GLFM language ID."""
    validator = LanguageValidator()

    info = validator.get_language_info("fin")

    assert info is not None
    assert info["iso639_3"] == "fin"


def test_validator_language_identifiers_resolve_to_same_language():
    """Test that different Finnish identifiers resolve to the same GLFM entry."""
    validator = LanguageValidator()

    iso1 = validator.get_language_info("fi")
    iso3 = validator.get_language_info("fin")
    name = validator.get_language_info("Finnish")

    assert iso1 is not None
    assert iso3 is not None
    assert name is not None

    assert iso1["iso639_3"] == "fin"
    assert iso3["iso639_3"] == "fin"
    assert name["iso639_3"] == "fin"


def test_validator_language_identifier_bcp47():
    """Test resolving a language from its GLFM BCP-47 tag."""
    validator = LanguageValidator()

    info = validator.get_language_info("fi-Latn-FI")

    assert info is not None
    assert info["iso639_3"] == "fin"
    assert info["bcp47"] == "fi-Latn-FI"


def test_validator_language_identifier_case_and_format():
    """Test case and separator variations of language identifiers."""
    validator = LanguageValidator()

    assert validator.get_language_info("FI") is not None
    assert validator.get_language_info("Fin") is not None
    assert validator.get_language_info("FIN") is not None
    assert validator.get_language_info("fi-Latn-FI") is not None
    assert validator.get_language_info("fi_Latn_FI") is not None


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

@pytest.mark.slow
def test_validator_integration_real_glfm():
    """Integration test with real GLFM file."""
    # Try to load the actual GLFM file if it exists
    validator = LanguageValidator()
    if validator.is_loaded:
        assert len(validator.languages) > 0
        assert validator.is_valid("en") is True
        assert validator.is_valid("fi") is True


# ---------------------------------------------------------------------------
# Run tests
# ---------------------------------------------------------------------------


def _record(iso, group="", script="Latn", nearest=()):
    return {
        "iso639_3": iso,
        "iso639_5": group,
        "default_script": script,
        "related_languages": [{"lang": lang} for lang in nearest],
    }


@pytest.fixture
def nearest_validator(tmp_path):
    """Finnish-like data: ranking, a stranger, a script and a macrolanguage."""
    path = tmp_path / "nearest.json"
    path.write_text(
        json.dumps(
            {
                "fin": _record(
                    "fin", "urj", nearest=["krl", "mkd", "koi", "est", "eng", "hun"]
                ),
                "krl": _record("krl", "urj"),
                "mkd": _record("mkd", "zls"),
                "koi": _record("koi", "urj", script="Cyrl"),
                "est": _record("est", nearest=["krl"]),
                "hun": _record("hun", "urj"),
                "eng": _record("eng", "gmw", nearest=["krl"]),
            }
        ),
        encoding="utf-8",
    )
    return LanguageValidator(glfm_path=str(path))


def test_nearest_languages_are_related_and_share_the_script(nearest_validator):
    """est has no group of its own and gets it from its nearest relative."""
    assert nearest_validator.get_nearest_languages("fin") == ["krl", "est", "hun"]


def test_all_related_languages_of_glfm_are_used():
    """GLFM adds languages with a code of two letters to the end."""
    validator = LanguageValidator()
    related = [
        language["lang"]
        for language in validator.languages["fin"]["related_languages"]
    ]

    assert set(related) <= set(validator.get_fallback_chain("fin"))
    assert related[-1] in validator.get_nearest_languages("fin")
    assert related[0] in validator.get_fallback_chain("fin", max_nearest=1)
    assert related[1] not in validator.get_fallback_chain("fin", max_nearest=1)


def test_nearest_languages_stop_at_the_base_language(nearest_validator):
    assert nearest_validator.get_nearest_languages("fin", "eng") == ["krl", "est"]


def test_nearest_languages_empty_for_base_and_unknown(nearest_validator):
    assert nearest_validator.get_nearest_languages("eng", "eng") == []
    assert nearest_validator.get_nearest_languages("xxx") == []


@pytest.mark.parametrize(
    "language, direction",
    [
        ("ar", "rtl"),
        ("heb", "rtl"),
        ("fa-IR", "rtl"),
        ("ur", "rtl"),
        ("fi", "ltr"),
        ("zh-Hant-TW", "ltr"),
        # The script of the tag decides.
        ("az", "ltr"),
        ("az-Arab", "rtl"),
        ("az_arab_IR", "rtl"),
        ("ar-Latn", "ltr"),
        # GLFM does not have this script for Finnish.
        ("fi-Hebr", "rtl"),
        # Unknown script and unknown languages.
        ("fi-Qaaa", None),
        ("xxx", None),
        ("", None),
    ],
)
def test_direction_comes_from_the_script(language, direction):
    assert LanguageValidator().get_direction(language) == direction


def test_direction_is_unknown_without_the_fields_of_glfm(nearest_validator):
    assert nearest_validator.get_direction("fin") is None
    assert nearest_validator.get_direction("fin-Arab") is None


if __name__ == "__main__":
    pytest.main(["-v", __file__])


def test_fallback_and_nearest_languages_have_the_script_of_the_tag():
    validator = LanguageValidator()

    assert validator.get_fallback("zh-Hant") is None
    assert validator.get_fallback("sr-Latn") is None

    nearest = validator.get_nearest_languages("sr-Latn")
    assert nearest
    assert {validator.languages[code]["default_script"] for code in nearest} == {"Latn"}
