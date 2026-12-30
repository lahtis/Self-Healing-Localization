"""The language models of llama.cpp. The answers are made here."""

import io
import json

import pytest

from shl.config import config_check
from shl.engine.translation.language_models import ollama
from shl.engine.translation.language_models.services import SERVICES, list_models
from shl.engine.translation.language_models.settings import (
    ModelError,
    ModelServiceError,
    ModelSettings,
    ModelSettingsError,
)
from shl.utils.safe_http_common import SafeHTTPError

SCHEMA = {"type": "object", "properties": {}}
SETTINGS = ModelSettings(
    service="llama.cpp", model="my-model", section="audit", timeout=7
)


@pytest.fixture
def service(monkeypatch):
    addresses = {"providers.llama_cpp.url": "http://localhost:9931/"}
    monkeypatch.setattr(ollama, "get_config_value", addresses.get)
    return SERVICES["llama.cpp"](SETTINGS)


def reply_with(monkeypatch, reply):
    questions = []

    def post(*question):
        questions.append(question)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(ollama, "safe_local_http_post", post)
    return questions


def make_reply(content, finish_reason="stop"):
    return {
        "choices": [{"message": {"content": content}, "finish_reason": finish_reason}]
    }


def test_question(service, monkeypatch):
    questions = reply_with(monkeypatch, make_reply("{}"))

    assert service.ask("rules", "texts", SCHEMA, 100) == "{}"

    ((url, question, timeout),) = questions
    assert (url, timeout) == ("http://localhost:9931/v1/chat/completions", 7)
    assert question["model"] == "my-model"
    assert [m["content"] for m in question["messages"]] == ["rules", "texts"]
    assert question["response_format"]["json_schema"]["schema"] == SCHEMA
    assert (question["max_tokens"], question["temperature"]) == (100, 0)


@pytest.mark.parametrize(
    "reply",
    [{}, {"choices": []}, {"choices": [None]}, make_reply('{"a', "length")],
)
def test_wrong_answer_can_be_asked_again_in_smaller_groups(
    service, monkeypatch, reply
):
    reply_with(monkeypatch, reply)

    with pytest.raises(ModelError) as caught:
        service.ask("", "", SCHEMA, 1)

    assert not isinstance(caught.value, ModelServiceError)


def test_too_long_question_can_be_asked_in_smaller_groups(service, monkeypatch):
    body = json.dumps({"error": {"code": 400, "type": "exceed_context_size_error"}})
    error = SafeHTTPError("x", kind="http_status", status_code=400, response_body=body)
    reply_with(monkeypatch, error)

    with pytest.raises(ModelError, match="does not fit") as caught:
        service.ask("", "", SCHEMA, 1)

    assert not isinstance(caught.value, ModelServiceError)


@pytest.mark.parametrize(
    ("kind", "status", "temporary"),
    [
        ("transport", None, True),
        ("timeout", None, True),
        ("http_status", 503, True),  # The model is still being loaded.
        ("http_status", 401, False),
    ],
)
def test_service_errors(service, monkeypatch, kind, status, temporary):
    reply_with(monkeypatch, SafeHTTPError("x", kind=kind, status_code=status))

    with pytest.raises(ModelServiceError, match="llama.cpp") as caught:
        service.ask("", "", SCHEMA, 1)

    assert caught.value.temporary is temporary


def test_models(service, monkeypatch):
    body = json.dumps({"data": [{"id": "../models/a.gguf", "created": 1}]}).encode()
    opened = []

    def urlopen(url, timeout):
        opened.append(url)
        return io.BytesIO(body)

    monkeypatch.setattr(ollama, "safe_local_urlopen", urlopen)
    monkeypatch.setattr(ollama, "read_limited_response", lambda reply: reply.read())

    assert [model.name for model in list_models(SETTINGS)] == ["../models/a.gguf"]
    assert opened == ["http://localhost:9931/v1/models"]


def test_address_must_be_local(monkeypatch):
    monkeypatch.setattr(ollama, "get_config_value", lambda _: "https://example.com")

    with pytest.raises(ModelSettingsError, match="providers.llama_cpp.url"):
        SERVICES["llama.cpp"](SETTINGS)


def test_old_settings_file_gets_the_default_address():
    defaults = {
        section: {}
        for section in {path.split(".")[0] for path in config_check.REQUIRED}
    }
    path = config_check.SCHEMA_PATH.with_name("default_config.json")
    defaults.update(json.loads(path.read_text(encoding="utf-8")))
    config, problems = config_check.check_config({}, defaults)

    assert config["providers"]["llama_cpp"]["url"] == "http://localhost:9931"
    assert ollama.is_allowed_local_url(config["providers"]["llama_cpp"]["url"])
    assert problems == []
