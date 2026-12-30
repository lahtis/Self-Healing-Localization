"""Language detection with language models. Nothing is sent to the services."""

import json
import logging

import pytest

from shl.config.policy_manager import DEFAULT_MODELS_PATH, ConfigManager
from shl.engine.language_detection import detection_router
from shl.engine.language_detection.detection_router import detect_language
from shl.engine.language_detection.providers.language_model import MAX_CHARACTERS
from shl.engine.translation.exceptions import RateLimitExceededError
from shl.engine.translation.language_models import cloud, translator
from shl.engine.translation.language_models.models import LanguageModel
from shl.utils.safe_http_common import SafeHTTPError

KEY = "secret-key-123"


def language(code, script="Latn"):
    return {"name": "x", "code": code, "script": script}


class Gemini:
    """Answers like the service."""

    def __init__(self):
        self.answers = []
        self.questions = []
        self.urls = []
        self.timeouts = []

    def __call__(self, url, headers, question=None, timeout=10):
        if headers["x-goog-api-key"] != KEY:
            pytest.fail("The key is not the one of the test", pytrace=False)

        self.urls.append(url)
        self.timeouts.append(timeout)
        self.questions.append(json.loads(question["contents"][0]["parts"][0]["text"]))
        answer = self.answers.pop(0)

        if isinstance(answer, Exception):
            raise answer

        if isinstance(answer, list):
            answer = json.dumps({"results": [{"number": 1, "languages": answer}]})

        return {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}
            ],
            "usageMetadata": {"totalTokenCount": 100},
        }


def problem(status):
    return SafeHTTPError("x", kind="http_status", status_code=status, response_body="x")


@pytest.fixture
def gemini(monkeypatch):
    service = Gemini()
    monkeypatch.setattr(cloud, "safe_json_request", service)
    return service


@pytest.fixture
def use(tmp_path, monkeypatch, gemini):
    """Put settings in use as the policy file."""
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setattr(translator, "_newest", {})
    monkeypatch.setattr(detection_router, "_PROVIDER_CACHE", {"providers": {}})
    monkeypatch.setattr(detection_router.time, "sleep", lambda _: None)
    opened = []

    def start(providers=None, **changes):
        path = tmp_path / "policy.json"
        section = {"detection_enabled": True, "model": "small", **changes}
        path.write_text(
            json.dumps(
                {"providers": providers or {}, "language_models": {"Gemini": section}}
            )
        )
        policy = ConfigManager(path, env_path=None)
        opened.append(policy)
        monkeypatch.setattr(detection_router, "_policy", policy)
        monkeypatch.setattr(detection_router, "_USE_POLICY", True)
        return policy

    yield start

    for policy in opened:
        policy.close()


def codes(text="Avaa"):
    return [result.language for result in detect_language(text)]


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


def test_model_detects_the_language(use, gemini):
    use()
    gemini.answers = [[language("fi")]]
    (result,) = detect_language("Tallenna", source_lang="en")

    assert (result.language, result.score, result.provider) == ("fi", None, "gemini")
    # The model is not told what the language should be.
    assert gemini.questions == [{"texts": [{"number": 1, "text": "Tallenna"}]}]


@pytest.mark.parametrize(
    "given, code",
    [
        (language("fin"), "fi"),
        (language("en-US"), "en"),
        (language("se"), "se"),
        (language("zh", "Hans"), "zh"),
        (language("zh", "Hant"), "zh-Hant"),
        (language("zh-Hant", "hant"), "zh-Hant"),
        (language("sr", "Cyrl"), "sr"),
        (language("sr"), "sr-Latn"),
        # A script that GLFM does not have is a mistake of the model.
        (language("fi", "Abcd"), "fi"),
        ({"code": "fi"}, "fi"),
    ],
)
def test_code_comes_from_glfm(use, gemini, given, code):
    use()
    gemini.answers = [[given]]
    assert codes() == [code]


def test_word_of_several_languages(use, gemini):
    use()
    gemini.answers = [[language("en"), language("eng"), language("xx"), language("fr")]]
    assert codes("Menu") == ["en", "fr"]


@pytest.mark.parametrize(
    "answer",
    [
        [language("klingon")],
        ["fi"],
        "not JSON",
        json.dumps({"results": []}),
        json.dumps({"results": [{"number": 1, "languages": "fi"}]}),
    ],
)
def test_wrong_answer_is_not_asked_again(use, gemini, answer):
    use(retry=3)
    gemini.answers = [answer]

    with pytest.raises(RuntimeError, match="failed"):
        detect_language("Avaa")

    assert len(gemini.questions) == 1


