"""shl audit with ChatGPT, Gemini and Claude. Nothing is sent to the services."""

import io
import json
import urllib.error

import pytest

from shl import audit_cli, usage_cli
from shl.audit.scoring import make_schema
from shl.audit.settings import DEFAULTS_FILE, read_settings
from shl.config.policy_manager import ConfigManager
from shl.engine.translation import usage_tracker
from shl.engine.translation.language_models import cloud
from shl.engine.translation.language_models.services import SERVICES
from shl.engine.translation.language_models.settings import ModelSettingsError
from shl.utils import safe_http
from shl.utils.safe_http_common import SafeHTTPError

KEY = "secret-key-123"
CLOUD = ["ChatGPT", "Gemini", "Claude"]
DEFAULTS = json.loads(DEFAULTS_FILE.read_text("utf-8"))


def make_reply(service, text, tokens=100, done=True):
    """The answer of a service, in the form that its documentation tells."""
    return {
        "ChatGPT": {
            "status": "completed" if done else "incomplete",
            "output": [
                {"type": "reasoning", "summary": []},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": text}],
                },
            ],
            "usage": {"input_tokens": 60, "output_tokens": 40, "total_tokens": tokens},
        },
        "Gemini": {
            "candidates": [
                {
                    "finishReason": "STOP" if done else "MAX_TOKENS",
                    "content": {
                        "parts": [{"text": "hm", "thought": True}, {"text": text}]
                    },
                }
            ],
            "usageMetadata": {"totalTokenCount": tokens},
        },
        "Claude": {
            "stop_reason": "end_turn" if done else "max_tokens",
            "content": [
                {"type": "thinking", "thinking": ""},
                {"type": "text", "text": text},
            ],
            "usage": {"input_tokens": tokens - 40, "output_tokens": 40},
        },
    }[service]


MODELS = {
    "ChatGPT": {
        "data": [
            {"id": "big-1", "created": 1700000000},
            {"id": "big-2-2026-01-01", "created": 1800000000},
            {"id": "big-2", "created": 1800000000},
            {"id": "small-3", "created": 1900000000},
        ]
    },
    "Gemini": {
        "models": [
            {
                "name": "models/big-latest",
                "supportedGenerationMethods": ["generateContent"],
            },
            {"name": "models/voice", "supportedGenerationMethods": ["other"]},
        ]
    },
    "Claude": {
        "data": [
            {"id": "small-3", "created_at": "2026-05-01T00:00:00Z"},
            {
                "id": "big-9",
                "created_at": "2026-09-01T00:00:00Z",
                "capabilities": {"structured_outputs": {"supported": False}},
            },
            {
                "id": "big-2",
                "created_at": "2026-04-01T00:00:00Z",
                "capabilities": {"structured_outputs": {"supported": True}},
            },
            {"id": "big-1", "created_at": "2025-04-01T00:00:00Z"},
        ]
    },
}


def section(service, **changes):
    values = {"enabled": True, "model": "big-2", "retry_delay": 0, **changes}
    return {service: values}


def find_texts(question):
    """The texts that were sent, wherever the service wants them."""
    data = (
        question.get("input")
        or (question.get("contents") or [{}])[0].get("parts", [{}])[0].get("text")
        or question["messages"][0]["content"]
    )
    return json.loads(data)["texts"]


@pytest.fixture
def internet(monkeypatch):
    """The services. The requests are kept in internet.requests."""

    class Internet:
        def __init__(self):
            self.requests = []
            self.problems = []
            self.done = True

        def __call__(self, url, headers, question=None, timeout=10):
            self.requests.append((url, headers, question))
            service = next(
                name for name in CLOUD if url.startswith(SERVICES[name].url)
            )

            if self.problems:
                raise self.problems.pop(0)
            if question is None:
                return MODELS[service]

            items = [
                {
                    "number": text["number"],
                    "meaning": "x",
                    "reason": "Wrong.",
                    "fidelity": 10,
                    "fluency": 90,
                }
                for text in find_texts(question)
            ]
            return make_reply(
                service, json.dumps({"results": items}), done=self.done
            )

    found = Internet()
    monkeypatch.setattr(cloud, "safe_json_request", found)
    return found


