"""JSON files are replaced at once, also when several threads write them."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from shl.json_file import write_json


def test_file_is_never_seen_half_written(tmp_path):
    path = tmp_path / "new folder" / "file.json"
    write_json(path, [])

    def work(number):
        for _ in range(10):
            write_json(path, [number] * 5000)
            assert len(set(json.loads(path.read_text()))) == 1

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(work, range(8)))

    assert list(path.parent.iterdir()) == [path]


def test_old_file_is_kept_if_the_writing_fails(tmp_path):
    path = tmp_path / "file.json"
    write_json(path, {"a": "ä"}, end="\n")

    with pytest.raises(TypeError):
        write_json(path, {"a": object()})

    assert path.read_text(encoding="utf-8") == '{\n    "a": "ä"\n}\n'
    assert list(tmp_path.iterdir()) == [path]
