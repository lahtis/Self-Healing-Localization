"""The user's own words and translations."""

import sqlite3
import threading
from collections import Counter

import pytest

import shl
from shl.cli import main
from shl.engine import LocalizationEngine
from shl.engine.translation import glossary, router
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    NoTranslationError,
)
from shl.engine.translation.glossary import Glossary, find_words
from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.processor import TranslationProcessor


def words_in(text, *words):
    return [text[start:end] for start, end in find_words(text, words)]


def process(text, answer, *words):
    """Translate with a service that answers with answer(text)."""
    sent = []

    def translate(request):
        sent.append(request.text)
        return answer(request.text)

    request = TranslationRequest(text, "en", "fi", keep_words=words)
    return TranslationProcessor(translate).process(request).text, sent


# ----------------------------------------------------------------------
# Finding the words
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "words", "found"),
    [
        ("Open Word and word", ["Word"], ["Word"]),
        ("Passwords and Wordpad", ["Word"], []),
        ("Word_1 Word2 Word", ["Word"], ["Word"]),
        ("Visual Studio Code", ["Visual Studio", "Visual Studio Code"],
         ["Visual Studio Code"]),
        ("(Slack), Slack!", ["Slack"], ["Slack", "Slack"]),
        ("C++ and .NET", ["C++", ".NET"], ["C++", ".NET"]),
        ("打开Slack文件", ["Slack"], ["Slack"]),
        ("打开文件", ["文件"], ["文件"]),
        ("", ["Slack"], []),
        ("Slack", [""], []),
    ],
)
def test_finds_whole_words(text, words, found):
    assert words_in(text, *words) == found


# ----------------------------------------------------------------------
# Words that are not translated
# ----------------------------------------------------------------------


def test_inflected_word_is_accepted():
    text, sent = process("Copy to Slack", lambda _: "Kopioi Slackiin", "Slack")

    assert text == "Kopioi Slackiin"
    assert len(sent) == 1


def test_lost_word_is_protected():
    def answer(text):
        return text.replace("Sign in to", "Kirjaudu:").replace("Signal", "signaali")

    text, sent = process("Sign in to Signal", answer, "Signal")

    assert text == "Kirjaudu: Signal"
    assert len(sent) == 2
    assert "Signal" not in sent[1]


def test_placeholder_and_word_are_both_kept():
    def answer(text):
        return text.replace("Send", "Lähetä").replace("Signal", "signaali")

    text, _ = process("Send {name} Signal", answer, "Signal", "name")

    assert text == "Lähetä {name} Signal"


def test_every_occurrence_is_kept():
    def answer(text):
        return text.replace("Signal", "signaali", 1).replace("or", "tai")

    assert process("Signal or Signal", answer, "Signal")[0] == "Signal tai Signal"


def test_next_service_is_used_when_the_word_is_lost_again():
    with pytest.raises(NoTranslationError):
        process("Sign in to Signal", lambda _: "Kirjaudu", "Signal")


def test_only_the_lost_html_part_is_translated_again():
    def answer(text):
        return {"Open": "Avaa", "Signal": "signaali"}.get(text.strip(), text)

    text, sent = process("<p>Open <b>Signal</b></p>", answer, "Signal")

    assert text == "<p>Avaa <b>Signal</b></p>"
    assert [part.strip() for part in sent] == ["Open"]


# ----------------------------------------------------------------------
# Database
# ----------------------------------------------------------------------


def test_reading_does_not_create_the_file():
    assert shl.get_glossary() == {"kept_words": [], "translations": []}
    assert not glossary.GLOSSARY_FILE.exists()


def test_languages_are_the_same_in_every_form():
    shl.add_translation("Branch", "Haara", "fi-FI", "en")

    assert shl.get_own_translation("Branch", "fin", "en") == "Haara"
    assert shl.get_own_translation("Branch", "fi", "en-GB") == "Haara"
    assert shl.get_own_translation("Branch", "sv", "en") is None


def test_scripts_are_different_languages():
    shl.add_translation("Branch", "分支", "zh", "en")

    assert shl.get_own_translation("Branch", "zh-CN", "en") == "分支"
    assert shl.get_own_translation("Branch", "zh-Hant", "en") is None


