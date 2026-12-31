"""Counts what each service translates, and stops at its limits."""

import io
import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from shl import cli, usage_cli
from shl.engine.translation import router, usage_tracker
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.exceptions import (
    InvalidRequestError,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    TranslationError,
    UnchangedTranslationError,
)
from shl.engine.translation.providers import deepl
from shl.engine.translation.usage_tracker import UsageTracker
from shl.utils import language_file
from shl.utils.safe_http_common import SafeHTTPError

ROOT = Path(language_file.__file__).parents[2]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    """The variables of .env."""
    values = {}
    monkeypatch.setattr(usage_tracker, "get_env_value", values.get)
    return values


@pytest.fixture
def today(monkeypatch):
    """Changes the date."""

    def change(day):
        monkeypatch.setattr(usage_tracker, "_today", lambda: day)

    change("2026-12-30")
    return change


@pytest.fixture
def path(tmp_path):
    return tmp_path / "folder" / "usages.sql"


@pytest.fixture
def tracker(path):
    return UsageTracker(path)


def use(tracker, service, text, given=()):
    with tracker.count(service, text, given):
        pass


def used(tracker, service="deepl", period="day"):
    counts = tracker.get_stats().get(service, {}).get(period, {})
    return counts.get("characters", 0), counts.get("requests", 0)


def test_characters_and_requests_are_counted(tracker, path):
    use(tracker, "deepl", "Avaa")
    use(tracker, "deepl", "ÄÖ")
    use(tracker, "local", "a")

    assert used(tracker) == (6, 2)
    assert used(UsageTracker(path), "local") == (1, 1)


@pytest.mark.parametrize("period", ["day", "month", "total"])
def test_text_that_does_not_fit_is_not_sent(tracker, period):
    tracker.set_limit("deepl", period, 5)
    use(tracker, "deepl", "1234")

    with pytest.raises(RateLimitExceededError), tracker.count("deepl", "12"):
        pytest.fail("the text was sent")

    use(tracker, "deepl", "1")
    use(tracker, "local", "a service without a limit")

    assert used(tracker) == (5, 2)


def test_day_and_month_change(tracker, today):
    tracker.set_limit("deepl", "day", 4)
    tracker.set_limit("deepl", "month", 6)
    use(tracker, "deepl", "1234")

    with pytest.raises(RateLimitExceededError, match=r"\(day\)"):
        use(tracker, "deepl", "1")

    today("2026-12-31")
    use(tracker, "deepl", "12")
    with pytest.raises(RateLimitExceededError, match=r"\(month\)"):
        use(tracker, "deepl", "1")
    assert used(tracker) == (2, 1)
    assert used(tracker, period="month") == (6, 2)

    today("2027-01-01")
    use(tracker, "deepl", "1234")
    assert used(tracker, period="month") == (4, 1)


def test_total_limit_never_starts_again(tracker, today):
    tracker.set_limit("deepl", "total", 5)
    use(tracker, "deepl", "1234")
    today("2030-01-01")

    with pytest.raises(RateLimitExceededError, match="total"):
        use(tracker, "deepl", "12")

    use(tracker, "deepl", "1")
    assert used(tracker, period="total") == (5, 2)


def test_text_that_is_too_long_is_not_sent(tracker, caplog):
    tracker.set_limit("deepl", "text", 3)

    with pytest.raises(RateLimitExceededError, match="at most 3"):
        use(tracker, "deepl", "1234")

    use(tracker, "deepl", "ääk")
    assert used(tracker) == (3, 1)
    assert caplog.text == ""


def test_known_limits_of_mymemory(tracker, env):
    """https://mymemory.translated.net/doc/usagelimits.php"""

    def limits():
        stats = tracker.get_stats()["mymemory"]
        return stats["day"]["limit"], stats["text"]["limit"]

    assert limits() == (5000, 500)
    env["MYMEMORY_EMAIL"] = "somebody@example.com"
    assert limits() == (50000, 500)


def test_known_limits_of_one_text(tracker):
    """The limits that are the same in every plan of the service.

    Microsoft: learn.microsoft.com, Translator service limits
    Papago: api.ncloud-docs.com, Papago text translation
    Yandex: yandex-cloud/cloudapi, translation_service.proto
    """
    stats = tracker.get_stats()

    assert {name: service["text"]["limit"] for name, service in stats.items()} == {
        "microsoft_translator": 50000,
        "mymemory": 500,
        "papago": 5000,
        "yandex": 10000,
    }
    # These depend on the plan.
    assert [name for name in stats if stats[name]["month"]["limit"]] == []


