"""Several threads can translate at the same time."""

import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from shl.engine.translation import local_languages_cache
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.memory import memory_manager
from shl.engine.translation.memory.memory_manager import MemoryManager
from shl.engine.translation.providers.deepl_registry import DeepLRegistry
from shl.engine.translation.providers.libretranslate_community import (
    LibreTranslateCommunityRegistry,
)
from shl.engine.translation.providers.local_translator_registry import (
    LocalRegistry,
)
from shl.engine.translation.providers.microsoft_registry import MicrosoftRegistry
from shl.language_validator import LanguageValidator

THREADS = 8


@pytest.fixture(autouse=True)
def switch_threads_often():
    """Make Python change the thread as often as it can."""
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(interval)


def run(work, times):
    """Run the work in all threads at once, and raise their errors."""
    start = threading.Barrier(THREADS)

    def loop(number):
        start.wait()
        for index in range(times):
            work(number, index)

    with ThreadPoolExecutor(THREADS) as pool:
        for future in [pool.submit(loop, number) for number in range(THREADS)]:
            future.result()


@pytest.mark.parametrize(
    "registry_class",
    [DeepLRegistry, LibreTranslateCommunityRegistry, MicrosoftRegistry],
)
def test_refused_pair_whose_time_ends(registry_class):
    registry = registry_class()
    registry.cache_ttl = 0

    def work(number, index):
        registry.mark_pair_unsupported("en", "fi")
        registry.is_pair_supported("en", "fi")

    run(work, 500)


def test_no_failure_of_local_is_lost():
    registry = LocalRegistry(blacklist_threshold=THREADS * 500)
    registry.clear("test")

    def work(number, index):
        registry.mark_failure("test", "en", "fi")
        registry.count_pairs("test")

    try:
        run(work, 500)
        assert registry.count_pairs("test") == (1, 1)
    finally:
        registry.clear("test")


def test_language_is_found_while_glfm_is_reloaded(tmp_path):
    path = tmp_path / "glfm.json"
    path.write_text(json.dumps({"fin": {"iso639_1": "fi", "iso639_3": "fin"}}))
    validator = LanguageValidator(str(path))

    def work(number, index):
        if number == 0:
            assert validator.reload()
        else:
            assert validator._find_language("fi")["iso639_3"] == "fin"

    run(work, 100)


def test_file_of_translations_is_never_broken(tmp_path):
    path = tmp_path / "cache.json"
    cache = TranslationCache(ttl=60, max_size=1000, persist_path=str(path))

    def work(number, index):
        cache.set(f"text {number} {index}", "x" * (index * 50), "en", "fi")
        assert cache.save_to_disk()

    run(work, 10)

    assert len(json.loads(path.read_text())) == THREADS * 10


def test_local_languages_are_saved(tmp_path, monkeypatch):
    path = tmp_path / "local.json"
    monkeypatch.setattr(local_languages_cache, "CACHE_FILE", path)

    run(lambda number, index: local_languages_cache.save_cache(["en", "fi"]), 10)

    assert json.loads(path.read_text())["languages"] == ["en", "fi"]


class Settings:
    """The settings of a memory whose space has not been created."""

    def __init__(self, uuid=""):
        self.saved = {"enabled": True, "space_uuid": uuid}

    def get_memory_settings(self, name):
        return dict(self.saved)

    def set_memory_setting(self, name, key, value):
        self.saved[key] = value


class Backend:
    """MyMemory.dev that needs a moment to create a space."""

    created = 0
    error: Exception | None = None

    def __init__(self, api_key_env, space_uuid, timeout):
        self.space_uuid = space_uuid

    def ensure_space(self, name):
        if Backend.error:
            raise Backend.error
        time.sleep(0.05)
        Backend.created += 1
        self.space_uuid = "uuid"
        return "uuid"


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(memory_manager, "PrivateMyMemoryBackend", Backend)
    monkeypatch.setattr(Backend, "created", 0)
    monkeypatch.setattr(Backend, "error", None)
    return Backend


def test_space_is_created_once_and_known_to_every_thread(backend):
    manager = MemoryManager(Settings())
    spaces = []

    run(
        lambda number, index: spaces.append(
            manager._get_private_mymemory().space_uuid
        ),
        1,
    )

    assert spaces == ["uuid"] * THREADS
    assert backend.created == 1


@pytest.mark.parametrize("uuid, usable", [("known", True), ("", False)])
def test_memory_without_a_known_space_is_not_used(backend, uuid, usable):
    backend.error = memory_manager.MyMemoryError("down")
    manager = MemoryManager(Settings(uuid))

    with pytest.raises(memory_manager.MyMemoryError):
        manager._get_private_mymemory()

    assert (manager._private_mymemory is not None) is usable