def test_spaces_around_the_text_stay():
    shl.add_translation(" Branch ", " Haara ", "fi", "en")

    assert shl.get_own_translation(" Branch\n", "fi", "en") == " Haara\n"
    assert shl.get_own_translation("branch", "fi", "en") is None
    assert shl.get_own_translation("  ", "fi", "en") is None


@pytest.mark.parametrize(
    ("text", "translation"),
    [("", "x"), ("x", " "), ("Saved: {}", "Tallennettu"), ("<b>A</b>", "B")],
)
def test_wrong_translation_is_refused(text, translation):
    with pytest.raises(ValueError):
        shl.add_translation(text, translation, "fi", "en")


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Create a new branch", ["Branch"]),
        ("Branches", []),
        ("Delete {branch}", []),
        ("Branch name of the file", ["Branch name", "File"]),
        ("<b>File</b>", ["File"]),
        ("Open", []),
    ],
)
def test_finds_the_translated_words_of_a_text(text, found):
    for word in ("Branch", "Branch name", "File"):
        shl.add_translation(word, f"fi {word}", "fi", "en")

    words = router._glossary.find_translations(text, "fin", "eng")
    assert words == {word: f"fi {word}" for word in found}
    assert not router._glossary.find_translations(text, "swe", "eng")


def test_unknown_language_is_refused_when_adding():
    with pytest.raises(ValueError, match="klingon"):
        shl.keep_word("Slack", "klingon")

    shl.add_translation("Branch", "Haara", "fi", "en")
    assert shl.get_own_translation("Branch", "klingon", "en") is None


def test_remove_one_language_or_all():
    shl.add_translation("Branch", "Haara", "fi", "en")
    shl.add_translation("Branch", "Gren", "sv", "en")
    shl.keep_word("Branch")

    assert shl.remove_from_glossary("Branch", "sv") == 1
    assert shl.remove_from_glossary("Branch") == 2
    assert shl.remove_from_glossary("Branch") == 0


def test_change_of_another_program_is_seen():
    shl.keep_word("Slack")
    assert len(shl.get_glossary()["kept_words"]) == 1

    # Another program has its own object.
    for number in range(20):
        Glossary().keep_word(f"Word{number}")
        assert len(shl.get_glossary()["kept_words"]) == number + 2


def test_threads_can_add_at_the_same_time():
    threads = [
        threading.Thread(target=Glossary().keep_word, args=(f"W{number}",))
        for number in range(12)
    ]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(shl.get_glossary()["kept_words"]) == 12


def test_broken_file_is_reported_once_and_not_overwritten(caplog):
    content = b"not a database" * 100
    glossary.GLOSSARY_FILE.write_bytes(content)

    for _ in range(3):
        assert shl.get_own_translation("Branch", "fi", "en") is None

    assert sum("cannot be used" in line for line in caplog.messages) == 1

    with pytest.raises(sqlite3.Error):
        shl.keep_word("Slack")

    assert glossary.GLOSSARY_FILE.read_bytes() == content


# ----------------------------------------------------------------------
# Router and engine
# ----------------------------------------------------------------------


@pytest.fixture
def service(monkeypatch):
    """A service that translates every word wrong. Counts what is sent."""
    sent = Counter()

    class Adapter:
        def __init__(self, **_):
            pass

        def translate(self, request):
            sent[request.text] += 1
            return request.text.replace("Signal", "signaali").replace("Open", "Avaa")

    class NoMemory:
        def search_translation(self, **_):
            return None

        def store_translation(self, **_):
            return True

    monkeypatch.setattr(router, "LibreTranslateAdapter", Adapter)
    monkeypatch.setattr(router, "get_provider_priority", lambda **_: ["libretranslate"])
    monkeypatch.setattr(router, "get_provider_retry", lambda _: 1)
    monkeypatch.setattr(
        router, "_require_provider_codes", lambda request, *_: ("en", "fi")
    )
    monkeypatch.setattr(router, "_memory_manager", NoMemory())
    monkeypatch.setattr(
        router, "_translation_cache", shl.TranslationCache(persist=False)
    )
    return sent


def translate(text, **options):
    return router.translate_text_with_metadata(text, "fi", "en", **options)


