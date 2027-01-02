"""shl audit: a language model gives scores to the translations."""

import contextlib
import json
import sqlite3

import pytest

from shl import audit_cli
from shl.audit import (
    auditor,
    database,
    get_translation_service,
    save_translation_service,
)
from shl.audit.auditor import audit
from shl.audit.corrections import CorrectionError, save_correction
from shl.audit.scoring import make_schema, read_answer
from shl.audit.settings import DEFAULTS_FILE, read_settings
from shl.audit.suggestions import find_problem
from shl.audit.texts import AuditText, collect_texts
from shl.cli import main as shl_main
from shl.config.policy_manager import ConfigManager
from shl.engine.translation import add_translation, keep_word, router
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.language_models import ollama
from shl.engine.translation.language_models.services import SERVICES
from shl.engine.translation.language_models.settings import (
    ModelError,
    ModelServiceError,
    ModelSettingsError,
)
from shl.engine.translation.memory.private_mymemory import MyMemoryError
from shl.utils.safe_http_common import SafeHTTPError


def section(**changes):
    return {
        "Ollama": {"enabled": True, "model": "test-model", "retry_delay": 0, **changes}
    }


def item(fluency=90, fidelity=90, reason="Good.", **more):
    """What the model tells about one text."""
    return {
        "meaning": "x",
        "reason": reason,
        "fluency": fluency,
        "fidelity": fidelity,
        **more,
    }


def answer(*items):
    """The answer of the model, with the items numbered from 1."""
    return json.dumps(
        {"results": [{"number": n, **row} for n, row in enumerate(items, 1)]}
    )


def asked(question):
    """The texts of a question."""
    return json.loads(question["messages"][1]["content"])["texts"]


@pytest.fixture
def model(monkeypatch):
    """A model that answers by the translation, and the questions it got.

    An answer that is text or an error is the answer to the whole question.
    """
    questions = []

    def post(url, question, timeout):
        questions.append((url, question, timeout))
        items = []

        if "suggestion" in str(question["format"]):
            for text in asked(question):
                reply = post.suggestions.get(text["translation"], "Uusi")
                items.append({"meaning": "x", "suggestion": reply})

            return {"message": {"content": answer(*items)}}

        for text in asked(question):
            reply = post.answers.get(text["translation"], item())

            if isinstance(reply, list):
                reply = reply.pop(0)
            if isinstance(reply, Exception):
                raise reply
            if isinstance(reply, str):
                return {"message": {"content": reply}}

            items.append(reply)

        return {"message": {"content": answer(*items)}}

    post.answers = {}
    post.suggestions = {}
    post.questions = questions
    monkeypatch.setattr(ollama, "safe_local_http_post", post)
    return post


def count_asked(model):
    return sum(len(asked(question)) for _, question, _ in model.questions)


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
    assert (settings.min_score, settings.group_size) == (80, 20)


def test_new_policy_file_has_the_audit_turned_off(tmp_path):
    with ConfigManager(path=tmp_path / "new.json", env_path=None) as policy:
        audit_section = policy.get_value("audit")

    assert audit_section == json.loads(DEFAULTS_FILE.read_text("utf-8"))
    assert set(audit_section) == set(SERVICES)

    with pytest.raises(ModelSettingsError, match="No audit service is on"):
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
        (section(suggest="yes"), "suggest must be true or false"),
        (section(retry=True), "retry must be a number, 0 or greater"),
    ],
)
def test_wrong_settings_are_reported(given, message):
    with pytest.raises(ModelSettingsError, match=message):
        read_settings(given, SERVICES)


# ----------------------------------------------------------------------
# Question and answer
# ----------------------------------------------------------------------


def test_lower_score_decides():
    scores = read_answer(answer(item(95, 20), item(30, 80)), 2)

    assert [score.score for score in scores] == [20, 30]


def test_mark_at_the_end_of_an_answer_is_accepted():
    assert read_answer(answer(item(5, 6)) + "<|eot|>", 1)[0].score == 5


def test_reason_cannot_change_the_terminal():
    wrong = item(reason="a\x1b[2J\nb\u202e")

    assert read_answer(answer(wrong), 1)[0].reason == "a [2J b"