def test_known_limits_are_for_real_services():
    known = json.loads(usage_tracker.KNOWN_LIMITS_FILE.read_text())
    assert known.keys() <= router._POLICY_PROVIDER_NAMES.keys()


def test_email_given_in_the_call_raises_the_limit(tracker):
    for _ in range(10):
        use(tracker, "mymemory", "x" * 500)

    with pytest.raises(RateLimitExceededError):
        use(tracker, "mymemory", "x")

    use(tracker, "mymemory", "x", {"MYMEMORY_EMAIL"})


@pytest.mark.parametrize("amount", [7, 0, None])
def test_own_limit_replaces_the_known_limits(tracker, path, env, amount):
    env["MYMEMORY_EMAIL"] = "somebody@example.com"
    tracker.set_limit("mymemory", "day", amount)

    # The known limits are not added again.
    stats = UsageTracker(path).get_stats()["mymemory"]
    assert stats["day"]["limit"] == amount
    assert stats["text"]["limit"] == 500


@pytest.mark.parametrize(
    "period, amount", [("week", 1), ("day", -1), ("day", 1.5), ("day", True)]
)
def test_wrong_limit_is_refused(tracker, period, amount):
    with pytest.raises(ValueError):
        tracker.set_limit("deepl", period, amount)


def test_full_limit_is_logged_once_a_day(tracker, today, caplog):
    tracker.set_limit("deepl", "day", 0)

    for day in ("2026-12-30", "2026-12-30", "2026-12-31"):
        today(day)
        with pytest.raises(RateLimitExceededError):
            use(tracker, "deepl", "a")

    assert caplog.text.count("is full") == 2


@pytest.mark.parametrize(
    "error, counted",
    [(TranslationError, (0, 0)), (UnchangedTranslationError, (4, 1))],
)
def test_only_answers_are_counted(tracker, error, counted):
    with pytest.raises(error), tracker.count("deepl", "Open"):
        raise error

    assert used(tracker) == counted


def test_failure_after_midnight_is_given_back_to_the_right_day(tracker, today):
    with pytest.raises(TranslationError), tracker.count("deepl", "1234"):
        today("2026-12-31")
        use(tracker, "deepl", "12")
        raise TranslationError

    assert used(tracker) == (2, 1)
    assert used(tracker, period="month") == (2, 1)


def test_reset_keeps_the_limits(tracker):
    tracker.set_limit("deepl", "month", 9)
    for service in ("deepl", "google", "local"):
        use(tracker, service, "a")

    tracker.reset("deepl")
    assert (used(tracker), used(tracker, "local")) == ((0, 0), (1, 1))
    tracker.reset()
    assert used(tracker, "local") == (0, 0)
    assert tracker.get_stats()["deepl"]["month"]["limit"] == 9


def test_broken_file_does_not_stop_translation(tracker, path, caplog):
    path.parent.mkdir()
    path.write_text("this is not a database, but a file of the user" * 50)
    before = path.read_bytes()

    use(tracker, "deepl", "abc")
    use(tracker, "deepl", "abc")

    assert used(tracker) == (6, 2)
    assert path.read_bytes() == before
    assert caplog.text.count("cannot be used") == 1


def test_limit_works_when_the_file_cannot_be_written(tmp_path):
    (tmp_path / "file").write_text("")
    tracker = UsageTracker(tmp_path / "file" / "usages.sql")
    tracker.set_limit("deepl", "day", 3)
    use(tracker, "deepl", "abc")

    with pytest.raises(RateLimitExceededError):
        use(tracker, "deepl", "a")


def test_program_that_holds_the_file_does_not_stop_others(
    tracker, path, monkeypatch
):
    monkeypatch.setattr(usage_tracker, "LOCK_TIMEOUT_SECONDS", 0.05)
    tracker.reset()
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")

    use(tracker, "deepl", "abc")

    other.execute("ROLLBACK")
    other.close()


