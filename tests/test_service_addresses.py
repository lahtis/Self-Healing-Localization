"""The addresses of LibreTranslate come only from ~/.config/shl."""

import ast
import json
import re
from pathlib import Path

import pytest

import shl
from shl.config import config
from shl.config.policy_manager import ConfigManager
from shl.engine.translation import provider_cache
from shl.engine.translation.providers import libretranslate, local_translator
from shl.engine.translation.providers.libretranslate_community import (
    LibreTranslateCommunityAdapter,
    endpoints,
    load_endpoints,
)
from shl.utils.safe_local_http import is_allowed_local_url

ADDRESS = re.compile(r"https?://(localhost|127\.|[\w.-]*libretranslate)")


@pytest.fixture
def endpoint_file(tmp_path, monkeypatch):
    path = tmp_path / "libretranslate_endpoints.json"
    monkeypatch.setattr(endpoints, "_user_endpoints_path", lambda: path)
    return path


def test_code_has_no_address_of_libretranslate():
    found = []

    for path in Path(shl.__file__).parent.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # A docstring or other text that stands alone is not used as a value.
        texts = {
            id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)
        }
        found += [
            f"{path.name}:{node.lineno} {node.value}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in texts
            and ADDRESS.search(node.value)
        ]

    assert found == []


def test_new_configuration_has_the_addresses():
    providers = config._create_default_config()["providers"]

    assert is_allowed_local_url(providers["local"]["url"])
    # LibreTranslate is a public service. Local is the one on this computer.
    assert ADDRESS.match(providers["libretranslate"]["url"])
    assert not is_allowed_local_url(providers["libretranslate"]["url"])


def test_libretranslate_requires_a_key_in_a_new_policy(tmp_path):
    path = tmp_path / "policy.json"
    manager = ConfigManager(path, env_path=None)
    manager.stop_watcher()
    policy = json.loads(path.read_text(encoding="utf-8"))
    providers = policy["providers"]
    assert providers["LibreTranslate"]["requires_env"] == ["LIBRETRANSLATE_API_KEY"]
    assert providers["Local"]["requires_env"] == []


def test_endpoint_file_is_created_empty(endpoint_file):
    assert load_endpoints() == []
    assert json.loads(endpoint_file.read_text()) == {"endpoints": []}


def test_endpoints_are_read_from_the_file(endpoint_file):
    endpoint_file.write_text('{"endpoints": [" https://one.example/ ", "", 5]}')

    assert load_endpoints() == ["https://one.example"]


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"endpoints": "x"}'])
def test_broken_endpoint_file_gives_no_endpoints(endpoint_file, text):
    endpoint_file.write_text(text)

    assert load_endpoints() == []
    assert endpoint_file.read_text() == text


@pytest.mark.parametrize(
    "adapter, setting",
    [
        (local_translator.LocalTranslatorAdapter, "providers.local.url"),
        (libretranslate.LibreTranslateAdapter, "providers.libretranslate.url"),
        (LibreTranslateCommunityAdapter, "libretranslate_endpoints.json"),
    ],
)
def test_missing_address_is_an_error_that_names_the_setting(
    endpoint_file, monkeypatch, adapter, setting
):
    for module in (local_translator, libretranslate):
        monkeypatch.setattr(
            module, "get_config_value", lambda key, default=None: default
        )

    with pytest.raises(ValueError, match=re.escape(setting)):
        adapter()


def test_no_languages_are_fetched_without_an_address(monkeypatch):
    monkeypatch.setattr(
        libretranslate, "get_config_value", lambda key, default=None: default
    )
    monkeypatch.setattr(provider_cache, "fetch_json", None)

    assert provider_cache.fetch_libretranslate() == {}
