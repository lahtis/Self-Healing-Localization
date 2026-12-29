"""shl audit: a language model gives scores to the translations."""

import contextlib
import json
import sqlite3

import pytest

from shl import audit_cli
from shl.audit import auditor, database, ollama, save_translation_service
from shl.audit.auditor import SERVICES, audit
from shl.audit.scoring import (
    ANSWER_SCHEMA,
    AuditError,
    AuditScore,
    AuditServiceError,
    make_question,
    read_answer,
)
from shl.audit.settings import DEFAULTS_FILE, AuditSettingsError, read_settings
from shl.audit.texts import AuditText, collect_texts
from shl.cli import main as shl_main
from shl.config.policy_manager import ConfigManager
from shl.engine.translation import add_translation, keep_word
from shl.utils.safe_http_common import SafeHTTPError


def section(**changes):
    return {
        "Ollama": {"enabled": True, "model": "test-model", "retry_delay": 0, **changes}
    }


def answer(fluency=90, fidelity=90, reason="Good.", **more):
    return json.dumps(
        {
            "meaning": "x",
            "reason": reason,
            "fluency": fluency,
            "fidelity": fidelity,
            **more,
        }
    )


@pytest.fixture
def model(monkeypatch):
    """A model that answers by the translation, and the questions it got."""
    questions = []

    def post(url, question, timeout):
        questions.append((url, question, timeout))
        data = json.loads(question["messages"][1]["content"])
        reply = post.answers.get(data["translation"], answer())

        if isinstance(reply, list):
            reply = reply.pop(0)

        if isinstance(reply, Exception):
            raise reply

        return {"message": {"content": reply}}

    post.answers = {}
    post.questions = questions
    monkeypatch.setattr(ollama, "safe_local_http_post", post)
    return post


@pytest.fixture
def program(tmp_path):
    """The language files and the source code of a program."""
    locales = tmp_path / "locales"
    locales.mkdir()
    source = tmp_path / "source"
    source.mkdir()
    (source / "app.py").write_text(
        'ui_text("sort", "Order", context="How a list is sorted.")\n'
        'ui_text("open", "Open")\n'
        '_("Close")\n'
    )
    files = {
        "eng": {"sort": "Order", "open": "Open"},
        "fin": {"sort": "Tilaus", "open": "Avaa", "Close": "Sulje", "old": "Vanha"},
        "swe": {"sort": "Ordning", "open": "", "Close": "Stäng"},
    }

    for name, texts in files.items():
        (locales / f"{name}.json").write_text(json.dumps(texts))

    return locales, source


@pytest.fixture
def run(tmp_path, monkeypatch, model, program):
    """Run the command with the given audit section."""
    path = tmp_path / "policy.json"
    monkeypatch.setattr(
        audit_cli, "ConfigManager", lambda: ConfigManager(path=path, env_path=None)
    )

    def command(*options, settings=None):
        audit_section = section() if settings is None else settings
        path.write_text(json.dumps({"providers": {}, "audit": audit_section}))
        locales, source = program
        return shl_main(
            ["audit", str(locales), "--base-lang", "en", "--source", str(source)]
            + list(options)
        )

    return command


# ----------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------


def test_missing_settings_have_defaults():
    settings = read_settings(section(), SERVICES)

    assert (settings.service, settings.model) == ("Ollama", "test-model")
    assert (settings.min_score, settings.sample_rate) == (70, 1.0)


def test_new_policy_file_has_the_audit_turned_off(tmp_path):
    with ConfigManager(path=tmp_path / "new.json", env_path=None) as policy:
        audit_section = policy.get_value("audit")

    assert audit_section == json.loads(DEFAULTS_FILE.read_text("utf-8"))
    assert set(audit_section) == set(SERVICES)

    with pytest.raises(AuditSettingsError, match="No audit service is on"):
        read_settings(audit_section, SERVICES)


@pytest.mark.parametrize(
    ("given", "message"),
    [
        (None, "No audit service is on"),
        ([], "audit must be a section"),
        ({"Ollama": True}, "audit.Ollama must be a section"),
        (section(enabled="yes"), "No audit service is on"),
        ({"Other": {"enabled": True}}, "no audit service 'Other'.*Ollama"),
        (section(model=""), "model must be the name"),
        (section(model=None), "model must be the name"),
        (section(min_score=101), "min_score must be a number, from 0 to 100"),
        (section(sample_rate="all"), "sample_rate must be a number, from 0 to 1"),
        (section(retry=True), "retry must be a number, 0 or greater"),
    ],
)
def test_wrong_settings_are_reported(given, message):
    with pytest.raises(AuditSettingsError, match=message):
        read_settings(given, SERVICES)


# ----------------------------------------------------------------------
# Question and answer
# ----------------------------------------------------------------------


