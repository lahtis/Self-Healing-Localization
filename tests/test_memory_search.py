"""Tests for searching the translation memory. No network is used."""

import io
import json
from unittest.mock import MagicMock

import pytest

from shl.engine.translation.memory.memory_manager import (
    MemoryManager,
    StoredTranslation,
)
from shl.engine.translation.memory import private_mymemory
from shl.engine.translation.memory.private_mymemory import (
    MyMemoryHTTPError,
    PrivateMyMemoryBackend,
)


@pytest.fixture
def backend():
    """Backend that returns every stored memory, newest last."""
    backend = MagicMock(space_uuid="space-1")
    memories = []

    def add_memory(content, memory_type):
        memories.append(
            {
                "uuid": f"add-{len(memories)}",
                "content": content,
                "similarity": 0.9 - len(memories) / 10,
            }
        )

    backend.add_memory.side_effect = add_memory
    backend.search.side_effect = lambda **kwargs: list(memories)
    backend.memories = memories
    return backend


@pytest.fixture
def manager(backend):
    config = MagicMock()
    config.get_memory_settings.return_value = {"enabled": True}
    manager = MemoryManager(config_manager=config)
    manager._private_mymemory = backend
    return manager


def _store(manager, source, translated, target="fi", **options):
    manager.store_translation(source, translated, "en", target, **options)


def test_find_returns_everything_known_about_a_translation(manager):
    _store(manager, "Save the file", "Tallenna", style_id="s1", glossary="g1")

    assert manager.find_translations("save") == [
        StoredTranslation(
            source_text="Save the file",
            translated_text="Tallenna",
            source_lang="en",
            target_lang="fi",
            style_id="s1",
            glossary="g1",
            uuid="add-0",
            similarity=0.9,
        )
    ]


def test_find_filters_by_language_in_any_code_format(manager):
    _store(manager, "Save", "Tallenna")
    _store(manager, "Save", "Spara", target="sv")

    def texts(**languages):
        found = manager.find_translations("save", **languages)
        return [entry.translated_text for entry in found]

    assert texts() == ["Tallenna", "Spara"]
    assert texts(target_lang="swe") == ["Spara"]
    assert texts(source_lang="eng", target_lang="fin") == ["Tallenna"]
    assert texts(source_lang="fi") == []


def test_find_leaves_out_other_notes_and_respects_the_limit(manager, backend):
    backend.memories.append({"uuid": "note", "content": "Remember to save money"})
    _store(manager, "Save", "Tallenna")
    _store(manager, "Save as", "Tallenna nimellä")

    found = manager.find_translations("save", limit=1)

    assert [entry.source_text for entry in found] == ["Save"]


def test_found_entry_can_be_deleted(manager, backend):
    _store(manager, "Save", "Tallenna")
    _store(manager, "Save", "Talleta", glossary="g1")
    entry = manager.find_translations("save")[1]

    deleted = manager.delete_translation(
        entry.source_text,
        entry.source_lang,
        entry.target_lang,
        style_id=entry.style_id,
        glossary=entry.glossary,
    )

    assert deleted == 1
    backend.delete_memory.assert_called_once_with("add-1")


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": " "},
        {"query": "save", "limit": 0},
        {"query": "save", "target_lang": "not-a-language"},
    ],
)
def test_find_rejects_invalid_arguments(manager, backend, arguments):
    with pytest.raises(ValueError):
        manager.find_translations(**arguments)

    backend.search.assert_not_called()


def test_find_reports_a_failed_search(manager, backend):
    """An error must not look like an empty memory."""
    backend.search.side_effect = MyMemoryHTTPError("server error")

    with pytest.raises(MyMemoryHTTPError):
        manager.find_translations("save")


def test_find_returns_nothing_when_memory_is_disabled():
    config = MagicMock()
    config.get_memory_settings.return_value = {"enabled": False}

    assert MemoryManager(config_manager=config).find_translations("save") == []


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_text_with_several_lines_is_found_whole(manager, newline):
    source = newline.join(["Save", "", "the file"])
    _store(manager, source, "Tallenna\n\ntiedosto", glossary="g1")

    found = manager.search_translation(source, "en", "fi", glossary="g1")

    assert found == "Tallenna\n\ntiedosto"


def test_first_line_does_not_match_a_longer_text(manager):
    _store(manager, "Save\nthe file", "Tallenna\ntiedosto")

    assert manager.search_translation("Save", "en", "fi") is None


def test_field_name_inside_a_text_is_part_of_the_text(manager):
    _store(manager, "Note\nStyle: bold", "Huom\nGlossary: ei")

    found = manager.search_translation("Note\nStyle: bold", "en", "fi")

    assert found == "Huom\nGlossary: ei"


