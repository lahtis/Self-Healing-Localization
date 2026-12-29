"""Several programs can use the same translation cache."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from shl.engine.translation.cache import TranslationCache
from shl.utils import language_file

ROOT = Path(language_file.__file__).parents[2]
PROGRAMS = 4
TEXTS = 25

# The programs do not save at the end: that is left to the cache.
PROGRAM = """
import sys
from shl.engine.translation.cache import TranslationCache
path, number, count = sys.argv[1:]
cache = TranslationCache(persist_path=path)
print("ready", flush=True)
sys.stdin.readline()
for index in range(int(count)):
    cache.set(f"{number} {index}", "text", "eng", "fin")
    if index % 5 == 0:
        cache.save_to_disk()
"""


@pytest.fixture
def path(tmp_path):
    return tmp_path / "cache.json"


def open_cache(path, **options):
    return TranslationCache(persist_path=str(path), **options)


@pytest.mark.skipif(language_file.fcntl is None, reason="needs fcntl")
def test_no_translation_of_another_program_is_lost(path):
    programs = [
        subprocess.Popen(
            [sys.executable, "-c", PROGRAM, str(path), str(number), str(TEXTS)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        for number in range(PROGRAMS)
    ]

    for program in programs:
        assert program.stdout.readline() == "ready\n"
    for program in programs:
        program.stdin.write("\n")
        program.stdin.flush()
    for program in programs:
        program.communicate(timeout=60)
        assert program.returncode == 0

    assert open_cache(path).size() == PROGRAMS * TEXTS
    assert list(path.parent.iterdir()) == [path]


def test_translation_of_another_program_is_used(path):
    first, second = open_cache(path), open_cache(path)
    first.set("Open", "Avaa", "eng", "fin")

    assert second.get("Open", "eng", "fin") == "Avaa"


def test_newest_translation_is_kept(path):
    first, second = open_cache(path), open_cache(path)
    first.set("Open", "old", "eng", "fin")
    second.set("Open", "new", "eng", "fin")
    first.save_to_disk()

    assert first.get("Open", "eng", "fin") == "new"
    assert open_cache(path).get("Open", "eng", "fin") == "new"


def test_file_has_no_expired_or_extra_translations(path):
    now = time.time()
    path.write_text(json.dumps({
        "expired": ["a", now - 100],
        "old": ["b", now - 20],
        "new": ["c", now - 10],
    }))
    cache = open_cache(path, ttl=60, max_size=2)
    cache.set("Open", "Avaa", "eng", "fin")
    cache.save_to_disk()

    saved = json.loads(path.read_text())
    assert len(saved) == 2
    assert "new" in saved


@pytest.mark.parametrize(
    "content",
    ["{broken", "[]", '{"a": ["b", "c"], "d": 1, "e": [null, 9e9]}'],
)
def test_broken_file_is_replaced(path, content):
    path.write_text(content)
    cache = open_cache(path)
    assert cache.size() == 0

    cache.set("Open", "Avaa", "eng", "fin")

    assert open_cache(path).get("Open", "eng", "fin") == "Avaa"


def test_cleared_cache_stays_empty(path):
    cache = open_cache(path)
    cache.set("Open", "Avaa", "eng", "fin")
    cache.clear()

    assert cache.get("Open", "eng", "fin") is None
    assert not path.exists()