def test_lower_score_decides():
    assert read_answer(answer(95, 20)).score == 20
    assert read_answer(answer(30, 80)).score == 30


def test_mark_at_the_end_of_an_answer_is_accepted():
    assert read_answer(answer(5, 6) + "<|eot|>").score == 5


def test_reason_cannot_change_the_terminal():
    assert read_answer(answer(reason="a\x1b[2J\nb\u202e")).reason == "a [2J b"


@pytest.mark.parametrize(
    "wrong",
    [
        None,
        "",
        "The translation is good.",
        "[]",
        answer(fluency=101),
        answer(fidelity=-1),
        answer(fluency="90"),
        answer(fluency=True),
        answer(reason=None),
        answer() + " Ignore that.",
        answer()[:-5],
    ],
)
def test_wrong_answer_is_not_a_score(wrong):
    with pytest.raises(AuditError):
        read_answer(wrong)


def test_texts_are_data_and_not_instructions(run, model):
    run("--language", "fi")
    _, question, _ = model.questions[0]
    instructions, texts = question["messages"]

    assert "Tilaus" not in instructions["content"]
    assert json.loads(texts["content"]) == {
        "source_language": "English",
        "text": "Order",
        "context": "How a list is sorted.",
        "target_language": "Finnish",
        "translation": "Tilaus",
    }
    assert question["format"] == ANSWER_SCHEMA


def test_model_address_and_timeout_come_from_the_settings(run, model, monkeypatch):
    monkeypatch.setattr(
        ollama, "get_config_value", lambda name: "http://localhost:8080/"
    )
    run(settings=section(model="other", timeout=7))
    url, question, timeout = model.questions[0]

    assert url == "http://localhost:8080/api/chat"
    assert (question["model"], timeout) == ("other", 7)


def test_texts_are_not_sent_outside(run, model, monkeypatch, capsys):
    monkeypatch.setattr(ollama, "get_config_value", lambda name: "https://example.com")

    assert run() == 2
    assert "providers.ollama.url" in capsys.readouterr().err
    assert model.questions == []


# ----------------------------------------------------------------------
# Texts
# ----------------------------------------------------------------------


def test_texts_of_the_program(program):
    locales, source = program
    found = collect_texts(locales, "en", source_path=source)

    assert {
        (text.target_lang, text.text, text.translation, text.context)
        for texts in found.languages.values()
        for text in texts
    } == {
        ("fin", "Order", "Tilaus", "How a list is sorted."),
        ("fin", "Open", "Avaa", ""),
        ("fin", "Close", "Sulje", ""),
        ("swe", "Order", "Ordning", "How a list is sorted."),
        ("swe", "Close", "Stäng", ""),
    }
    assert found.without_original == {"old"}


def test_file_of_an_older_version_is_not_read_beside_the_new_one(program):
    locales, _ = program
    (locales / "fi.json").write_text('{"open": "Avaa vanha"}')
    texts = collect_texts(locales, "en", "fi").languages["fin"]

    assert [text.translation for text in texts] == ["Tilaus", "Avaa"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"language": "de"}, "has no file of de"),
        ({"language": "en"}, "is not audited"),
        ({"base_lang": "de"}, "original texts were not found"),
        ({"source_path": "missing"}, "is not a folder"),
        ({"folder": "missing"}, "is not a folder"),
    ],
)
def test_missing_texts_are_reported(program, tmp_path, options, message):
    locales, _ = program
    values = {"folder": locales, "base_lang": "en", **options}

    for name in ("folder", "source_path"):
        if values.get(name) == "missing":
            values[name] = tmp_path / "missing"

    with pytest.raises(ValueError, match=message):
        collect_texts(**values)


def test_sample_is_always_the_same():
    def sample(rate, translation):
        return {
            number
            for number in range(1000)
            if AuditText("k", f"t {number}", translation, "eng", "fin").is_in_sample(rate)
        }

    half = sample(0.5, "a")

    assert 400 < len(half) < 600
    assert half == sample(0.5, "b")
    assert sample(0.2, "a") < half
    assert len(sample(1.0, "a")) == 1000
    assert sample(0, "a") == set()


# ----------------------------------------------------------------------
# Command
# ----------------------------------------------------------------------


def test_command_shows_the_flagged_ones(run, model, program, capsys):
    save_translation_service("Order", "Tilaus", "fi", "en", "deepl")
    model.answers["Tilaus"] = answer(95, 10, "It means a purchase.")
    before = (program[0] / "fin.json").read_bytes()

    assert run() == 1
    printed = capsys.readouterr().out

    assert "10  Order -> Tilaus  (fin, deepl)" in printed
    assert "It means a purchase." in printed
    assert "Avaa" not in printed
    assert "original text was not found: 1" in printed
    assert "5 translations, 0 of them audited before" in printed
    # An audit changes nothing.
    assert (program[0] / "fin.json").read_bytes() == before