def test_text_without_a_language(use, gemini):
    use()
    gemini.answers = [[]]

    with pytest.raises(RuntimeError, match="failed"):
        detect_language("12345")


def test_only_the_beginning_of_a_long_text_is_sent(use, gemini):
    use()
    gemini.answers = [[language("fi")]]
    codes("a" * (MAX_CHARACTERS + 500))
    assert len(gemini.questions[0]["texts"][0]["text"]) == MAX_CHARACTERS


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_detection_is_off_by_default():
    defaults = json.loads(DEFAULT_MODELS_PATH.read_text(encoding="utf-8"))
    assert {values["detection_enabled"] for values in defaults.values()} == {False}
    priorities = [values["detection_priority"] for values in defaults.values()]
    assert len(set(priorities)) == len(priorities)


def test_translation_and_detection_are_separate(use):
    policy = use(enabled=True, detection_enabled=False)
    assert policy.get_available_providers() == ["Gemini"]
    assert policy.get_available_detection_providers() == []

    policy = use(enabled=False)
    assert policy.get_available_providers() == []
    assert policy.get_available_detection_providers() == ["Gemini"]


def test_file_without_the_new_settings(use):
    """A file from an older version has no detection settings."""
    policy = use()
    del policy._config["language_models"]["Gemini"]["detection_enabled"]
    assert policy.get_available_detection_providers() == []


def test_model_needs_its_key(use, monkeypatch):
    policy = use()
    monkeypatch.delenv("GEMINI_API_KEY")
    assert policy.get_available_detection_providers() == []


@pytest.mark.parametrize("priority, first", [(1, "gemini"), (9, "detectlanguage")])
def test_same_queue_with_the_services(use, monkeypatch, priority, first):
    monkeypatch.setenv("DETECTLANGUAGE_API_KEY", KEY)
    use(
        {"DetectLanguage": {"detection_enabled": True, "detection_priority": 5}},
        detection_priority=priority,
    )
    order = detection_router.get_provider_priority()
    assert sorted(order) == ["detectlanguage", "gemini"]
    assert order[0] == first


def test_missing_name_of_the_model_is_told(use, caplog):
    use(model="")

    with pytest.raises(RuntimeError):
        detect_language("Avaa")

    assert "language_models.Gemini.model must be the name" in caplog.text


def test_unknown_model_service_is_told(use, tmp_path, caplog):
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"language_models": {"Gemni": {"detection_enabled": True}}}))

    with caplog.at_level(logging.WARNING):
        ConfigManager(path, env_path=None).close()

    assert "Did you mean 'Gemini'?" in caplog.text


def test_pattern_means_the_newest_model(use, gemini, monkeypatch):
    use(model="flash-*")
    models = [LanguageModel("flash-1", "2025"), LanguageModel("flash-2", "2026")]
    monkeypatch.setattr(cloud.GeminiService, "list_models", lambda _: models)
    gemini.answers = [[language("fi")]]
    codes()
    assert "flash-2:" in gemini.urls[0]


def test_timeout_is_the_shorter_one(use, gemini):
    use(timeout=300)
    gemini.answers = [[language("fi")]]
    codes()
    assert 0 < gemini.timeouts[0] <= 30


# ---------------------------------------------------------------------------
# Problems
# ---------------------------------------------------------------------------


def test_busy_service_is_tried_again(use, gemini):
    use(retry=2)
    gemini.answers = [problem(503), problem(429), [language("fi")]]
    assert codes() == ["fi"]


def test_wrong_key_is_not_tried_again(use, gemini, caplog):
    use(retry=2)
    gemini.answers = [problem(403)]

    with pytest.raises(RuntimeError):
        detect_language("Avaa")

    assert len(gemini.questions) == 1
    assert KEY not in caplog.text


def test_full_limit_is_respected(use, gemini, monkeypatch):
    use(retry=2)

    def check(self, service):
        raise RateLimitExceededError(f"The limit of '{service}' is full")

    monkeypatch.setattr(cloud.UsageTracker, "check", check)

    with pytest.raises(RuntimeError):
        detect_language("Avaa")

    assert gemini.questions == []


def test_use_is_counted(use, gemini, monkeypatch):
    use()
    counted = []
    monkeypatch.setattr(
        cloud.UsageTracker, "add", lambda self, *amount: counted.append(amount)
    )
    gemini.answers = [[language("fi")]]
    codes()
    assert counted == [("gemini", 100)]
