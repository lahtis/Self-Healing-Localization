"""After preload() the interface must not wait for the services."""

import pytest

from shl.engine import LocalizationEngine
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    ServiceUnavailableError,
)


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