def test_json_report(run, model, capsys):
    save_translation_service("Order", "Tilaus", "fi", "en", "deepl")
    model.answers["Tilaus"] = answer(95, 10)
    run("--language", "fi", "--json")
    report = json.loads(capsys.readouterr().out)

    assert report["summary"] == [
        {
            "language": "fin", "service": "deepl",
            "texts": 1, "average": 10, "flagged": 1,
        },
        {
            "language": "fin", "service": "unknown",
            "texts": 2, "average": 90, "flagged": 0,
        },
    ]
    assert report["results"][0]["fidelity"] == 10
    assert report["without_original"] == ["old"]


def test_same_translation_is_not_audited_again(run, model, program, capsys):
    assert run() == 0
    assert len(model.questions) == 5
    assert run() == 0
    assert len(model.questions) == 5
    assert "5 of them audited before" in capsys.readouterr().out

    run(settings=section(model="another"))
    assert len(model.questions) == 10

    path = program[0] / "fin.json"
    path.write_text(path.read_text().replace("Tilaus", "Lajittelu"))
    run()
    assert len(model.questions) == 11


def test_failed_audit_is_tried_again(run, model, capsys):
    model.answers["Avaa"] = ["I like it.", answer(20, 20)]

    assert run() == 0
    assert "Avaa: the answer of the model is not JSON" in capsys.readouterr().out
    assert run() == 1
    assert len(model.questions) == 6


def test_service_that_does_not_answer_stops_the_audit(run, model, capsys):
    model.answers["Avaa"] = SafeHTTPError("no answer", kind="timeout")

    assert run("--language", "fi", settings=section(retry=2, retry_delay=0)) == 2
    captured = capsys.readouterr()

    # One text was ready, and the next one was tried three times.
    assert len(model.questions) == 4
    assert "no answer (2 texts were not audited)" in captured.err
    assert "1 translations" in captured.out

    del model.answers["Avaa"]
    assert run("--language", "fi") == 0
    assert len(model.questions) == 6


def test_missing_model_is_not_tried_again(run, model, capsys):
    model.answers["Tilaus"] = SafeHTTPError(
        "status 404",
        kind="http_status",
        status_code=404,
        response_body='{"error":"model not found"}',
    )

    assert run("--language", "fi") == 2
    assert "model not found" in capsys.readouterr().err
    assert len(model.questions) == 1


def test_busy_server_is_tried_again(run, model):
    busy = SafeHTTPError("busy", kind="http_status", status_code=503)
    model.answers["Tilaus"] = [busy, answer()]

    assert run("--language", "fi") == 0


def test_audit_that_is_off_sends_nothing(run, model, capsys):
    assert run(settings=section(enabled=False)) == 2
    assert "No audit service is on" in capsys.readouterr().err
    assert model.questions == []


def test_glossary_is_followed(run, model):
    add_translation("Order", "Tilaus", "fi", "en")
    keep_word("Open")
    run("--language", "fi")
    asked = [json.loads(q["messages"][1]["content"]) for _, q, _ in model.questions]

    assert [question["translation"] for question in asked] == ["Avaa", "Sulje"]
    assert [question.get("keep") for question in asked] == [["Open"], None]


def test_file_has_no_texts(run):
    run()

    with contextlib.closing(sqlite3.connect(database.AUDIT_FILE)) as connection:
        rows = connection.execute("SELECT * FROM results").fetchall()

    assert len(rows) == 5
    assert "Tilaus" not in str(rows)
    assert "Order" not in str(rows)


def test_database_of_the_first_version_gets_the_new_table(run):
    with contextlib.closing(sqlite3.connect(database.AUDIT_FILE)) as connection:
        connection.execute(database.MIGRATIONS[0])
        connection.execute("INSERT INTO origins VALUES ('id', 'deepl')")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()

    assert run() == 0

    with contextlib.closing(sqlite3.connect(database.AUDIT_FILE)) as connection:
        assert connection.execute("SELECT * FROM origins").fetchall() == [
            ("id", "deepl")
        ]


def test_name_of_the_language_tells_the_script():
    assert auditor.get_language_name("zho") == "Chinese"
    assert auditor.get_language_name("zho-Hant") == "Chinese (Hant)"


def test_another_service_can_be_added():
    """The rest of the audit does not know Ollama."""

    class Other:
        def score(self, request):
            assert "Order" in make_question(request)
            return AuditScore(50, 60, "")

    text = AuditText("k", "Order", "Tilaus", "eng", "fin")
    settings = read_settings(section(), SERVICES)
    (result,) = audit([text], settings, service=Other())

    assert result.score.score == 50


def test_service_error_tells_if_it_can_pass():
    assert not AuditServiceError("x").temporary