@pytest.fixture
def keys(monkeypatch):
    for service in CLOUD:
        monkeypatch.setenv(DEFAULTS[service]["requires_env"][0], KEY)


@pytest.fixture
def run(tmp_path, monkeypatch, keys):
    folder = tmp_path / "locales"
    folder.mkdir()
    (folder / "eng.json").write_text('{"a": "Order", "b": "Open"}')
    (folder / "fin.json").write_text('{"a": "Tilaus", "b": "Avaa"}')

    def command(settings, *arguments, folder=folder):
        path = tmp_path / "policy.json"
        path.write_text(json.dumps({"providers": {}, "audit": settings}))
        monkeypatch.setattr(
            audit_cli, "ConfigManager", lambda: ConfigManager(path=path, env_path=None)
        )
        given = [str(folder), "--base-lang", "en"] if folder else []
        return audit_cli.main([*given, *arguments])

    return command


def http_error(status, message="x", kind="http_status"):
    body = json.dumps({"error": {"message": message}})
    return SafeHTTPError("failed", kind=kind, status_code=status, response_body=body)


# ----------------------------------------------------------------------
# The section has the structure of the providers
# ----------------------------------------------------------------------


def test_structure_is_the_same_as_in_the_providers(tmp_path):
    with ConfigManager(path=tmp_path / "new.json", env_path=None) as policy:
        providers, audits = policy.get_value("providers"), policy.get_value("audit")

    common = {"enabled", "priority", "timeout", "retry", "retry_delay", "requires_env"}

    for values in [*providers.values(), *audits.values()]:
        assert common <= set(values)

    assert not any(values["enabled"] for values in audits.values())


def test_each_service_is_turned_on_and_off(keys, monkeypatch):
    for values in DEFAULTS.values():
        for key in values["requires_env"]:
            monkeypatch.setenv(key, "key")

    everything = {
        name: {"enabled": True, "model": "m"} for name in SERVICES
    }

    for name in DEFAULTS:
        assert read_settings(everything, SERVICES).service == name
        everything[name]["enabled"] = False

    with pytest.raises(ModelSettingsError, match="No audit service is on"):
        read_settings(everything, SERVICES)


def test_priority_of_the_file_decides(keys):
    both = {**section("ChatGPT", priority=2), **section("Claude", priority=1)}

    assert read_settings(both, SERVICES).service == "Claude"
    assert read_settings(both, SERVICES, "chatgpt").service == "ChatGPT"


def test_service_that_is_off_cannot_be_chosen(keys):
    with pytest.raises(ModelSettingsError, match="Gemini is off"):
        read_settings(section("Claude"), SERVICES, "Gemini")


def test_service_without_its_key_is_passed_over(monkeypatch):
    for service in CLOUD:
        monkeypatch.delenv(DEFAULTS[service]["requires_env"][0], raising=False)

    both = {**section("ChatGPT", priority=1), **section("Ollama", priority=2)}
    assert read_settings(both, SERVICES).service == "Ollama"

    with pytest.raises(ModelSettingsError, match="ChatGPT needs OPENAI_API_KEY"):
        read_settings(section("ChatGPT"), SERVICES)


def test_name_of_the_key_is_read_from_the_file(run, internet, monkeypatch):
    monkeypatch.setenv("MY_OWN_KEY", "another")
    run(section("Claude", requires_env=["MY_OWN_KEY"]))

    assert internet.requests[0][1]["x-api-key"] == "another"


# ----------------------------------------------------------------------
# Questions and answers
# ----------------------------------------------------------------------


@pytest.mark.parametrize("service", CLOUD)
def test_texts_get_scores(run, internet, service, capsys):
    assert run(section(service)) == 1
    out = capsys.readouterr().out

    assert "Order -> Tilaus" in out and "fidelity 10" in out
    assert len(internet.requests) == 1

    # The scores are saved.
    run(section(service))
    assert len(internet.requests) == 1


