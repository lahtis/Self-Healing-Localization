"""The GLFM data of a language for programs, and the remarks of shl audit."""

from datetime import date, datetime, time

import pytest

from shl import LanguageValidator
from shl.audit.remarks import find_remarks
from shl.audit.texts import AuditText
from shl.date_format import format_pattern
from shl.engine import LocalizationEngine


@pytest.fixture(scope="module")
def languages():
    return LanguageValidator()


def remark(language, translation, text="Save"):
    return find_remarks(AuditText("key", text, translation, "eng", language))


def test_alphabet(languages):
    alphabet = languages.get_alphabet("fi")

    assert alphabet["letters"][-3:] == ["å", "ä", "ö"]
    assert "õ" in alphabet["other_letters"]
    assert alphabet["index_letters"][0] == "A"


def test_script_chooses_the_alphabet(languages):
    assert "ж" in languages.get_alphabet("sr")["letters"]
    assert "ž" in languages.get_alphabet("sr-Latn")["letters"]


def test_locale_without_a_script_can_have_another_script(languages):
    """The data of Northern Uzbek is in uz-Cyrl, and uz is in Latin."""
    info = languages.get_language_info("uzn")

    assert (info["default_script"], info["alphabet_locale"]) == ("Cyrl", "uz-Cyrl")
    assert "ж" in languages.get_alphabet("uzn")["letters"]
    assert languages.find_locales("uzn", "alphabets", "alphabet_locale").keys() == {
        "uz-Cyrl"
    }


@pytest.mark.parametrize(
    "language, date, time",
    [
        ("fi", "d.M.y", "H.mm"),
        ("fin", "d.M.y", "H.mm"),
        ("en-GB", "dd/MM/y", "HH:mm"),
        ("en", "M/d/yy", "h:mm\u202fa"),
        ("zh-Hant-HK", "d/M/y", "ah:mm"),
    ],
)
def test_dates_and_times(languages, language, date, time):
    assert languages.get_date_formats(language)["short"] == date
    assert languages.get_time_formats(language)["short"] == time


@pytest.mark.parametrize(
    "language, length, expected",
    [
        ("fi", "short", "1.2.2026"),
        ("sv", "short", "2026-02-01"),
        ("en-GB", "short", "01/02/2026"),
        ("en", "short", "2/1/26"),
        ("hu", "short", "2026. 02. 01."),
        ("ja", "long", "2026年2月1日"),
        # These need the name of a month, or Roman numbers.
        ("fi", "long", None),
        ("haw", "short", None),
        # GLFM has no forms for these, so they are written as in the region.
        ("sma", "short", "2026-02-01"),
        ("sma-SE", "short", "2026-02-01"),
        ("sma-NO", "short", "01.02.2026"),
        ("sms", "short", "1.2.2026"),
        # The words of another language are not borrowed.
        ("ain", "long", None),
        ("sma-QQ", "short", None),
        ("qqq", "short", None),
    ],
)
def test_date_is_written_by_the_rules(languages, language, length, expected):
    assert languages.format_date(date(2026, 2, 1), language, length) == expected


def test_short_date_can_be_written_in_every_language(languages):
    for language, info in languages.languages.items():
        if languages.get_date_formats(language).get("short") and language != "haw":
            assert languages.format_date(date(2026, 2, 1), language), info["name"]


def test_time_is_written_by_the_rules(languages):
    assert languages.format_time(time(9, 5), "fi") == "9.05"
    assert languages.format_time(datetime(2026, 2, 1, 9, 5, 7), "sv", "medium") == "09:05:07"
    # AM and PM are not in GLFM.
    assert languages.format_time(time(9, 5), "en") is None


def test_borrowed_form_is_not_a_rule_of_the_language(languages):
    assert languages.format_time(time(9, 5), "sms") == "9.05"
    assert languages.get_date_formats("sms") == {}
    # The audit does not know the right form.
    assert remark("sms", "12/31/2026") == []


def test_rule_tells_whose_it_is(languages):
    own = languages.get_date_rule("fi")
    borrowed = languages.get_date_rule("sms", "long")

    assert (own.pattern, own.language, own.is_borrowed) == ("d.M.y", "fin", False)
    assert borrowed.pattern == "d. MMMM y"
    assert (borrowed.language, borrowed.is_borrowed) == ("fin", True)
    assert languages.get_time_rule("sms").pattern == "H.mm"
    assert languages.get_date_rule("haw").numbers == "M=romanlow"


@pytest.mark.parametrize(
    "language, length", [("qqq", "short"), ("sma-QQ", "short"), ("ain", "long")]
)
def test_rule_can_be_unknown(languages, language, length):
    """The long form of Japanese has words, so Ainu does not get it."""
    assert languages.get_date_rule(language, length) is None


def test_own_form_that_needs_a_word_is_not_replaced(languages):
    assert languages.get_date_formats("smn")["long"]
    assert languages.format_date(date(2026, 2, 1), "smn", "long") is None


def test_own_form_of_another_region_is_not_used(languages):
    """GLFM has the form of Northern Sami only in Finland."""
    assert languages.format_date(date(2026, 2, 1), "se-FI") == "01.02.2026"
    assert languages.format_date(date(2026, 2, 1), "se-SE") == "2026-02-01"
    assert languages.get_date_formats("se") == {}


