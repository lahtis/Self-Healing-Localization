"""Counts what each service translates, and stops at the monthly limits."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from shl.config.config_check import check_config
from shl.engine.translation import router, usage_tracker
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.exceptions import (
    RateLimitExceededError,
    ServiceUnavailableError,
    TranslationError,
    UnchangedTranslationError,
)
from shl.engine.translation.usage_tracker import UsageTracker
from shl.utils import language_file

ROOT = Path(language_file.__file__).parents[2]


@pytest.fixture
def limits(monkeypatch):
    """The "usage" section of shl-config.json."""
    section = {}

    def get(key, default=None):
        name = key.partition(".")[2]
        return section.get(name, default) if name else section

    monkeypatch.setattr(usage_tracker, "get_config_value", get)
    return section


@pytest.fixture
def path(tmp_path):
    return tmp_path / "folder" / "usage.json"


@pytest.fixture
def tracker(path, limits):
    return UsageTracker(path)


def use(tracker, service, text):
    with tracker.count(service, text):
        pass


def used(tracker, service="deepl"):
    counts = tracker.get_stats()["providers"].get(service, {})
    return counts.get("used_chars", 0), counts.get("requests_count", 0)


def test_characters_and_requests_are_counted(tracker, path):
    use(tracker, "deepl", "Avaa")
    use(tracker, "deepl", "ÄÖ")
    use(tracker, "local", "a")

    assert used(tracker) == (6, 2)
    assert used(UsageTracker(path), "local") == (1, 1)


def test_text_that_does_not_fit_is_not_sent(tracker, limits):
    limits["deepl"] = 5
    use(tracker, "deepl", "1234")

    with pytest.raises(RateLimitExceededError), tracker.count("deepl", "12"):
        pytest.fail("the text was sent")

    use(tracker, "deepl", "1")
    use(tracker, "local", "a service without a limit")

    assert used(tracker) == (5, 2)
    assert tracker.get_stats()["providers"]["deepl"]["remaining_chars"] == 0


def test_limit_may_change_while_the_program_runs(tracker, limits):
    limits["deepl"] = 0
    with pytest.raises(RateLimitExceededError):
        use(tracker, "deepl", "a")

    limits["deepl"] = 1
    use(tracker, "deepl", "a")


def test_full_limit_is_logged_once(tracker, limits, caplog):
    limits["deepl"] = 0

    for _ in range(3):
        with pytest.raises(RateLimitExceededError):
            use(tracker, "deepl", "a")

    assert caplog.text.count("is full") == 1


@pytest.mark.parametrize(
    "error, counted",
    [(TranslationError, (0, 0)), (UnchangedTranslationError, (4, 1))],
)
def test_only_answers_are_counted(tracker, error, counted):
    with pytest.raises(error), tracker.count("deepl", "Open"):
        raise error

    assert used(tracker) == counted


def test_count_starts_from_zero_when_the_month_changes(
    tracker, path, limits, monkeypatch
):
    limits["deepl"] = 4
    monkeypatch.setattr(usage_tracker, "_current_month", lambda: "2026-12")
    use(tracker, "deepl", "1234")

    with pytest.raises(TranslationError), tracker.count("local", "last year"):
        monkeypatch.setattr(usage_tracker, "_current_month", lambda: "2027-01")
        use(tracker, "local", "new")
        raise TranslationError

    assert used(tracker) == used(UsageTracker(path)) == (0, 0)
    assert used(tracker, "local") == (3, 1)
    use(tracker, "deepl", "1234")
    assert json.loads(path.read_text())["month"] == "2027-01"


def test_stats_show_services_that_have_a_limit(tracker, limits):
    limits.update(deepl=10, google=None)
    use(tracker, "local", "abc")

    assert tracker.get_stats()["providers"] == {
        "deepl": {
            "used_chars": 0,
            "requests_count": 0,
            "max_chars": 10,
            "remaining_chars": 10,
        },
        "local": {
            "used_chars": 3,
            "requests_count": 1,
            "max_chars": None,
            "remaining_chars": None,
        },
    }


def test_reset(tracker):
    for service in ("deepl", "google", "local"):
        use(tracker, service, "a")

    tracker.reset("deepl")
    assert (used(tracker), used(tracker, "local")) == ((0, 0), (1, 1))
    tracker.reset()
    assert tracker.get_stats()["providers"] == {}


@pytest.mark.parametrize(
    "content",
    ["{", "[]", '{"month": 1}', '{"month": "x", "providers": {"deepl": 5}}'],
)
def test_broken_file_does_not_stop_translation(tracker, path, content, caplog):
    path.parent.mkdir()
    path.write_text(content)

    use(tracker, "deepl", "abc")

    assert used(UsageTracker(path)) == (3, 1)
    assert "is broken" in caplog.text


def test_limit_works_when_the_file_cannot_be_written(tmp_path, limits):
    (tmp_path / "file").write_text("")
    tracker = UsageTracker(tmp_path / "file" / "usage.json")
    limits["deepl"] = 3
    use(tracker, "deepl", "abc")

    with pytest.raises(RateLimitExceededError):
        use(tracker, "deepl", "a")


def test_threads_do_not_exceed_the_limit_together(tracker, limits):
    limits["deepl"] = 100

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


@pytest.mark.skipif(language_file.fcntl is None, reason="needs fcntl")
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


def test_next_service_is_used_when_the_limit_is_full(services, limits, tracker):
    limits["deepl"] = 9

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


def test_no_service_is_left(services, limits):
    limits.update(deepl=0, local=0)

    with pytest.raises(ServiceUnavailableError):
        translate("Open")

    assert services == []


def test_names_and_values_of_limits_are_checked():
    checked, problems = check_config(
        {"usage": {"deepl": "many", "gogle": 5, "local": 0}},
        default_config(),
    )

    assert "deepl" not in checked["usage"]
    assert checked["usage"]["local"] == 0
    assert any("usage.google?" in problem for problem in problems)
    assert len(problems) == 2


def default_config():
    return json.loads(
        (ROOT / "shl" / "data" / "default_config.json").read_text()
    )
