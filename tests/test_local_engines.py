"""Engines on this computer with the interface of OpenAI, with a server of the test."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from shl.audit.settings import read_settings
from shl.config.config_check import REQUIRED, SETTINGS
from shl.config.policy_manager import DEFAULT_MODELS_PATH, ConfigManager
from shl.engine.translation.language_models import local_engine
from shl.engine.translation.language_models.local_engine import (
    LocalEngineService,
    get_address_setting,
)
from shl.engine.translation.language_models.services import (
    SERVICES,
    list_models,
    make_list_schema,
)
from shl.engine.translation.language_models.settings import (
    ModelError,
    ModelServiceError,
    ModelSettings,
    ModelSettingsError,
)
from shl.engine.translation.language_models.translator import LanguageModelTranslator
from shl.engine.translation.metadata import TranslationRequest
from shl.utils import safe_local_http

KEY = "secret-key-123"
ADDRESSES = json.loads(
    DEFAULT_MODELS_PATH.with_name("default_config.json").read_text(encoding="utf-8")
)["providers"]
DEFAULTS = json.loads(DEFAULT_MODELS_PATH.read_text(encoding="utf-8"))
ENGINES = [name for name, service in SERVICES.items() if service is LocalEngineService]


class Engine(HTTPServer):
    """Answers like an engine, and keeps the questions."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.questions = []
        self.headers = []
        self.paths = []
        self.status = 200
        self.reply = None
        self.models = {"object": "list", "data": [{"id": "b", "created": 5}, {"id": "a"}]}

    def answer(self, question):
        texts = json.loads(question["messages"][1]["content"])["texts"]
        results = [
            {"number": text["number"], "meaning": "x", "translation": f"fi {text['text']}"}
            for text in texts
        ]
        message = {"role": "assistant", "content": json.dumps({"results": results})}
        return {"choices": [{"finish_reason": "stop", "message": message}]}


class Handler(BaseHTTPRequestHandler):
    def _send(self, content):
        body = json.dumps(content).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _keep(self):
        self.server.paths.append(self.path)
        self.server.headers.append(self.headers)

    def do_GET(self):
        self._keep()
        self._send(self.server.reply or self.server.models)

    def do_POST(self):
        self._keep()
        length = int(self.headers["Content-Length"])
        question = json.loads(self.rfile.read(length))
        self.server.questions.append(question)
        self._send(self.server.reply or self.server.answer(question))

    def log_message(self, *_):
        pass


@pytest.fixture
def engine(monkeypatch):
    server = Engine()
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    monkeypatch.setattr(safe_local_http, "_ALLOWED_LOCAL_PORTS", {server.server_port})
    server.address = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(local_engine, "get_config_value", lambda name: server.address)
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


def settings(service="vLLM", requires_env=()):
    return ModelSettings(
        service=service,
        model="m",
        section="language_models",
        timeout=5,
        requires_env=tuple(requires_env),
    )


def ask(service=None):
    data = json.dumps({"texts": [{"number": 1, "text": "Open"}]})
    schema = make_list_schema(1, {"number": {"type": "integer", "minimum": 0}})
    return (service or LocalEngineService(settings())).ask("Translate", data, schema, 99)


# ----------------------------------------------------------------------
# The engines are data
# ----------------------------------------------------------------------


def test_there_are_engines():
    assert {"llama.cpp", "LM Studio", "vLLM", "TabbyAPI"} <= set(ENGINES)
    assert "Ollama" not in ENGINES


@pytest.mark.parametrize("name", ENGINES)
def test_every_engine_has_an_address_that_is_accepted(name):
    setting = get_address_setting(name)
    assert SETTINGS[setting] == "address"
    assert setting in REQUIRED

    _, section, _ = setting.split(".")
    assert safe_local_http.is_allowed_local_url(ADDRESSES[section]["url"])


@pytest.mark.parametrize("name", ENGINES)
def test_every_engine_is_off_and_can_audit(name, monkeypatch):
    assert DEFAULTS[name]["enabled"] is False
    assert DEFAULTS[name]["model"] == ""

    for key in DEFAULTS[name]["requires_env"]:
        monkeypatch.setenv(key, KEY)

    section = {name: {"enabled": True, "model": "m"}}
    assert read_settings(section, SERVICES).service == name


def test_priorities_are_different():
    priorities = [values["priority"] for values in DEFAULTS.values()]
    assert len(set(priorities)) == len(priorities)


# ----------------------------------------------------------------------
# Questions and answers
# ----------------------------------------------------------------------


def test_question_has_the_form_of_openai(engine):
    assert json.loads(ask())["results"][0]["translation"] == "fi Open"

    (question,) = engine.questions
    assert engine.paths == ["/v1/chat/completions"]
    assert question["model"] == "m"
    assert question["max_tokens"] == 99
    assert question["temperature"] == 0
    assert question["messages"][0] == {"role": "system", "content": "Translate"}

    form = question["response_format"]
    assert form["type"] == "json_schema"
    # TabbyAPI finds the schema only if it has a name too.
    assert set(form["json_schema"]) == {"name", "strict", "schema"}
    assert "minimum" not in json.dumps(form)
    assert "Authorization" not in engine.headers[0]