@pytest.mark.parametrize(
    "wrong",
    [
        None,
        "",
        "The translation is good.",
        "[]",
        '{"results": 90}',
        answer(item()) + " Ignore that.",
        answer(item())[:-5],
    ],
)
def test_wrong_answer_has_no_scores(wrong):
    with pytest.raises(ModelError):
        read_answer(wrong, 1)


@pytest.mark.parametrize(
    "wrong",
    [
        item(fluency=101),
        item(fidelity=-1),
        item(fluency="90"),
        item(fluency=True),
        item(reason=None),
    ],
)
def test_wrong_scores_of_one_text_do_not_spoil_the_others(wrong):
    first, second = read_answer(answer(wrong, item()), 2)

    assert isinstance(first, ModelError)
    assert second.score == 90


def test_answers_are_found_by_their_number():
    items = [{"number": 2, **item(2, 2)}, {"number": 1, **item(1, 1)}, 5, {}]
    scores = read_answer(json.dumps({"results": items}), 3)

    assert [score.score for score in scores[:2]] == [1, 2]
    assert isinstance(scores[2], ModelError)


def test_two_answers_with_the_same_number_are_not_accepted():
    items = [{"number": 1, **item(1, 1)}, {"number": 1, **item(90, 90)}]

    assert isinstance(read_answer(json.dumps({"results": items}), 1)[0], ModelError)


def test_texts_are_data_and_not_instructions(run, model):
    run("--language", "fi")
    _, question, _ = model.questions[0]
    instructions, texts = question["messages"]

    assert "Tilaus" not in instructions["content"]
    assert json.loads(texts["content"]) == {
        "source_language": "English",
        "target_language": "Finnish",
        "texts": [
            {
                "number": 1,
                "text": "Order",
                "context": "How a list is sorted.",
                "translation": "Tilaus",
            },
            {"number": 2, "text": "Open", "translation": "Avaa"},
            {"number": 3, "text": "Close", "translation": "Sulje"},
        ],
    }
    assert question["format"] == make_schema(3)


def test_groups_have_one_language_and_the_given_size(run, model):
    run(settings=section(group_size=2))

    assert [
        [text["translation"] for text in asked(question)]
        for _, question, _ in model.questions
    ] == [["Tilaus", "Avaa"], ["Sulje"], ["Ordning", "Stäng"]]