def test_unknown_length_is_an_error(languages):
    with pytest.raises(ValueError, match="short"):
        languages.format_date(date(2026, 2, 1), "fi", "tiny")


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("d 'de' M 'o''clock' ''", "1 de 2 o'clock '"),
        ("yyyyyy yy", "002026 26"),
        ("hh:mm K k", "12:05 0 24"),
        ("MMM", None),
        ("G y", None),
    ],
)
def test_patterns(pattern, expected):
    assert format_pattern(pattern, datetime(2026, 2, 1, 0, 5)) == expected


def test_date_has_no_time():
    assert format_pattern("H.mm", date(2026, 2, 1)) is None
    assert format_pattern("d.M.", time(9, 5)) is None


def test_other_data(languages):
    assert languages.get_native_name("fi") == "suomi"
    assert languages.get_quotation_marks("fr")["start"] == "«"
    assert "?" in languages.get_punctuation_marks("fi")
    assert languages.get_plural_rules("pl")["cardinal"].keys() == {
        "one", "few", "many", "other",
    }
    assert languages.get_scripts("az")[0] == "Latn"
    assert languages.get_script_properties("az")["has_case"] is True
    assert languages.get_script_properties("az-Arab")["direction"] == "rtl"
    assert languages.get_region_language("se") == "nob"


def test_plural_rules_are_the_same_in_another_script(languages):
    assert languages.get_plural_rules("sr-Latn") == languages.get_plural_rules("sr")


@pytest.mark.parametrize("language", ["qqq", "", "akk-Xsux"])
def test_unknown_data_is_empty(languages, language):
    assert languages.get_native_name(language) is None
    assert languages.get_region_language("qqq") is None

    for name in (
        "alphabet", "quotation_marks", "punctuation_marks",
        "date_formats", "time_formats", "plural_rules",
    ):
        assert not getattr(languages, f"get_{name}")(language)


def test_program_cannot_change_the_data(languages):
    languages.get_date_formats("fi").clear()
    languages.get_quotation_marks("fi").clear()
    languages.get_plural_rules("fi")["cardinal"].clear()
    languages.get_scripts("fi").clear()

    assert languages.get_date_formats("fi")
    assert languages.get_quotation_marks("fi")
    assert languages.get_plural_rules("fi")["cardinal"]
    assert languages.get_scripts("fi")


def test_engine_gives_the_data_of_the_active_language(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    engine = LocalizationEngine(base_lang="eng", lang_code="fin")

    assert "ä" in engine.get_alphabet()["letters"]
    assert engine.get_date_formats()["short"] == "d.M.y"
    assert engine.get_time_formats()["short"] == "H.mm"
    assert engine.get_quotation_marks()["start"] == "”"
    assert engine.format_date(date(2026, 12, 31)) == "31.12.2026"
    assert engine.format_time(time(14, 5)) == "14.05"
    assert engine.get_date_rule("long").pattern == "d. MMMM y"
    assert engine.get_time_rule().pattern == "H.mm"

    engine.set_language("fra")
    assert engine.get_quotation_marks()["start"] == "«"


@pytest.mark.parametrize(
    "language, translation, expected",
    [
        ("fin", "Kihti ei saa enam rohkem langetada õ", "foreign words and names. Stand"),
        ("glg", "Opções", "ç, õ only in foreign words and names. Portuguese has them"),
        ("smn", "Файл", "Inari Sami is not written with"),
        # GLFM has no alphabet for this one.
        ("sje", "Файл", "Pite Sami is not written with"),
        ("zho-Hant", "我们", "Chinese (Hant) is not written with 们"),
        ("swe", "«Öppna»", "The quotation marks of Swedish are"),
        ("fin", "Päivä 12/31/2026", "is written 31.12.2026, not 12/31/2026"),
        # It can be in February or in March.
        ("fin", "Päivä 02/03/2026", "is written as d.M.y, not 02/03/2026"),
        ("fra", "le 12/31/2026", "is written 31/12/2026, not 12/31/2026"),
    ],
)
def test_unusual_writing_is_told(language, translation, expected):
    found = remark(language, translation)

    assert len(found) == 1
    assert expected in found[0]


@pytest.mark.parametrize(
    "language, translation",
    [
        ("fin", 'Tallenna "työ" 31.12.2026'),
        ("fin", "Versio 1.2.3 ja 1.2.2026.4, 2026-12-31"),
        ("fra", "L’été « 31/12/2026 »"),
        ("hun", "2026. 12. 31."),
        ("ara", "٣١/١٢/٢٠٢٦"),
        ("jpn", "保存する 2026/12/31"),
        ("zho-Hant", "儲存檔案"),
        ("srp-Latn", "Sačuvaj"),
        ("tur", "İptal ışık"),
        ("sma", "Vöörhkede"),
    ],
)
def test_usual_writing_is_not_told(language, translation):
    assert remark(language, translation) == []


def test_letters_of_the_original_text_are_not_told():
    assert remark("fin", "Avaa Ørsted", "Open Ørsted") == []