def test_threads_do_not_exceed_the_limit_together(tracker):
    tracker.set_limit("deepl", "day", 100)

    def work(number):
        sent = 0
        for _ in range(10):
            try:
                use(tracker, "deepl", "123")
                sent += 3
            except RateLimitExceededError:
                pass
        return sent

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(work, range(8))) == 99

    assert used(tracker) == (99, 33)


PROGRAM = """
import sys
from pathlib import Path
from shl.engine.translation.usage_tracker import UsageTracker
tracker = UsageTracker(Path(sys.argv[1]))
print("ready", flush=True)
sys.stdin.readline()
for _ in range(40):
    with tracker.count("local", "123"):
        pass
"""


def test_programs_share_the_count(path, tracker):
    programs = [
        subprocess.Popen(
            [sys.executable, "-c", PROGRAM, str(path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        for _ in range(3)
    ]

    for program in programs:
        assert program.stdout.readline() == "ready\n"
    for program in programs:
        program.stdin.write("\n")
        program.stdin.flush()
    for program in programs:
        program.communicate(timeout=60)
        assert program.returncode == 0

    assert used(tracker, "local") == (360, 120)
    assert [file.name for file in path.parent.iterdir()] == [path.name]


# ----------------------------------------------------------------------
# Router
# ----------------------------------------------------------------------


@pytest.fixture
def services(monkeypatch, tracker):
    """DeepL and Local without the network. Returns the texts they got."""
    sent = []

    class Adapter:
        supported_languages = frozenset({"en", "fi"})

        def __init__(self, name):
            self.name = name

        def translate(self, request):
            sent.append((self.name, request.text))
            return f"{self.name} {request.text}"

    monkeypatch.setattr(router, "_usage", tracker)
    monkeypatch.setattr(router, "DeepLAdapter", lambda **_: Adapter("deepl"))
    monkeypatch.setattr(
        router, "LocalTranslatorAdapter", lambda **_: Adapter("local")
    )
    monkeypatch.setattr(
        router._deepl_registry, "supported_languages", {"en", "fi"}
    )
    monkeypatch.setattr(
        router.language_parser,
        "get_provider_code",
        lambda language, service: {"eng": "en", "fin": "fi"}[language],
    )
    monkeypatch.setattr(
        router, "get_provider_priority", lambda **_: ["deepl", "local"]
    )
    monkeypatch.setattr(router, "get_provider_html_policy", lambda _: False)
    monkeypatch.setattr(
        router._memory_manager, "search_translation", lambda **_: None
    )
    monkeypatch.setattr(
        router._memory_manager, "store_translation", lambda **_: None
    )
    monkeypatch.setattr(
        router, "_translation_cache", TranslationCache(persist=False)
    )
    return sent


def translate(text):
    return router.translate_text_with_metadata(text, "fin", "eng")


def test_next_service_is_used_when_the_limit_is_full(services, tracker):
    tracker.set_limit("deepl", "month", 9)

    assert translate("Open file").source == "deepl"
    assert translate("Save").source == "local"
    assert services == [("deepl", "Open file"), ("local", "Save")]
    assert (used(tracker), used(tracker, "local")) == ((9, 1), (4, 1))


def test_saved_translation_is_not_counted(services, tracker):
    translate("Open")

    assert translate("Open").source == "cache"
    assert used(tracker) == (4, 1)


def test_every_part_of_a_html_text_is_counted(services, tracker):
    translate("<b>Open</b> file")

    assert len(services) == 2
    assert used(tracker) == (sum(len(text) for _, text in services), 2)


@pytest.mark.parametrize("error", [InvalidRequestError, ProviderAccessError])
def test_refused_text_is_not_sent_again(services, tracker, monkeypatch, error):
    tries = []

    class Refusing:
        def translate(self, request):
            tries.append(request.text)
            raise error("request (2500) exceeds text limit (2000)")

    monkeypatch.setattr(router, "DeepLAdapter", lambda **_: Refusing())
    monkeypatch.setattr(router, "get_provider_retry", lambda _: 3)

    assert translate("Open").source == "local"
    assert tries == ["Open"]
    assert used(tracker) == (0, 0)


def test_no_service_is_left(services, tracker):
    for service in ("deepl", "local"):
        tracker.set_limit(service, "day", 0)

    with pytest.raises(ServiceUnavailableError) as error:
        translate("Open")

    assert services == []
    assert "limit of 'deepl'" in str(error.value)
    assert "limit of 'local'" in str(error.value)
    assert "failed" not in str(error.value)


def test_full_limit_does_not_hide_other_failures(services, tracker, monkeypatch):
    class Broken:
        def translate(self, request):
            raise TranslationError("no connection")

    monkeypatch.setattr(router, "DeepLAdapter", lambda **_: Broken())
    monkeypatch.setattr(router, "get_provider_retry", lambda _: 1)
    tracker.set_limit("local", "text", 3)

    with pytest.raises(ServiceUnavailableError) as error:
        translate("Open")

    assert "'local' takes at most 3" in str(error.value)
    assert "other services failed" in str(error.value)


def test_long_text_goes_to_a_service_that_takes_it(services, tracker):
    tracker.set_limit("deepl", "text", 5)

    assert translate("Open file").source == "local"
    assert translate("Save").source == "deepl"


# ----------------------------------------------------------------------
# Use of the key according to DeepL
# ----------------------------------------------------------------------


@pytest.fixture
def deepl_answer(monkeypatch):
    """Sets what DeepL answers. No key is set before that."""
    requests = []
    monkeypatch.setattr(router, "get_env_value", lambda name, default=None: default)

    def answer(content, key="key:fx"):
        def urlopen(request, timeout):
            requests.append(request)
            if isinstance(content, Exception):
                raise content
            response = io.BytesIO(json.dumps(content).encode())
            response.headers = {}
            return response

        for module in (router, deepl):
            monkeypatch.setattr(module, "get_env_value", lambda *_: key)
        monkeypatch.setattr(deepl, "urlopen", urlopen)
        return requests

    return answer


@pytest.mark.parametrize(
    "key, address, limit, shown",
    [
        ("key:fx", "https://api-free.deepl.com/v2/usage", 1000000, 1000000),
        ("key", "https://api.deepl.com/v2/usage", 1000000000000, None),
    ],
)
def test_account_usage(deepl_answer, key, address, limit, shown):
    requests = deepl_answer(
        {"character_count": 2927, "character_limit": limit}, key
    )

    assert router.get_account_usage() == {
        "deepl": {"characters": 2927, "limit": shown}
    }
    assert [request.full_url for request in requests] == [address]


@pytest.mark.parametrize(
    "answer", [SafeHTTPError("down"), {}, [], {"character_count": None}]
)
def test_account_usage_is_left_out_if_deepl_does_not_tell(deepl_answer, answer):
    deepl_answer(answer)
    assert router.get_account_usage() == {}


def test_account_usage_is_not_asked_without_a_key(deepl_answer):
    assert router.get_account_usage() == {}


# ----------------------------------------------------------------------
# Command
# ----------------------------------------------------------------------


def shl(capsys, *arguments):
    code = cli.main(["usage", *arguments])
    output = capsys.readouterr()
    return code, output.out + output.err


def test_command_shows_and_sets_the_limits(
    services, tracker, capsys, monkeypatch
):
    monkeypatch.setattr(
        usage_cli,
        "get_account_usage",
        lambda: {"deepl": {"characters": 7, "limit": 9}},
    )
    assert shl(capsys, "limit", "deepl", "month", "500")[0] == 0
    translate("Open")

    code, output = shl(capsys)
    lines = [line.split() for line in output.splitlines()]
    assert code == 0
    assert ["deepl", "4", "4", "/", "500", "4"] in lines
    assert "According to deepl: 7 / 9" in output
    assert ["mymemory", "0", "/", "5000", "0", "0", "max", "500"] in lines

    shl(capsys, "limit", "deepl", "month", "none")
    assert tracker.get_stats()["deepl"]["month"]["limit"] is None
    shl(capsys, "reset")
    assert "deepl" not in tracker.get_stats()


@pytest.mark.parametrize(
    "arguments",
    [("limit", "depl", "day", "5"), ("limit", "deepl", "day", "-5"), ("reset", "x")],
)
def test_command_refuses_wrong_values(services, capsys, arguments):
    try:
        code, output = shl(capsys, *arguments)
    except SystemExit as error:  # argparse
        code, output = error.code, "error"

    assert code == 2
    assert "error" in output