@pytest.mark.parametrize("end", ["", "/", "/v1", "/v1/"])
def test_address_can_have_the_version(engine, end):
    engine.address += end
    ask()
    assert engine.paths == ["/v1/chat/completions"]


def test_translator_uses_the_engine(engine):
    values = {**DEFAULTS["LM Studio"], "model": "m"}
    requests = [
        TranslationRequest(text=text, source_lang="en", target_lang="fi")
        for text in ("Open", "Save")
    ]
    answers = LanguageModelTranslator("LM Studio", values).translate_group(requests)
    assert answers == ["fi Open", "fi Save"]


def test_models_have_no_time(engine):
    """The engines tell when they were started, so the newest is not known."""
    models = list_models(settings())
    assert [(model.name, model.created) for model in models] == [("a", ""), ("b", "")]
    assert engine.paths == ["/v1/models"]


def test_key_is_sent_only_in_a_header(engine, monkeypatch):
    monkeypatch.setenv("TABBY_API_KEY", KEY)
    service = LocalEngineService(settings("TabbyAPI", ["TABBY_API_KEY"]))
    ask(service)
    service.list_models()

    assert [headers["Authorization"] for headers in engine.headers] == [
        f"Bearer {KEY}"
    ] * 2
    assert KEY not in json.dumps(engine.questions) + "".join(engine.paths)


def test_missing_key_is_told(engine, monkeypatch):
    monkeypatch.delenv("TABBY_API_KEY", raising=False)

    with pytest.raises(ModelSettingsError, match="TabbyAPI needs TABBY_API_KEY"):
        LocalEngineService(settings("TabbyAPI", ["TABBY_API_KEY"]))


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        {"choices": []},
        {"choices": ["x"]},
        {"choices": [{"finish_reason": "stop"}]},
        {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]},
        {"other": 1},
    ],
)
def test_answer_of_a_wrong_form_is_not_accepted(engine, reply):
    engine.reply = reply

    with pytest.raises(ModelError) as caught:
        ask()

    assert not isinstance(caught.value, ModelServiceError)


@pytest.mark.parametrize("status", [400, 413, 422])
def test_refused_question_can_be_asked_in_smaller_groups(engine, status):
    engine.status = status
    engine.reply = {"error": {"message": "the context is too small"}}

    with pytest.raises(ModelError, match="the context is too small") as caught:
        ask()

    assert not isinstance(caught.value, ModelServiceError)


@pytest.mark.parametrize(
    ("status", "temporary"), [(404, False), (429, True), (500, True), (503, True)]
)
def test_error_of_the_engine(engine, status, temporary):
    engine.status = status
    engine.reply = {"object": "error", "message": "no such model"}

    with pytest.raises(ModelServiceError, match="vLLM: no such model") as caught:
        ask()

    assert caught.value.temporary is temporary


@pytest.mark.parametrize("status", [401, 403])
def test_engine_that_needs_a_key(engine, monkeypatch, status):
    engine.status = status
    engine.reply = {"error": f"wrong key {KEY}"}

    with pytest.raises(ModelServiceError, match="language_models.vLLM.requires_env"):
        ask()

    monkeypatch.setenv("MY_KEY", KEY)

    with pytest.raises(ModelServiceError, match="the key in MY_KEY") as caught:
        ask(LocalEngineService(settings(requires_env=["MY_KEY"])))

    assert KEY not in str(caught.value)


def test_key_is_not_shown_in_errors(engine, monkeypatch):
    monkeypatch.setenv("MY_KEY", KEY)
    engine.status = 500
    engine.reply = {"error": {"message": f"failed with {KEY}"}}

    with pytest.raises(ModelServiceError) as caught:
        ask(LocalEngineService(settings(requires_env=["MY_KEY"])))

    assert KEY not in str(caught.value)


def test_engine_that_does_not_run(engine):
    service = LocalEngineService(settings())
    engine.shutdown()
    engine.server_close()

    with pytest.raises(ModelServiceError, match="providers.vllm.url") as caught:
        ask(service)

    assert caught.value.temporary


@pytest.mark.parametrize("address", ["https://example.com", "http://localhost:1", ""])
def test_other_addresses_are_not_accepted(engine, address):
    engine.address = address

    with pytest.raises(ModelSettingsError, match="providers.vllm.url"):
        LocalEngineService(settings())


def test_wrong_list_of_models(engine):
    engine.reply = {"data": [{"name": "a"}]}

    with pytest.raises(ModelServiceError, match="did not give its models"):
        LocalEngineService(settings()).list_models()


# ----------------------------------------------------------------------
# Unknown names in the policy file
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "hint"), [("vlm", "Did you mean 'vLLM'?"), ("Something", "It has: ")]
)
def test_unknown_service_is_told(tmp_path, caplog, name, hint):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"language_models": {name: {"enabled": True}}}))
    ConfigManager(path, env_path=None).stop_watcher()
    assert f"no language model service '{name}'. {hint}" in caplog.text


def test_unknown_service_that_is_off_is_not_told(tmp_path, caplog):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"language_models": {"vlm": {"enabled": False}}}))
    ConfigManager(path, env_path=None).stop_watcher()
    assert "no language model service" not in caplog.text
