"""After preload() the interface must not wait for the services."""

import pytest

from shl.engine import LocalizationEngine
from shl.engine import preload as preload_module
from shl.engine.translation import router
from shl.engine.translation.exceptions import (
    InvalidRequestError,
    LanguageNotSupportedError,
    NoServiceAnsweredError,
    NoServiceEnabledError,
    NoTranslationError,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    TextTooLongError,
    TranslationError,
)
from shl.engine.translation.router import _is_answer
from shl.utils.safe_http import SafeHTTPError


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "app.py").write_text('ui_text("a", "One")\nui_text("b", "Two")\n')
    return folder


def new_engine():
    return LocalizationEngine(
        lang_code="fi", base_lang="en", config={"m_translation_enabled": True}
    )


def use_service(monkeypatch, translate):
    calls = []

    def answer(text, **_):
        calls.append(text)
        return translate(text)

    monkeypatch.setattr("shl.engine.core.translate_text", answer)
    return calls


def fail(error):
    def translate(_):
        raise error

    return translate


@pytest.mark.parametrize(
    ("translate", "tried"),
    [
        (fail(ServiceUnavailableError("down")), ["One", "Two"]),
        (fail(LanguageNotSupportedError("no")), ["One"]),
        (lambda _: None, ["One", "Two"]),
    ],
)
def test_failed_texts_are_not_tried_again(source, monkeypatch, translate, tried):
    calls = use_service(monkeypatch, translate)
    engine = new_engine()
    list(engine.preload(source_path=source))

    assert engine.ui_text("a", "One") == "One"
    assert engine.ui_text("b", "Two") == "Two"
    assert calls == tried


def test_next_start_tries_again(source, monkeypatch):
    use_service(monkeypatch, fail(ServiceUnavailableError("down")))
    list(new_engine().preload(source_path=source))

    use_service(monkeypatch, lambda text: f"fi:{text}")
    engine = new_engine()
    list(engine.preload(source_path=source))

    assert engine.ui_text("a", "One") == "fi:One"


@pytest.fixture
def many(tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    (folder / "app.py").write_text(
        "\n".join(f'ui_text("k{i}", "T{i}")' for i in range(6))
    )
    return folder


def test_stops_when_no_service_answers(many, monkeypatch):
    calls = use_service(monkeypatch, fail(NoServiceAnsweredError("down")))
    engine = new_engine()
    events = list(engine.preload(source_path=many))

    assert [engine.ui_text(f"k{i}", f"T{i}") for i in range(6)] == [
        f"T{i}" for i in range(6)
    ]
    assert calls == ["T0", "T1"]
    assert "do not answer" in events[-2].message
    assert events[-1].missing == 6


def test_one_text_without_an_answer_does_not_stop(many, monkeypatch):
    def translate(text):
        if text in ("T0", "T2", "T4"):
            raise NoServiceAnsweredError("down")
        return f"fi:{text}"

    calls = use_service(monkeypatch, translate)
    events = list(new_engine().preload(source_path=many))

    assert len(calls) == 6
    assert events[-1].missing == 3


def test_stops_at_once_after_a_long_wait(monkeypatch):
    clock = iter((0.0, 30.0))
    monkeypatch.setattr(preload_module.time, "monotonic", lambda: next(clock))
    watch = preload_module.ServiceWatch()

    assert watch.translate(lambda: fail(NoServiceAnsweredError("down"))("x")) is None
    assert watch.stopped


def caused_by(reason):
    error = TranslationError("failed")
    error.__cause__ = reason
    return error


@pytest.mark.parametrize(
    ("error", "answer"),
    [
        (NoTranslationError("none"), True),
        (InvalidRequestError("bad"), True),
        (TextTooLongError("long"), True),
        (TranslationError("empty answer"), True),
        (caused_by(SafeHTTPError("error", status_code=500)), True),
        (caused_by(SafeHTTPError("no address")), False),
        (caused_by(ConnectionRefusedError()), False),
        (caused_by(TimeoutError()), False),
        (ServiceUnavailableError("503"), False),
        (RateLimitExceededError("full"), False),
        (ProviderAccessError("key"), False),
        (LanguageNotSupportedError("no"), False),
        (ValueError("settings"), False),
    ],
)
def test_tells_an_answer_from_silence(error, answer):
    assert _is_answer(error) is answer


# ----------------------------------------------------------------------
# The user turns the translating on after using the program without it
# ----------------------------------------------------------------------


def start_without_translation():
    engine = LocalizationEngine(
        lang_code="fi", base_lang="en", config={"m_translation_enabled": False}
    )
    engine.ui_text("a", "One")
    engine.ui_text("b", "Two")
    return engine


def test_texts_in_the_source_language_are_translated(source, monkeypatch):
    start_without_translation().ui_localizer.set_text("b", "Kaksi")
    calls = use_service(monkeypatch, lambda text: f"fi:{text}")
    engine = new_engine()
    events = list(engine.preload(source_path=source, translate_unchanged=True))

    # A text that somebody has translated is kept.
    assert engine.ui_text("a", "One") == "fi:One"
    assert engine.ui_text("b", "Two") == "Kaksi"
    assert calls == ["One"]
    assert events[-1].missing == 0


def test_they_are_not_translated_without_asking(source, monkeypatch):
    start_without_translation()
    calls = use_service(monkeypatch, lambda text: f"fi:{text}")
    list(new_engine().preload(source_path=source))

    assert calls == []


def test_text_stays_if_it_cannot_be_translated(source, monkeypatch):
    start_without_translation()
    use_service(monkeypatch, fail(NoServiceAnsweredError("down")))
    engine = new_engine()
    events = list(engine.preload(source_path=source, translate_unchanged=True))

    assert engine.ui_text("a", "One") == "One"
    assert events[-1].missing == 2


@pytest.mark.parametrize(
    ("error", "problem", "tried"),
    [
        (NoServiceEnabledError("none"), "no_service", 1),
        (NoServiceAnsweredError("down"), "no_answer", 2),
        (LanguageNotSupportedError("no"), "language", 1),
        (ServiceUnavailableError("this text"), "", 2),
    ],
)
def test_last_event_tells_the_problem(source, monkeypatch, error, problem, tried):
    calls = use_service(monkeypatch, fail(error))
    last = list(new_engine().preload(source_path=source))[-1]

    assert last.problem == problem
    assert len(calls) == tried


def test_router_tells_that_no_service_is_on(monkeypatch):
    monkeypatch.setattr(router, "get_provider_priority", lambda **_: [])

    with pytest.raises(NoServiceEnabledError):
        router.translate_text("Nothing here", "fi", "en", raise_on_no_answer=True)
