"""SHL remembers which service made each translation."""

import sqlite3
import threading

import pytest

from shl.audit import database, get_translation_service, origins
from shl.audit.origins import TranslationOrigins
from shl.engine.translation import add_translation, router
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.exceptions import ServiceUnavailableError


@pytest.fixture
def translate(monkeypatch):
    """Translate with a service that answers as told."""

    class Memory:
        stored = None

        def search_translation(self, **_):
            return self.stored

        def store_translation(self, **_):
            pass

    memory = Memory()
    monkeypatch.setattr(router, "_memory_manager", memory)
    monkeypatch.setattr(router, "_translation_cache", TranslationCache(persist=False))
    monkeypatch.setattr(origins, "_origins", TranslationOrigins())
    monkeypatch.setattr(router, "detect_language", lambda *_, **__: [])
    monkeypatch.setattr(router, "get_provider_priority", lambda **_: ["google"])
    monkeypatch.setattr(router, "_counted", lambda *_: None)

    def run(text, answer, target="fi", source="en"):
        def reply(*_):
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(router, "_translate_with_processor", reply)
        return router.translate_text_with_metadata(
            text, target, source, google_api_key="test", max_retries=1, retry_delay=0
        )

    run.memory = memory
    return run


def service(text, answer, target="fi", source="en"):
    return get_translation_service(text, answer, target, source)


def test_service_is_remembered(translate):
    translate("Open", "Avaa")

    assert service("Open", "Avaa") == "google"
    assert service("Open", "Avaa", "fin", "en-GB") == "google"


def test_other_translations_are_not_known(translate):
    translate("Open", "Avaa")

    assert service("Open", "Avaa se") is None  # corrected by hand
    assert service("Close", "Avaa") is None
    assert service("Open", "Avaa", "sv") is None
    assert service("Open", "Avaa", "fi", "de") is None
    assert service("Open", "Avaa", "klingon") is None


def test_scripts_are_different_languages(translate):
    translate("Open", "打開", "zh-Hant")

    assert service("Open", "打開", "zh-Hant") == "google"
    assert service("Open", "打開", "zh") is None


def test_same_word_has_a_service(translate):
    translate("Radio", "Radio")

    assert service("Radio", "Radio") == "google"


def test_service_is_known_also_when_the_text_comes_from_the_cache(translate):
    translate("Open", "Avaa")
    result = translate("Open", ServiceUnavailableError("down"))

    assert result.source == "cache"
    assert service("Open", result.translated_text) == "google"


def test_failure_glossary_and_memory_have_no_service(translate):
    with pytest.raises(ServiceUnavailableError):
        translate("Open", ServiceUnavailableError("down"))

    add_translation("Branch", "Haara", "fi", "en")
    translate("Branch", "Oksa")
    translate.memory.stored = "Sulje"
    translate("Close", "Kiinni")

    assert service("Branch", "Haara") is None
    assert service("Close", "Sulje") is None
    assert not database.AUDIT_FILE.exists()


def test_last_service_stays():
    store = TranslationOrigins()
    store.save("Open", "Avaa", "fin", "eng", "deepl")
    store.save("Open", "Avaa", "fin", "eng", "local")

    assert store.get("Open", "Avaa", "fin", "eng") == "local"


def test_file_has_no_texts(translate):
    translate("Secret plan", "Salainen suunnitelma")
    content = database.AUDIT_FILE.read_bytes()

    assert b"google" in content
    assert b"Secret" not in content
    assert b"Salainen" not in content


def test_reading_does_not_create_the_file():
    assert TranslationOrigins().get("Open", "Avaa", "fin", "eng") is None
    assert not database.AUDIT_FILE.exists()


def test_broken_file_does_not_prevent_translating(translate, caplog):
    database.AUDIT_FILE.write_text("This is not a database. " * 50)

    assert translate("Open", "Avaa").translated_text == "Avaa"
    assert translate("Close", "Sulje").translated_text == "Sulje"
    assert service("Open", "Avaa") is None
    assert sum("cannot be used" in line for line in caplog.messages) == 1


def test_many_threads_and_programs_can_save():
    def save(name):
        store = TranslationOrigins()
        for number in range(10):
            store.save(f"{name} {number}", "x", "fin", "eng", "deepl")

    threads = [threading.Thread(target=save, args=(name,)) for name in "abcd"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    connection = sqlite3.connect(database.AUDIT_FILE)
    assert connection.execute("SELECT count(*) FROM origins").fetchone() == (40,)
    connection.close()
