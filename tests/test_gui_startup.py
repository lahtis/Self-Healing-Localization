"""A GTK program opens its window after its texts are loaded."""

import threading

import pytest

from shl.engine.preload import PreloadEvent

gi = pytest.importorskip("gi")

try:
    gi.require_version("Gtk", "4.0")
except ValueError:
    pytest.skip("needs GTK 4", allow_module_level=True)

from gi.repository import Gio, GLib, Gtk

if not Gtk.init_check():
    pytest.skip("needs a display", allow_module_level=True)

from shl.gui import startup


class Program(Gtk.Application):
    """Runs load() and records what happens."""

    def __init__(self, load, **options):
        super().__init__(flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.load = load
        self.options = options
        self.opened = []
        self.timed_out = False

    def do_activate(self):
        startup.run_with_splash(self, self.load, self.open, **self.options)

    def open(self, result):
        windows = self.get_windows()
        self.opened.append((result, threading.current_thread(), len(windows)))
        window = Gtk.ApplicationWindow(application=self)
        window.present()
        GLib.idle_add(window.close)

    def stop(self):
        self.timed_out = True
        self.quit()

    def start(self):
        timer = GLib.timeout_add_seconds(5, self.stop)
        self.run([])

        if not self.timed_out:
            GLib.source_remove(timer)

        assert not self.timed_out


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch):
    monkeypatch.setattr(startup, "MIN_SPLASH_SECONDS", 0.05)
    monkeypatch.setattr(startup, "ERROR_SECONDS", 0)


def event(number):
    return PreloadEvent("translate", number, 3, f"Text {number}")


def test_loads_in_a_thread_and_opens_in_the_main_thread():
    threads = []

    def load():
        threads.append(threading.current_thread())
        yield event(1)
        return "texts"

    program = Program(load)
    program.start()

    assert threads[0] is not threading.main_thread()
    # The splash is still open, so that the program does not end.
    assert program.opened == [("texts", threading.main_thread(), 1)]


def test_status_can_be_in_another_language():
    seen = []

    def load():
        yield event(1)
        yield event(2)

    def get_status(event):
        seen.append(event.done)
        return f"Teksti {event.done}"

    Program(load, get_status=get_status).start()

    assert seen == [1, 2]


def test_window_is_not_opened_if_the_splash_is_closed():
    ended = threading.Event()

    def load():
        try:
            GLib.idle_add(lambda: program.get_windows()[0].close())
            for number in range(1000):
                yield event(number)
                ended.wait(0.01)
        finally:
            ended.set()

    program = Program(load)
    program.start()

    assert program.opened == []


def test_program_ends_after_an_error(caplog):
    def load():
        raise ValueError("Unknown language")
        yield

    program = Program(load)
    program.start()

    assert program.opened == []
    assert "could not be started" in caplog.text
