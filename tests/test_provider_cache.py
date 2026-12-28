"""Tests for the cache of provider languages. No network is used."""

import io
import json

import pytest

from shl.engine.translation import provider_cache
from shl.engine.translation.providers import libretranslate
from shl.utils.safe_http_common import SafeHTTPError


@pytest.fixture
def cache_file(tmp_path, monkeypatch):
    """An empty cache folder and services that do not answer."""

    def no_network(*args, **kwargs):
        raise SafeHTTPError("No network", kind="transport")

    path = tmp_path / "languages_cache.json"
    monkeypatch.setattr(provider_cache, "CACHE_FILE", path)
    monkeypatch.setattr(provider_cache, "LOCAL_CACHE_FILE", tmp_path / "none")
    monkeypatch.setattr(provider_cache, "load_endpoints", list)
    monkeypatch.setattr(provider_cache, "urlopen", no_network)
    monkeypatch.setattr(provider_cache, "get_env_value", lambda name: None)
    return path


def test_cache_of_an_older_version_is_completed_without_losing_data(cache_file):
    cache_file.write_text(json.dumps({"providers": {"deepl": ["en", "fi"]}}))

    providers = provider_cache.load_cache()["providers"]

    assert providers["deepl"] == ["en", "fi"]
    assert set(provider_cache.PROVIDERS) == set(providers)
    assert json.loads(cache_file.read_text())["providers"] == providers


@pytest.mark.parametrize(
    "fetch",
    [
        provider_cache.fetch_libretranslate,
        lambda: provider_cache.fetch_libretranslate_community(
            "http://localhost:5000"
        ),
    ],
)
def test_libretranslate_languages_come_from_the_configured_address(
    monkeypatch, fetch
):
    addresses = []

    def local(request, timeout):
        addresses.append(request.full_url)
        return io.BytesIO(b'[{"code": "fi", "name": "Finnish"}]')

    monkeypatch.setattr(libretranslate, "safe_local_urlopen", local)
    monkeypatch.setattr(
        provider_cache,
        "get_config_value",
        lambda key, default=None: "http://localhost:5000/",
    )

    assert fetch() == {"fi": "Finnish"}
    assert addresses == ["http://localhost:5000/languages"]


def test_complete_cache_is_used_as_it_is(cache_file, monkeypatch):
    data = {"providers": {name: [] for name in provider_cache.PROVIDERS}}
    cache_file.write_text(json.dumps(data))
    monkeypatch.setattr(provider_cache, "generate_cache", None)

    assert provider_cache.load_cache() == data


def test_google_languages_come_from_google(monkeypatch):
    requests = []

    def fetch_json(url, headers):
        requests.append((url, headers))
        return {"data": {"languages": [{"language": "no"}, {"language": "fi"}]}}

    monkeypatch.setattr(provider_cache, "get_env_value", lambda name: "secret")
    monkeypatch.setattr(provider_cache, "fetch_json", fetch_json)

    assert provider_cache.fetch_google() == ["fi", "no"]
    assert "secret" not in requests[0][0]
    assert requests[0][1]["X-Goog-Api-Key"] == "secret"


def test_services_that_need_a_key_have_no_languages_without_it(cache_file):
    assert provider_cache.fetch_google() == []
    assert provider_cache.fetch_yandex_translator() == {}