def test_own_translation_needs_no_service(service):
    shl.add_translation("Branch", "Haara", "fi", "en")
    result = translate("Branch")

    assert (result.translated_text, result.source) == ("Haara", "glossary")
    assert not service


@pytest.mark.parametrize(
    "text", ["Signal", "Signal {version}", "<b>Signal</b>", "Signal, Slack!"]
)
def test_text_of_kept_words_needs_no_service(service, text):
    shl.keep_word("Signal")
    shl.keep_word("Slack")
    result = translate(text)

    assert (result.translated_text, result.source) == (text, "glossary")
    assert not service


def test_new_word_replaces_the_cached_translation(service):
    assert translate("Open Signal").translated_text == "Avaa signaali"
    assert translate("Open Signal").source == "cache"

    shl.keep_word("Signal")

    assert translate("Open Signal").translated_text == "Avaa Signal"
    assert translate("Open Signal").source == "cache"


def test_other_words_do_not_empty_the_cache(service):
    translate("Open Signal")
    shl.keep_word("Slack")

    assert translate("Open Signal").source == "cache"


def test_word_of_another_language_is_translated(service):
    shl.keep_word("Signal", "sv")

    assert translate("Open Signal").translated_text == "Avaa signaali"


def test_words_can_be_given_in_the_request(service):
    request = TranslationRequest("Open Signal", "en", "fi", keep_words=("Signal",))

    assert translate("Open Signal", request=request).translated_text == "Avaa Signal"


def test_signature_without_words_is_the_old_one():
    assert TranslationRequest("a", "en", "fi").glossary_signature == ""
    assert (
        TranslationRequest("a", "en", "fi", glossary={"a": "b"}).glossary_signature
        == '[null, {"a": "b"}]'
    )


@pytest.fixture
def unsupported(monkeypatch):
    calls = []

    def fail(**options):
        calls.append(options["text"])
        raise LanguageNotSupportedError("no")

    monkeypatch.setattr("shl.engine.core.translate_text", fail)
    return calls


def test_engine_uses_the_glossary_without_a_service(unsupported):
    engine = LocalizationEngine(
        lang_code="fi", base_lang="en", config={"m_translation_enabled": True}
    )
    shl.add_translation("Branch", "Haara", "fi", "en")

    assert engine.ui_text("other", "Other") == "Other"
    assert engine.ui_text("branch", "Branch") == "Haara"
    assert engine.ui_localizer.get_text("branch", fallback=False) == "Haara"
    assert unsupported == ["Other"]


def test_preload_uses_the_glossary_without_a_service(unsupported, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "app.py").write_text(
        'ui_text("a", "Other")\nui_text("b", "Branch")\nui_text("c", "Third")\n'
    )
    engine = LocalizationEngine(
        lang_code="fi", base_lang="en", config={"m_translation_enabled": True}
    )
    shl.add_translation("Branch", "Haara", "fi", "en")
    list(engine.preload(source_path=source))

    assert engine.ui_localizer.get_text("b", fallback=False) == "Haara"
    assert unsupported == ["Other"]


# ----------------------------------------------------------------------
# Command
# ----------------------------------------------------------------------


def test_command(capsys):
    assert main(["glossary"]) == 0
    assert "empty" in capsys.readouterr().out

    assert main(["glossary", "keep", "Slack"]) == 0
    assert main(["glossary", "add", "Branch", "Haara", "fi", "--from", "en"]) == 0
    out = capsys.readouterr().out
    assert "Slack  in all languages" in out
    assert "English (eng) -> Finnish (fin):\n  Branch -> Haara" in out

    assert main(["glossary", "remove", "Slack"]) == 0
    assert main(["glossary", "remove", "Slack"]) == 1
    assert main(["glossary", "keep", "Slack", "klingon"]) == 2
    error = capsys.readouterr().err
    assert "klingon" in error
    assert "shl languages" in error


def test_command_does_not_guess_the_language_of_the_text(monkeypatch, capsys):
    monkeypatch.setattr("shl.glossary_cli.load_settings", dict)

    assert main(["glossary", "add", "Haara", "Branch", "en"]) == 2
    assert "--from" in capsys.readouterr().err
    assert shl.get_glossary()["translations"] == []