@pytest.mark.parametrize("service", CLOUD)
def test_key_is_only_in_a_header(run, internet, service, capsys):
    run(section(service))
    url, headers, question = internet.requests[0]

    assert KEY in " ".join(headers.values())
    assert KEY not in url + json.dumps(question)
    assert KEY not in "".join(capsys.readouterr())


def test_schema_has_only_what_every_service_accepts():
    schema = cloud.make_strict_schema(make_schema(5))
    item = schema["properties"]["results"]["items"]

    assert not any(f'"{limit}"' in json.dumps(schema) for limit in cloud._LIMITS)
    assert schema["additionalProperties"] is item["additionalProperties"] is False
    assert set(item["required"]) == set(item["properties"])
    # The same for every group, so the service prepares it once.
    assert schema == cloud.make_strict_schema(make_schema(20))


@pytest.mark.parametrize("service", CLOUD)
def test_unfinished_answer_is_not_a_low_score(run, internet, service, capsys):
    internet.done = False
    assert run(section(service)) == 0
    assert "Not audited" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("service", "reply"),
    [
        (
            "ChatGPT",
            {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "refusal", "refusal": "No"}],
                    }
                ],
            },
        ),
        ("Gemini", {"promptFeedback": {"blockReason": "SAFETY"}}),
        ("Claude", {"stop_reason": "refusal", "content": []}),
        ("ChatGPT", {}),
        ("Gemini", {"candidates": [{"finishReason": "STOP"}]}),
        ("Claude", {"stop_reason": "end_turn"}),
    ],
)
def test_refusals_and_strange_answers(run, monkeypatch, service, reply, capsys):
    monkeypatch.setattr(cloud, "safe_json_request", lambda *_: reply)

    assert run(section(service)) == 0
    assert "Not audited" in capsys.readouterr().out


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 500, 529])
def test_temporary_error_is_tried_again(run, internet, status, caplog):
    internet.problems.append(http_error(status, "High demand."))

    assert run(section("Claude")) == 1
    assert len(internet.requests) == 2
    assert "Trying again: Claude: High demand." in caplog.text


def test_wrong_key_is_not_tried_again_or_shown(run, internet, capsys):
    internet.problems.append(http_error(401, f"Incorrect key: {KEY}"))

    assert run(section("ChatGPT")) == 2
    err = capsys.readouterr().err
    assert "did not accept the key in OPENAI_API_KEY" in err
    assert KEY not in err
    assert len(internet.requests) == 1


def test_key_is_removed_from_other_errors(run, internet, capsys):
    internet.problems.append(http_error(400, f"Bad key {KEY}\x1b[2J"))
    run(section("Gemini"))
    err = capsys.readouterr().err

    assert "Bad key ***" in err and "\x1b" not in err


def test_model_that_does_not_exist(run, internet, capsys):
    internet.problems.append(http_error(404, "model: big-2"))
    run(section("Claude"))

    assert "shl audit --models Claude" in capsys.readouterr().err


# ----------------------------------------------------------------------
# Models
# ----------------------------------------------------------------------


@pytest.mark.parametrize("service", ["ChatGPT", "Claude"])
def test_pattern_means_the_newest_model(run, internet, service, capsys):
    run(section(service, model="big-*"))

    assert internet.requests[-1][2]["model"] == "big-2"
    assert "big-2" in capsys.readouterr().out


def test_exact_name_needs_no_search(run, internet):
    run(section("Claude"))

    assert all(question for _, _, question in internet.requests)


def test_new_model_audits_the_texts_again(run, internet, monkeypatch):
    run(section("Claude", model="big-*"))
    new = {"id": "big-3", "created_at": "2027-01-01T00:00:00Z"}
    monkeypatch.setitem(
        MODELS, "Claude", {"data": [new, *MODELS["Claude"]["data"]]}
    )
    run(section("Claude", model="big-*"))

    assert internet.requests[-1][2]["model"] == "big-3"


def test_age_of_the_models_is_not_guessed(run, internet, capsys):
    assert run(section("Gemini", model="big-*")) == 2
    assert "exact name" in capsys.readouterr().err

    # Google itself moves such a name to the newest model.
    assert run(section("Gemini", model="big-latest")) == 1
    assert "/big-latest:generateContent" in internet.requests[-1][0]


