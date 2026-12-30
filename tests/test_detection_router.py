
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

from shl.config.policy_manager import ConfigManager
from shl.engine.language_detection import detection_router, provider_cache
from shl.engine.language_detection.detection_router import (
    _get_error_parser,
    get_provider_retry,
)
from shl.engine.translation import router
from shl.utils.language_lists import ListSource


def test_detectlanguage_policy_retry_is_resolved():
    """DetectLanguage retry count must be read from policy."""

    with patch(
        "shl.engine.language_detection.detection_router._USE_POLICY",
        True,
    ), patch(
        "shl.engine.language_detection.detection_router._policy"
    ) as policy:

        policy.get.return_value = {
            "providers": {
                "DetectLanguage": {
                    "enabled": True,
                    "retry": 2,
                }
            }
        }

        policy.get_retry.return_value = 2

        retry_count = get_provider_retry(
            "detectlanguage",
        )

        assert retry_count == 2

        policy.get_retry.assert_called_once_with(
            "DetectLanguage",
            default=0,
        )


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

        policy.get.return_value = {
            "providers": {
                "DetectLanguage": {
                    "enabled": True,
                    "retry": 2,
                }
            }
        }

        policy.get_retry.return_value = 2
        policy.get_timeout.return_value = 10.0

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


def test_service_that_is_off_gets_no_text(monkeypatch, tmp_path):
    """A key alone must not be enough to send texts to a service."""
    path = tmp_path / "policy.json"
    names = ("DeepL", "DetectLanguage")
    path.write_text(
        json.dumps({"providers": {name: {"detection_enabled": False} for name in names}})
    )
    monkeypatch.setenv("DEEPL_API_KEY", "test")
    monkeypatch.setenv("DETECTLANGUAGE_API_KEY", "test")
    create = Mock()
    monkeypatch.setattr(detection_router, "_create_provider", create)

    with ConfigManager(path, env_path=None) as policy:
        monkeypatch.setattr(detection_router, "_policy", policy)
        monkeypatch.setattr(detection_router, "_USE_POLICY", True)

        with pytest.raises(RuntimeError, match="No language detection providers"):
            detection_router.detect_language("Menu", source_lang="en")

    create.assert_not_called()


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


def test_mymemory_does_not_detect_languages(monkeypatch, tmp_path):
    """Its API needs both languages, also when an old file has the setting on."""
    monkeypatch.setenv("MYMEMORY_EMAIL", "test")
    path = tmp_path / "policy.json"

    with ConfigManager(path, env_path=None) as policy:
        settings = policy.get_provider("MyMemory")
        assert settings["enabled"] is False
        assert not [name for name in settings if name.startswith("detection")]
        assert policy.get_available_detection_providers() == []

    settings = {"detection_enabled": True, "detection_priority": 1}
    path.write_text(json.dumps({"providers": {"MyMemory": settings}}))

    with ConfigManager(path, env_path=None) as policy:
        assert policy.get_available_detection_providers() == []


def test_no_service_is_used_without_the_policy(monkeypatch):
    monkeypatch.setattr(detection_router, "_policy", None)
    monkeypatch.setattr(detection_router, "_USE_POLICY", False)
    assert detection_router.get_provider_priority() == []


if __name__ == "__main__":
    pytest.main([__file__])