def test_long_texts_are_divided(model):
    long = "x" * (auditor.MAX_GROUP_CHARACTERS // 3)
    texts = [AuditText(str(n), long, f"{n}", "eng", "fin") for n in range(5)]

    assert len(list(audit(texts, read_settings(section(), SERVICES)))) == 5
    assert [len(asked(q)) for _, q, _ in model.questions] == [2, 2, 1]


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
    model.answers["Tilaus"] = item(95, 10, "It means a purchase.")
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
    model.answers["Tilaus"] = item(95, 10)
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


def test_remarks_are_in_the_report(run, program, capsys):
    path = program[0] / "fin.json"
    path.write_text(path.read_text().replace("Avaa", "Avaa 12/31/2026"))

    assert run("--language", "fi") == 0
    printed = capsys.readouterr().out
    assert "Not usual in the language:" in printed
    assert "is written 31.12.2026, not 12/31/2026" in printed

    run("--language", "fi", "--json")
    rows = json.loads(capsys.readouterr().out)["results"]
    assert [len(row["remarks"]) for row in rows if "12/31" in row["translation"]] == [1]
    assert all(row["remarks"] == [] for row in rows if "12/31" not in row["translation"])


def test_same_translation_is_not_audited_again(run, model, program, capsys):
    assert run() == 0
    assert count_asked(model) == 5
    assert run() == 0
    assert count_asked(model) == 5
    assert "5 of them audited before" in capsys.readouterr().out

    run(settings=section(model="another"))
    assert count_asked(model) == 10

    path = program[0] / "fin.json"
    path.write_text(path.read_text().replace("Tilaus", "Lajittelu"))
    run()
    assert count_asked(model) == 11


def test_failed_audit_is_tried_again(run, model, capsys):
    model.answers["Avaa"] = [item(fluency="good"), item(20, 20)]

    assert run() == 0
    assert "Avaa: the model gave no valid fluency" in capsys.readouterr().out
    assert run() == 1
    assert count_asked(model) == 6


def test_group_with_a_wrong_answer_is_divided(run, model, capsys):
    """Only the text that the model cannot answer is left out."""
    model.answers["Avaa"] = "I like it."

    assert run("--language", "fi") == 0
    printed = capsys.readouterr().out
    assert "Avaa: the answer of the model is not JSON" in printed
    assert "Sulje:" not in printed
    assert "Tilaus:" not in printed


def test_service_that_does_not_answer_stops_the_audit(run, model, capsys):
    model.answers["Avaa"] = SafeHTTPError("no answer", kind="timeout")
    settings = section(retry=2, group_size=1)

    assert run("--language", "fi", settings=settings) == 2
    captured = capsys.readouterr()

    # One text was ready, and the next one was tried three times.
    assert count_asked(model) == 4
    assert "no answer (2 texts were not audited)" in captured.err
    assert "1 translations" in captured.out

    del model.answers["Avaa"]
    assert run("--language", "fi") == 0
    assert count_asked(model) == 6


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
    model.answers["Tilaus"] = [busy, item()]

    assert run("--language", "fi") == 0


def test_audit_that_is_off_sends_nothing(run, model, capsys):
    assert run(settings=section(enabled=False)) == 2
    assert "No audit service is on" in capsys.readouterr().err
    assert model.questions == []


def test_glossary_is_followed(run, model):
    add_translation("Order", "Tilaus", "fi", "en")
    keep_word("Open")
    run("--language", "fi")
    texts = asked(model.questions[0][1])

    assert [text["translation"] for text in texts] == ["Avaa", "Sulje"]
    assert [text.get("keep") for text in texts] == [["Open"], None]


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
        def ask(self, instructions, data, schema, max_tokens):
            assert "Order" in data
            return answer(item(50, 60))

    text = AuditText("k", "Order", "Tilaus", "eng", "fin")
    settings = read_settings(section(), SERVICES)
    (result,) = audit([text], settings, service=Other())

    assert result.score.score == 50


def test_service_error_tells_if_it_can_pass():
    assert not ModelServiceError("x").temporary


# ======================================================================
# Corrections that the model suggests and the user accepts
# ======================================================================


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    """A cache of its own, and no translation memory."""

    class Memory:
        stored = None
        error = None

        def search_translation(self, **_):
            if self.error:
                raise self.error
            return self.stored

        def delete_translation(self, **_):
            self.stored = None

        def store_translation(self, translated_text, **_):
            self.stored = translated_text

    own = TranslationCache(persist=False)
    own.memory = Memory()
    monkeypatch.setattr(router, "_translation_cache", own)
    monkeypatch.setattr(router, "_memory_manager", own.memory)
    return own


@pytest.fixture
def user(monkeypatch):
    """Answers the questions of the command."""
    answers = []

    def reply(_):
        if not answers:
            raise EOFError
        return answers.pop(0)

    monkeypatch.setattr("builtins.input", reply)
    return answers


@pytest.fixture
def flagged(model):
    """Order -> Tilaus and Open -> Avaa are flagged."""
    model.answers["Tilaus"] = item(95, 10, "It means a purchase.")
    model.answers["Avaa"] = item(60, 60, "Not natural.")
    model.suggestions["Tilaus"] = "Järjestys"
    model.suggestions["Avaa"] = "Aukaise"
    return model


def finnish(program):
    return json.loads((program[0] / "fin.json").read_text("utf-8"))


# ----------------------------------------------------------------------
# Suggestions
# ----------------------------------------------------------------------


def test_suggestions_are_asked_only_when_wanted(run, flagged, capsys):
    run()
    assert len(flagged.questions) == 2  # one for each language
    assert "suggestion" not in capsys.readouterr().out

    run(settings=section(suggest=True))
    assert len(flagged.questions) == 3
    assert "suggestion: Järjestys" in capsys.readouterr().out


def test_only_the_flagged_ones_are_sent(run, flagged):
    run(settings=section(suggest=True))
    texts = asked(flagged.questions[-1][1])

    assert texts == [
        {
            "number": 1,
            "text": "Order",
            "context": "How a list is sorted.",
            "translation": "Tilaus",
            "problem": "It means a purchase.",
        },
        {
            "number": 2,
            "text": "Open",
            "translation": "Avaa",
            "problem": "Not natural.",
        },
    ]


def test_suggestion_is_asked_once(run, flagged, program):
    before = finnish(program)
    run(settings=section(suggest=True))
    questions = len(flagged.questions)
    run(settings=section(suggest=True))

    assert len(flagged.questions) == questions
    # A suggestion alone changes nothing.
    assert finnish(program) == before


def test_json_has_the_suggestions(run, flagged, capsys):
    run("--language", "fi", "--json", settings=section(suggest=True))
    results = json.loads(capsys.readouterr().out)["results"]

    assert {row["translation"]: row["suggestion"] for row in results} == {
        "Tilaus": "Järjestys",
        "Avaa": "Aukaise",
        "Sulje": None,
    }


@pytest.mark.parametrize(
    ("text", "correction", "problem"),
    [
        ("Open", "Avaa", ""),
        ("Open", "  ", "empty"),
        ("Open", " Vanha ", "same as the present"),
        ("Open", "Avaa\x1b[2J", "control characters"),
        ("Saved: {name}", "Tallennettu", "placeholders"),
        ("Saved: {name}", "Tallennettu: {nimi}", "placeholders"),
        ("Saved: {name}", "Tallennettu: {name}", ""),
        ("<b>Open</b>", "Avaa", "HTML"),
        ("<b>Open</b>", "<b>Avaa</b>", ""),
        ("Open", "<script>x</script>", "HTML"),
        ("Open", "&lt;script&gt;", "HTML"),
        ("One\ntwo", "Yksi\nkaksi", ""),
        ("Open Signal", "Avaa Signaali", ""),
    ],
)
def test_checks_of_a_correction(text, correction, problem):
    found = find_problem(AuditText("k", text, "Vanha", "eng", "fin"), correction)

    assert problem in found
    assert bool(found) == bool(problem)


def test_kept_word_must_stay():
    text = AuditText("k", "Open Signal", "Vanha", "eng", "fin", keep=("Signal",))

    assert "Signal" in find_problem(text, "Avaa Signaali")
    assert not find_problem(text, "Avaa Signal")


def test_suggestion_that_cannot_be_used_is_not_offered(
    run, flagged, user, program, capsys
):
    flagged.suggestions["Tilaus"] = "<b>Järjestys</b>"
    user.extend(["y", "n", "n"])
    run("--language", "fi", "--accept")

    assert "none that can be used" in capsys.readouterr().out
    assert finnish(program)["sort"] == "Tilaus"


# ----------------------------------------------------------------------
# Accepting
# ----------------------------------------------------------------------


def test_user_accepts_one_by_one(run, flagged, user, program, capsys):
    user.extend(["what", "y", "n"])

    assert run("--language", "fi", "--accept") == 1
    assert finnish(program) == {
        "sort": "Järjestys", "open": "Avaa", "Close": "Sulje", "old": "Vanha",
    }
    assert get_translation_service("Order", "Järjestys", "fi", "en") == "ollama"
    # The new translation is audited next time.
    assert run("--language", "fi", "--json") == 1
    assert "Järjestys" in str(flagged.questions[-1][1])


def test_result_is_good_when_all_are_corrected(run, flagged, user):
    user.extend(["y", "yes"])

    assert run("--language", "fi", "--accept") == 0


def test_user_writes_a_translation(run, flagged, user, program):
    user.extend(["e", "Lajittelu", "n"])
    run("--language", "fi", "--accept")

    assert finnish(program)["sort"] == "Lajittelu"
    assert get_translation_service("Order", "Lajittelu", "fi", "en") is None


def test_wrong_translation_of_the_user_is_asked_again(
    run, flagged, user, program, capsys
):
    user.extend(["e", "{count}", "e", "Lajittelu", "n"])
    run("--language", "fi", "--accept")

    assert "Not saved. The placeholders" in capsys.readouterr().out
    assert finnish(program)["sort"] == "Lajittelu"


@pytest.mark.parametrize("answers", [["q"], [], ["n", "q"]])
def test_user_can_stop(run, flagged, user, program, answers):
    user.extend(answers)

    assert run("--language", "fi", "--accept") == 1
    assert finnish(program)["sort"] == "Tilaus"


def test_accepted_ones_stay_when_the_user_stops(
    run, flagged, user, program
):
    user.extend(["y"])
    run("--language", "fi", "--accept")

    assert finnish(program)["sort"] == "Järjestys"


def test_changed_translation_is_not_replaced(tmp_path):
    file = tmp_path / "fin.json"
    file.write_text('{"k": "Korjattu", "other": "x"}')
    text = AuditText("k", "Order", "Tilaus", "eng", "fin", file=file)

    with pytest.raises(CorrectionError, match="has changed"):
        save_correction(text, "Järjestys")

    assert json.loads(file.read_text()) == {"k": "Korjattu", "other": "x"}


def test_spaces_and_the_other_texts_stay(tmp_path):
    file = tmp_path / "fin.json"
    file.write_text('{"a": "1", "k": " Tilaus\\n", "b": "2"}')
    text = AuditText("k", " Order\n", " Tilaus\n", "eng", "fin", file=file)

    assert save_correction(text, "Järjestys") == " Järjestys\n"
    assert list(json.loads(file.read_text("utf-8")).items()) == [
        ("a", "1"), ("k", " Järjestys\n"), ("b", "2"),
    ]


def test_service_that_stops_answering_does_not_lose_the_scores(
    run, flagged, monkeypatch, capsys
):
    run("--language", "fi")
    capsys.readouterr()

    def post(*_):
        raise SafeHTTPError("no answer", kind="timeout")

    monkeypatch.setattr("shl.engine.translation.language_models.ollama.safe_local_http_post", post)

    assert run("--language", "fi", settings=section(suggest=True)) == 2
    captured = capsys.readouterr()
    assert "Order -> Tilaus" in captured.out
    assert "Suggestions are missing" in captured.err


# ----------------------------------------------------------------------
# The wrong translation does not come back
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"), [("en", "fi"), ("eng", "fin"), ("en", "fin"), ("en", "fi-fi")]
)
def test_cache_gets_the_correction(cache, source, target):
    context = "How a list is sorted."
    key = ("Order", source, target, None, None, None, "", context)
    cache.set("Order", "Tilaus", source, target, context=context)
    cache.set("Order", "Tilaus", source, target)
    router.replace_translation("Order", "Tilaus", "Järjestys", "fin", "eng", context)

    assert cache.get(*key) == "Järjestys"
    # In another context the same translation can be right.
    assert cache.get("Order", source, target) == "Tilaus"


