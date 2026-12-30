
"""
File: test_detection_router.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Tests for SHL language detection router policy handling,
    error parsing, and retry behavior.
"""

import json
from unittest.mock import Mock, patch

import pytest

from shl.config.policy_manager import ConfigManager, read_detection_defaults
from shl.config.provider_capabilities import PROVIDER_CAPABILITIES
from shl.engine.language_detection import detection_router, provider_cache
from shl.engine.language_detection.detection_router import _get_error_parser
from shl.engine.language_detection.providers.libretranslate import SERVERS
from shl.engine.translation import router
from shl.engine.translation.language_models.services import SERVICES
from shl.utils.language_lists import ListSource


@pytest.fixture
def use_policy(monkeypatch, tmp_path):
    """Put settings in use as the policy file."""
    opened = []

    def start(settings):
        path = tmp_path / "policy.json"
        path.write_text(json.dumps(settings))
        policy = ConfigManager(path, env_path=None)
        opened.append(policy)
        monkeypatch.setattr(detection_router, "_policy", policy)
        monkeypatch.setattr(detection_router, "_USE_POLICY", True)
        return policy

    yield start

    for policy in opened:
        policy.close()


def test_settings_come_from_the_policy(use_policy):
    use_policy({"language_detection": {"DetectLanguage": {"retry": 4, "timeout": 7}}})
    assert detection_router.get_provider_retry("detectlanguage") == 4
    assert detection_router.get_provider_timeout("detectlanguage") == 7
    # The default value.
    assert detection_router.get_provider_retry_delay("detectlanguage") == 2


def test_wrong_number_is_not_used(use_policy):
    use_policy({"language_detection": {"DetectLanguage": {"retry": -1, "timeout": "x"}}})
    assert detection_router.get_provider_retry("detectlanguage") == 0
    assert detection_router.get_provider_timeout("detectlanguage") == 10


def test_detectlanguage_uses_central_error_definition():
    """DetectLanguage must use its central provider error definition."""

    parser = _get_error_parser(
        "detectlanguage",
    )

    assert parser.provider == "detectlanguage"
    assert parser.config is not None

    assert parser.config["error_codes"][429] == (
        "RATE_LIMIT_EXCEEDED"
    )


def test_retryable_detectlanguage_error_is_retryable():
    """HTTP 429 must normalize as a retryable error."""

    parser = _get_error_parser(
        "detectlanguage",
    )

    error = parser.parse(
        exception=RuntimeError(
            "DetectLanguage rate limit"
        ),
        http_status=429,
    )

    assert error is not None
    assert error.code == "RATE_LIMIT_EXCEEDED"
    assert error.retryable is True
    assert error.temporary is True


def test_non_retryable_detectlanguage_error_is_not_retryable():
    """HTTP 401 must not trigger a retry."""

    parser = _get_error_parser(
        "detectlanguage",
    )

    error = parser.parse(
        exception=RuntimeError(
            "DetectLanguage authentication failed"
        ),
        http_status=401,
    )

    assert error is not None
    assert error.code == "AUTH_FAILED"
    assert error.retryable is False


def test_detectlanguage_retry_loop_retries_retryable_error():
    """Router must retry a retryable provider error according to policy."""

    adapter = Mock()

    adapter.detect.side_effect = [
        RuntimeError("temporary failure"),
        [
            Mock(
                language="fi",
                score=0.99,
                provider="detectlanguage",
            )
        ],
    ]

    with patch(
        "shl.engine.language_detection.detection_router._USE_POLICY",
        True,
    ), patch(
        "shl.engine.language_detection.detection_router._policy"
    ) as policy, patch(
        "shl.engine.language_detection.detection_router._create_provider",
        return_value=adapter,
    ), patch(
        "shl.engine.language_detection.detection_router._get_error_parser"
    ) as get_parser:

        policy.get_detection_service.return_value = {"retry": 2, "timeout": 10}

        parser = Mock()

        normalized_error = Mock()
        normalized_error.retryable = True

        parser.parse.return_value = normalized_error
        get_parser.return_value = parser

        with patch(
            "shl.engine.language_detection.detection_router.get_provider_priority",
            return_value=["detectlanguage"],
        ):

            results = detection_router.detect_language(
                "Hello world",
                total_timeout=30.0,
            )

    assert results
    assert adapter.detect.call_count == 2
    parser.parse.assert_called_once()


OFF = {"DeepL": {"enabled": False}, "DetectLanguage": {"enabled": False}}


@pytest.mark.parametrize(
    "settings",
    [
        {"language_detection": OFF},
        # A service that only translates is not used for detecting.
        {"language_detection": {}, "providers": {"DeepL": {"enabled": True}}},
        {"providers": {"DeepL": {"enabled": True, "detection_enabled": False}}},
        {},
    ],
)
def test_service_that_is_off_gets_no_text(use_policy, monkeypatch, settings):
    """A key alone must not be enough to send texts to a service."""
    monkeypatch.setenv("DEEPL_API_KEY", "test")
    monkeypatch.setenv("DETECTLANGUAGE_API_KEY", "test")
    create = Mock()
    monkeypatch.setattr(detection_router, "_create_provider", create)
    use_policy(settings)

    with pytest.raises(RuntimeError, match="No language detection providers"):
        detection_router.detect_language("Menu", source_lang="en")

    create.assert_not_called()


