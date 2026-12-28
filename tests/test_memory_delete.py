"""Tests for deleting translations from MyMemory.dev. No network is used."""

from unittest.mock import MagicMock

import pytest

from shl.engine.translation.memory import private_mymemory
from shl.engine.translation.memory.memory_manager import MemoryManager
from shl.engine.translation.memory.private_mymemory import (
    MyMemoryHTTPError,
    MyMemoryNotFoundError,
    MyMemoryValidationError,
    PrivateMyMemoryBackend,
)
from shl.utils.safe_http_common import SafeHTTPError

PAIR = {"source_text": "Save", "source_lang": "en", "target_lang": "fi"}


def _entry(uuid, source="Save", target="fi", style="", glossary=""):
    content = (
        f"Source language: en\nTarget language: {target}\n"
        f"Source: {source}\nTranslation: Tallenna\nStyle: {style}"
    )
    if glossary:
        content += f"\nGlossary: {glossary}"
    return {"uuid": uuid, "content": content}


@pytest.fixture
def backend():
    return MagicMock(space_uuid="space-1")


@pytest.fixture
def manager(backend):
    config = MagicMock()
    config.get_memory_settings.return_value = {"enabled": True}
    manager = MemoryManager(config_manager=config)
    manager._private_mymemory = backend
    return manager


def _deleted(backend):
    return {call.args[0] for call in backend.delete_memory.call_args_list}


def test_only_exact_matches_are_deleted(manager, backend):
    backend.search.return_value = [
        _entry("match-1"),
        _entry("match-2"),
        _entry("other-text", source="Save as"),
        _entry("other-language", target="sv"),
        _entry("other-style", style="style-1"),
        _entry("other-glossary", glossary="g1"),
        {"uuid": "not-shl", "content": "Remember to save money"},
    ]

    assert manager.delete_translation(**PAIR) == 2
    assert _deleted(backend) == {"match-1", "match-2"}
    backend.search.assert_called_once_with(
        query="Save", space_uuid="space-1", limit=100
    )


def test_style_and_glossary_select_the_entry(manager, backend):
    backend.search.return_value = [
        _entry("plain"),
        _entry("styled", style="s1", glossary="g1"),
    ]

    assert manager.delete_translation(style_id="s1", glossary="g1", **PAIR) == 1
    assert _deleted(backend) == {"styled"}


def test_already_deleted_entry_is_not_an_error(manager, backend):
    backend.search.return_value = [_entry("gone")]
    backend.delete_memory.side_effect = MyMemoryNotFoundError("not found")

    assert manager.delete_translation(**PAIR) == 0


def test_failed_deletion_is_reported(manager, backend):
    """The caller must not believe that the entry is gone."""
    backend.search.return_value = [_entry("match")]
    backend.delete_memory.side_effect = MyMemoryHTTPError("server error")

    with pytest.raises(MyMemoryHTTPError):
        manager.delete_translation(**PAIR)


def test_nothing_is_deleted_when_memory_is_disabled():
    config = MagicMock()
    config.get_memory_settings.return_value = {"enabled": False}

    assert MemoryManager(config_manager=config).delete_translation(**PAIR) == 0


@pytest.fixture
def requests(monkeypatch):
    """Record HTTP requests and answer them with success."""
    sent = []

    def fake_urlopen(request, timeout):
        sent.append(request)
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        return response

    monkeypatch.setattr(private_mymemory, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        private_mymemory,
        "read_limited_response",
        lambda response, limit: b'{"success": true}',
    )
    return sent


def test_delete_request(requests):
    result = PrivateMyMemoryBackend(api_key="test-key").delete_memory("add-1-Zt8")

    assert result == {"success": True}
    assert [(r.get_method(), r.full_url, r.data) for r in requests] == [
        ("DELETE", "https://api.mymemory.dev/v1/memories/add-1-Zt8", None)
    ]


def test_uuid_cannot_reach_another_endpoint(requests):
    PrivateMyMemoryBackend(api_key="test-key").delete_memory("../spaces/x?a=1")

    assert requests[0].full_url.endswith("/v1/memories/..%2Fspaces%2Fx%3Fa%3D1")


@pytest.mark.parametrize("uuid", ["", "  ", ".", "..", None])
def test_uuid_is_required(requests, uuid):
    with pytest.raises(ValueError):
        PrivateMyMemoryBackend(api_key="test-key").delete_memory(uuid)

    assert requests == []


def test_missing_memory_raises_not_found(monkeypatch):
    def fake_urlopen(request, timeout):
        error = SafeHTTPError("not found")
        error.status_code = 404
        error.response_body = b'{"error": "Memory not found"}'
        raise error

    monkeypatch.setattr(private_mymemory, "urlopen", fake_urlopen)

    with pytest.raises(MyMemoryNotFoundError):
        PrivateMyMemoryBackend(api_key="test-key").delete_memory("gone")


@pytest.fixture
def space_backend(monkeypatch):
    """Backend whose listing answer can be set with .listing."""
    backend = PrivateMyMemoryBackend(api_key="test-key", space_uuid="space-1")
    backend.listing = {"items": [], "total": 0}
    backend.sent = []

    def fake_request(method, endpoint, **kwargs):
        backend.sent.append((method, endpoint))
        return backend.listing if method == "GET" else {"success": True}

    monkeypatch.setattr(backend, "_request", fake_request)
    return backend


def test_empty_space_is_deleted(space_backend):
    space_backend.delete_space("space-1")

    assert space_backend.sent == [
        ("GET", "/memories?spaceId=space-1&limit=1"),
        ("DELETE", "/spaces/space-1"),
    ]
    assert space_backend.space_uuid is None


def test_deleting_another_space_keeps_the_current_one(space_backend):
    space_backend.delete_space("space-2")

    assert space_backend.space_uuid == "space-1"


@pytest.mark.parametrize(
    "listing",
    [
        {"items": [{}], "total": 5},
        {"items": [{}], "total": 0},
        {"items": []},
        {},
    ],
)
def test_space_is_kept_unless_it_is_known_to_be_empty(space_backend, listing):
    space_backend.listing = listing

    with pytest.raises(MyMemoryValidationError):
        space_backend.delete_space("space-1")

    assert [method for method, _ in space_backend.sent] == ["GET"]
    assert space_backend.space_uuid == "space-1"


@pytest.mark.parametrize("uuid", ["", " ", "..", None])
def test_space_uuid_is_required(space_backend, uuid):
    with pytest.raises(ValueError):
        space_backend.delete_space(uuid)

    assert space_backend.sent == []