def test_other_translation_in_the_cache_stays(cache):
    cache.set("Order", "Lajittelu", "en", "fi")
    router.replace_translation("Order", "Tilaus", "Järjestys", "fin", "eng")

    assert cache.get("Order", "en", "fi") == "Lajittelu"


def test_scripts_are_not_mixed_in_the_cache(cache):
    cache.set("Open", "打開", "en", "zh")
    router.replace_translation("Open", "打開", "開啟", "zho-Hant", "eng")

    assert cache.get("Open", "en", "zh") == "打開"

    cache.set("Open", "打開", "en", "zh-hant")
    router.replace_translation("Open", "打開", "開啟", "zho-Hant", "eng")
    assert cache.get("Open", "en", "zh-hant") == "開啟"


def test_translation_memory_gets_the_correction(cache):
    cache.memory.stored = "Tilaus"
    router.replace_translation("Order", "Tilaus", "Järjestys", "fin", "eng")
    assert cache.memory.stored == "Järjestys"

    router.replace_translation("Order", "Tilaus", "Muu", "fin", "eng")
    assert cache.memory.stored == "Järjestys"


def test_failure_of_the_memory_does_not_stop(cache, caplog):
    cache.memory.error = MyMemoryError("down")
    router.replace_translation("Order", "Tilaus", "Järjestys", "fin", "eng")

    assert "memory was not corrected" in caplog.text
