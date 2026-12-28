"""Tests for reading the scripts of regions from the GLFM data directory."""

import gzip
from pathlib import Path

import pytest

from shl.utils.glfm_scripts import get_glfm_data_dir, get_region_script


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Home directory without any GLFM settings."""
    for name in (
        "GLFM_CONFIG",
        "GLFM_DATA_DIR",
        "GLFM_CACHE_DIR",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
    ):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def test_default_data_directory(home, monkeypatch):
    assert get_glfm_data_dir() == home / ".cache" / "glfm" / "data"

    monkeypatch.setenv("XDG_CACHE_HOME", str(home / "xdg"))
    assert get_glfm_data_dir() == home / "xdg" / "glfm" / "data"


def test_data_directory_follows_the_settings_of_glfm(home, monkeypatch):
    pytest.importorskip("tomllib")
    config = home / ".config" / "glfm" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[paths]\ncache_dir = "/srv/glfm"\n', encoding="utf-8")
    assert get_glfm_data_dir() == Path("/srv/glfm/data")

    monkeypatch.setenv("GLFM_CACHE_DIR", "/env/cache")
    assert get_glfm_data_dir() == Path("/env/cache/data")

    monkeypatch.setenv("GLFM_DATA_DIR", "/env/data")
    assert get_glfm_data_dir() == Path("/env/data")


def test_script_of_a_region():
    assert get_region_script(["zh", "zho"], "TW", "Hans") == "Hant"
    assert get_region_script(["zh", "zho"], "SG", "Hans") == "Hans"


@pytest.mark.parametrize("content", [b"", b"not json", b"{}", gzip.compress(b"[]")])
def test_broken_glfm_file_tells_nothing(glfm_data_dir, content):
    (glfm_data_dir / "cldr" / "likelySubtags.json.gz").write_bytes(content)

    assert get_region_script(["zh"], "TW", "Hans") is None