# The settings of version 0.7.0.
OLD = {
    "MyMemory": {"enabled": True, "detection_enabled": True, "detection_priority": 1},
    "DeepL": {"enabled": True, "detection_enabled": True, "detection_priority": 9},
    "DetectLanguage": {
        "enabled": False,
        "priority": None,
        "detection_enabled": True,
        "detection_priority": 2,
        "timeout": 4,
    },
    "Google": {"enabled": True, "detection_enabled": False, "detection_priority": 3},
}


def test_old_file_still_works(use_policy, monkeypatch, caplog):
    """MyMemory cannot detect languages, whatever the old file has."""
    monkeypatch.setenv("DEEPL_API_KEY", "test")
    monkeypatch.setenv("DETECTLANGUAGE_API_KEY", "test")
    policy = use_policy({"providers": OLD})

    assert policy.get_available_detection_providers() == ["DetectLanguage", "DeepL"]
    assert detection_router.get_provider_timeout("detectlanguage") == 4
    assert "MyMemory" not in caplog.text


def test_new_section_replaces_the_old_settings(use_policy, monkeypatch):
    monkeypatch.setenv("DEEPL_API_KEY", "test")
    monkeypatch.setenv("DETECTLANGUAGE_API_KEY", "test")
    policy = use_policy(
        {"providers": OLD, "language_detection": {"DeepL": {"enabled": True}}}
    )
    assert policy.get_available_detection_providers() == ["DeepL"]


def test_new_file_has_detection_in_its_own_section(tmp_path):
    with ConfigManager(tmp_path / "policy.json", env_path=None) as policy:
        settings = policy.get()

    detection = settings["language_detection"]
    assert detection == read_detection_defaults()
    assert {"DetectLanguage", "DeepL", *SERVICES, *SERVERS} == set(detection)
    assert {values["enabled"] for values in detection.values()} == {False}
    priorities = [values["priority"] for values in detection.values()]
    assert len(set(priorities)) == len(priorities)

    # DetectLanguage does not translate.
    assert "DetectLanguage" not in settings["providers"]

    for section in ("providers", "language_models"):
        assert "detection" not in json.dumps(settings[section])


def test_every_service_of_the_section_can_be_made(use_policy, monkeypatch):
    services = read_detection_defaults()
    community = SERVERS["LibreTranslateCommunity"]
    monkeypatch.setitem(
        SERVERS,
        "LibreTranslateCommunity",
        community._replace(get_addresses=lambda: ["https://one.example"]),
    )

    for key in (key for values in services.values() for key in values["requires_env"]):
        monkeypatch.setenv(key, "test")

    use_policy({"language_detection": {name: {"model": "m"} for name in services}})

    for name in services:
        adapter = detection_router._create_provider(name.lower())
        assert adapter.name == name.lower()
        assert PROVIDER_CAPABILITIES.get(name, {}).get("language_detection", True)


@pytest.fixture
def lists(monkeypatch):
    """Use the given language lists, and count the texts that are sent."""
    found = {"deepl": ["fi", "en-us", "zh-hans", "nb"], "detectlanguage": ["fi", "se", "no"]}
    monkeypatch.setattr(detection_router, "get_languages", lambda name: found.get(name, []))
    monkeypatch.setattr(
        detection_router, "get_provider_priority", lambda: ["deepl", "detectlanguage"]
    )
    asked = []

    def create(service):
        adapter = Mock()
        adapter.detect.side_effect = lambda *_, **__: asked.append(service) or ["x"]
        return adapter

    monkeypatch.setattr(detection_router, "_create_provider", create)
    return found, asked


@pytest.mark.parametrize(
    "target, service",
    [
        ("fin", "deepl"),
        ("en", "deepl"),
        ("zh-Hant", "deepl"),
        ("nob", "deepl"),
        ("sme", "detectlanguage"),
        (None, "deepl"),
    ],
)
def test_service_without_the_target_language_is_not_asked(lists, target, service):
    _, asked = lists
    detection_router.detect_language("Menu", target_lang=target)
    assert asked == [service]


def test_nothing_is_sent_if_no_service_has_the_language(lists):
    _, asked = lists

    with pytest.raises(RuntimeError, match="has the language 'sma'"):
        detection_router.detect_language("Menu", target_lang="sma")

    assert asked == []


def test_service_without_a_list_is_asked(lists):
    """A language model has no list, and a list may not have been fetched."""
    found, asked = lists
    found.clear()
    detection_router.detect_language("Menu", target_lang="sma")
    assert asked == ["deepl"]


def test_router_tells_the_target_language(monkeypatch):
    detect = Mock(return_value=[])
    monkeypatch.setattr(router, "detect_language", detect)
    router._accept_unchanged_translation("Menu", "Menu", "en", "sme")
    assert detect.call_args.kwargs["target_lang"] == "sme"


def test_only_the_list_that_is_needed_is_fetched(monkeypatch, tmp_path):
    asked = []

    def source(name):
        return ListSource(lambda: asked.append(name) or ["fi"], lambda: True)

    monkeypatch.setattr(provider_cache, "CACHE_FILE", tmp_path / "lists.json")
    monkeypatch.setattr(provider_cache, "_languages", {})
    monkeypatch.setattr(
        provider_cache, "_sources", lambda: {name: source(name) for name in ("a", "b")}
    )

    assert provider_cache.get_languages("a") == ["fi"]
    assert provider_cache.get_languages("a") == ["fi"]
    assert provider_cache.get_languages("model") == []
    assert asked == ["a"]


def test_no_service_is_used_without_the_policy(monkeypatch):
    monkeypatch.setattr(detection_router, "_policy", None)
    monkeypatch.setattr(detection_router, "_USE_POLICY", False)
    assert detection_router.get_provider_priority() == []


if __name__ == "__main__":
    pytest.main([__file__])

