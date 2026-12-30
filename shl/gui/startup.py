"""Starts a GTK program when its language files are ready.

The texts are translated in a worker thread while a splash window shows the
progress. After that the program opens its own window, and ui_text() reads
the texts from memory.
"""
import logging
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from shl.engine import LocalizationEngine
from shl.engine.preload import PreloadEvent
from shl.gui.splash import SplashWindow

logger = logging.getLogger(__name__)

# The splash would only flash if it were closed sooner.
MIN_SPLASH_SECONDS = 0.6

# How long an error is shown before the program ends.
ERROR_SECONDS = 4


def open_after_preload(
    application: Gtk.Application,
    create_engine: Callable[[], LocalizationEngine],
    open_window: Callable[[LocalizationEngine], Any],
    source_path: Path,
    title: str = "SHL",
    get_status: Callable[[PreloadEvent], str] | None = None,
    translate_to: str | None = None,
) -> None:
    """Translate the missing texts, and then open the window of a program.

    Call it in do_activate(). If the program already has a window, that
    window is shown and nothing else is done.

    Args:
        application: The program.
        create_engine: Function that returns the engine. It is called in a
            worker thread, so it must not touch the widgets.
        open_window: Function that opens the window. It gets the engine.
        source_path: Folder of the source code of the program.
        title: Name of the program, shown while the texts are loaded.
        get_status: Function that makes the text about the progress, for
            example in another language. By default it is event.message.
        translate_to: Language into which the user has asked to translate
            the program, for example with an option of the program. See
            LocalizationEngine.translate_to(). If it does not succeed, the
            user is told why before the window opens. The program ends if
            the language is unknown, or if create_engine() does not give
            base_lang to the engine.
    """

    def load() -> Generator[PreloadEvent, None, LocalizationEngine]:
        engine = create_engine()

        if translate_to is None:
            events = engine.preload(source_path=source_path)
        else:
            events = engine.translate_to(translate_to, source_path)

        try:
            yield from events
        except Exception:
            # The program works also with the texts that are missing.
            logger.exception("The texts could not be loaded")

        return engine

    run_with_splash(
        application,
        load,
        open_window,
        title,
        get_status,
        tell_problem=translate_to is not None,
    )


def run_with_splash(
    application: Gtk.Application,
    load: Callable[[], Generator[PreloadEvent, None, Any]],
    finish: Callable[[Any], Any],
    title: str = "SHL",
    get_status: Callable[[PreloadEvent], str] | None = None,
    tell_problem: bool = False,
) -> None:
    """Show the events of load(), and give its return value to finish().

    load() runs in a worker thread and finish() in the main thread. If the
    user closes the splash, finish() is not called. If load() fails, the
    error is shown and the program ends. With tell_problem the user must
    accept the problem of the last event before finish() is called.
    """
    windows = application.get_windows()

    if windows:
        windows[0].present()
        return

    splash = SplashWindow(application, title)
    closed = threading.Event()
    start = time.monotonic()

    def close(_window: Gtk.Window) -> bool:
        closed.set()
        return False

    # GTK is not thread-safe. The functions below run in the main loop.
    def describe(event: PreloadEvent) -> str:
        return get_status(event) if get_status else event.message

    def show(event: PreloadEvent) -> bool:
        if not closed.is_set():
            splash.set_status(describe(event), event.phase_fraction)
        return False

    def end(result: Any, last: PreloadEvent | None) -> bool:
        if tell_problem and last and last.problem and not closed.is_set():
            splash.ask_to_continue(describe(last), lambda: open_program(result))
            return False

        return open_program(result)

    def open_program(result: Any) -> bool:
        if not closed.is_set():
            try:
                # Opened first, because a program without windows ends.
                finish(result)
            finally:
                splash.close()
        return False

    def show_error(error: Exception) -> bool:
        if not closed.is_set():
            splash.set_status(f"Error: {error}", 1.0)
            GLib.timeout_add_seconds(ERROR_SECONDS, quit_program)
        return False

    def quit_program() -> bool:
        application.quit()
        return False

    def work() -> None:
        event = None

        try:
            events = load()

            while True:
                try:
                    event = next(events)
                except StopIteration as stop:
                    result = stop.value
                    break

                if closed.is_set():
                    events.close()
                    return

                GLib.idle_add(show, event)
        except Exception as error:
            logger.exception("The program could not be started")
            GLib.idle_add(show_error, error)
            return

        elapsed = time.monotonic() - start
        delay = max(0, int((MIN_SPLASH_SECONDS - elapsed) * 1000))
        # The same priority as in idle_add, so that the last events are shown first.
        GLib.timeout_add(
            delay, end, result, event, priority=GLib.PRIORITY_DEFAULT_IDLE
        )

    splash.connect("close-request", close)
    splash.present()
    threading.Thread(target=work, name="SHLPreload", daemon=True).start()