def test_exact_search_asks_for_enough_results(manager, backend):
    manager.search_translation("Save", "en", "fi")

    assert backend.search.call_args.kwargs["limit"] == 100


@pytest.mark.parametrize(
    "translated",
    ["Hei {nimi}", "Hei", "Hei {name} {name}"],
)
def test_stored_translation_with_wrong_placeholders_is_skipped(
    manager, translated
):
    _store(manager, "Hello {name}", translated)

    assert manager.search_translation("Hello {name}", "en", "fi") is None


def test_next_intact_translation_is_used_instead(manager):
    _store(manager, "{a} of {b}", "{a}/{c}")
    _store(manager, "{a} of {b}", "{b}:sta {a}")

    assert manager.search_translation("{a} of {b}", "en", "fi") == "{b}:sta {a}"


def test_placeholders_are_checked_with_the_syntax_of_the_request(manager):
    _store(manager, "Hello %NAME%", "Hei %NIMI%")

    def search(pattern):
        return manager.search_translation(
            "Hello %NAME%", "en", "fi", placeholder_pattern=pattern
        )

    assert search(None) == "Hei %NIMI%"
    assert search(r"%[A-Z]+%") is None


def test_broken_translation_can_still_be_found_and_deleted(manager, backend):
    _store(manager, "Hello {name}", "Hei")

    assert len(manager.find_translations("hello")) == 1
    assert manager.delete_translation("Hello {name}", "en", "fi") == 1


@pytest.mark.parametrize("length, fits", [(5_000, True), (50_000, False)])
def test_response_size_limit(monkeypatch, length, fits):
    """A hundred long texts fit, but the size is still limited."""
    results = [{"uuid": str(i), "content": "x" * length} for i in range(100)]

    class Response(io.BytesIO):
        status = 200

    monkeypatch.setattr(
        private_mymemory,
        "urlopen",
        lambda request, timeout: Response(
            json.dumps({"results": results}).encode()
        ),
    )
    backend = PrivateMyMemoryBackend(api_key="test-key", space_uuid="space-1")

    if fits:
        assert backend.search("x", "space-1", limit=100) == results
    else:
        with pytest.raises(MyMemoryHTTPError):
            backend.search("x", "space-1", limit=100)


@pytest.mark.parametrize(
    "source, translated",
    [
        ("<p>Save</p><p>Exit now</p>", "<p>Tallenna</p><p>Poistu"),
        ("<p>Save</p>", "<p>Tallenna</p"),
        ("<p>Save</p>", "Tallenna"),
        ("SHL", '<g id="6">@SHL</g>'),
        ('<a href="/a">Save</a>', '<a href="/b">Tallenna</a>'),
    ],
)
def test_stored_translation_with_wrong_html_tags_is_skipped(
    manager, source, translated
):
    _store(manager, source, translated)

    assert manager.search_translation(source, "en", "fi") is None


@pytest.mark.parametrize(
    "source, translated",
    [
        ("<b>Save</b> the <i>file</i>", "<i>Tiedoston</i> <b>tallennus</b>"),
        ("Line<br/>break", "Rivin<br/>vaihto"),
        ("if a < b & c > d", "jos a < b & c > d"),
    ],
)
def test_stored_translation_with_the_same_html_tags_is_used(
    manager, source, translated
):
    _store(manager, source, translated)

    assert manager.search_translation(source, "en", "fi") == translated


def test_next_translation_with_intact_html_is_used_instead(manager):
    _store(manager, "<p>Save</p>", "<p>Tall")
    _store(manager, "<p>Save</p>", "<p>Tallenna</p>")

    assert (
        manager.search_translation("<p>Save</p>", "en", "fi")
        == "<p>Tallenna</p>"
    )


@pytest.mark.parametrize("target", ["zh-Hant", "zh-Hant-TW"])
def test_translation_in_another_script_is_not_used(manager, target):
    _store(manager, "File", "simplified", target="zh-CN")

    assert manager.search_translation("File", "en", target) is None
    assert manager.search_translation("File", "en", "zho") == "simplified"

    _store(manager, "File", "traditional", target=target)

    assert manager.search_translation("File", "en", target) == "traditional"
    assert manager.search_translation("File", "en", "zh-Hans") == "simplified"


@pytest.mark.parametrize("target", ["en-GB", "en-US", "eng"])
def test_translation_is_used_in_every_region_of_a_language(manager, target):
    manager.store_translation("Tallenna", "Save", "fi", "en")

    assert manager.search_translation("Tallenna", "fi", target) == "Save"