def test_pattern_without_a_match(run, internet, capsys):
    assert run(section("Claude", model="huge-*")) == 2
    assert "no model that matches 'huge-*'" in capsys.readouterr().err


@pytest.mark.parametrize("service", CLOUD)
def test_models_are_shown_before_the_service_is_on(run, internet, service, capsys):
    assert run({}, "--models", service.lower(), folder=None) == 0
    out = capsys.readouterr().out

    assert "big-" in out and "voice" not in out and "big-9" not in out
    assert "in use" not in out
    assert all(question is None for _, _, question in internet.requests)


def test_model_in_use_is_marked(run, internet, capsys):
    run(section("Claude", model="big-*"), "--models", folder=None)
    lines = capsys.readouterr().out.splitlines()

    assert [line for line in lines if line.startswith("* ")] == [
        "* 2026-04-01  big-2"
    ]
    assert lines[0].endswith("small-3")


def test_folder_is_still_needed(run):
    with pytest.raises(SystemExit):
        run(section("Claude"), folder=None)


# ----------------------------------------------------------------------
# Costs
# ----------------------------------------------------------------------


@pytest.mark.parametrize("service", CLOUD)
def test_tokens_are_counted(run, internet, service, capsys):
    run(section(service))
    stats = usage_tracker.UsageTracker().get_stats()[service.lower()]

    assert (stats["month"]["characters"], stats["month"]["requests"]) == (100, 1)
    capsys.readouterr()
    usage_cli._show()
    assert f"{service.lower()} (tokens)" in capsys.readouterr().out


def test_wrong_answer_is_counted_too(run, internet):
    internet.done = False
    run(section("Claude"))
    stats = usage_tracker.UsageTracker().get_stats()["claude"]

    assert stats["total"]["characters"] == 100 * len(internet.requests)


def test_audit_stops_at_the_limit(run, internet, capsys):
    usage_tracker.UsageTracker().set_limit("claude", "month", 150)

    assert run(section("Claude", group_size=1)) == 1  # 100 and 200 tokens
    internet.requests.clear()

    assert run(section("Claude", group_size=1, model="big-1")) == 2
    assert "limit of 'claude' is full: 200 of 150" in capsys.readouterr().err
    assert internet.requests == []


# ----------------------------------------------------------------------
# The request itself
# ----------------------------------------------------------------------


def test_key_is_not_sent_to_another_address(monkeypatch):
    sent = []

    class Response(io.BytesIO):
        status = 200

    def open_url(request, timeout):
        sent.append(request)
        return Response(b'{"ok": 1}')

    monkeypatch.setattr(safe_http, "safe_urlopen", open_url)
    headers = {"x-api-key": KEY}
    assert safe_http.safe_json_request("https://a.test/", headers) == {"ok": 1}
    request = sent[0]
    assert (request.get_method(), request.get_header("X-api-key")) == ("GET", KEY)

    monkeypatch.setattr(safe_http, "is_safe_url", lambda _: True)
    redirected = safe_http._SafeRedirectHandler().redirect_request(
        request, None, 302, "Found", {}, "https://b.test/"
    )
    assert KEY not in str(redirected.header_items())


@pytest.mark.parametrize(
    ("body", "kind"), [(b"<html>", "invalid_response"), (b"[]", "invalid_response")]
)
def test_answer_that_is_not_an_object(monkeypatch, body, kind):
    monkeypatch.setattr(safe_http, "safe_urlopen", lambda *_, **__: io.BytesIO(body))

    with pytest.raises(SafeHTTPError) as error:
        safe_http.safe_json_request("https://a.test/", {}, {"a": 1})

    assert error.value.kind == kind


def test_connection_that_breaks(monkeypatch):
    def open_url(*_, **__):
        raise urllib.error.URLError(TimeoutError("slow"))

    monkeypatch.setattr(safe_http, "safe_urlopen", open_url)

    with pytest.raises(SafeHTTPError) as error:
        safe_http.safe_json_request("https://a.test/", {})

    assert error.value.kind == "timeout"
