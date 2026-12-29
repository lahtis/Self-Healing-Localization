"""GTK4 Application for SHL 2.0.

Orchestrates: config → splash → preload → main window.
"""
import logging
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from shl.gui.app_config import AppConfig
from shl.gui.localizer import GuiLocalizer
from shl.gui.paths import Paths
from shl.gui.preload import preload
from shl.gui.splash import SplashWindow
from shl.gui.window import MainWindow
from shl.utils.defaults import DEFAULT_LANGUAGE

logger = logging.getLogger(__name__)

MIN_SPLASH_SECONDS = 0.6


class ShlGuiApp(Gtk.Application):
    """SHL 2.0 GTK4 application."""

    def __init__(self, argv=None):
        super().__init__(application_id="org.shl.gui")
        self.argv = argv or []
        self._parse_args()

        self.config = None
        self.splash = None
        self.main_window = None
        self._start_time = 0.0
        self.base_lang = DEFAULT_LANGUAGE

    def _parse_args(self):
        """Parse minimal CLI args: app_name, lang_code, source_path."""
        args = [a for a in self.argv[1:] if not a.startswith("-")]
        self.app_name = args[0] if len(args) > 0 else "shl-gui"
        self.lang_code = args[1] if len(args) > 1 else DEFAULT_LANGUAGE
        self.source_path = Path(args[2]) if len(args) > 2 else Path.cwd()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        Paths.ensure_all(self.app_name)
        self.config = AppConfig(self.app_name)
        self.base_lang = self.config.base_lang
        if self.lang_code == DEFAULT_LANGUAGE:
            self.lang_code = self.config.language

    def do_activate(self):
        if self.main_window:
            self.main_window.present()
            return

        if self.splash:
            # Activated again while preload is still running.
            self.splash.present()
            return

        self.splash = SplashWindow(application=self)
        self.splash.present()

        self._start_time = time.monotonic()
        threading.Thread(
            target=self._run_preload,
            name="SHLPreload",
            daemon=True,
        ).start()

    def _run_preload(self):
        """Run preload in a worker thread.

        GTK is not thread-safe, so widgets are only touched from
        callbacks that GLib.idle_add() runs in the main loop.
        """
        try:
            for event in preload(
                source_path=self.source_path,
                app_name=self.app_name,
                lang_code=self.lang_code,
                base_lang=self.base_lang,
            ):
                GLib.idle_add(
                    self._show_progress, event.message, event.phase_fraction
                )
        except Exception as exc:
            logger.exception("Preload failed")
            GLib.idle_add(self._show_error, f"Error: {exc}")
        else:
            GLib.idle_add(self._finish_startup)

    def _show_progress(self, message, fraction):
        if self.splash:
            self.splash.set_status(message, fraction)
        return False

    def _show_error(self, message):
        self._show_progress(message, 1.0)
        GLib.timeout_add(1500, self._finish_startup)
        return False

    def _finish_startup(self):
        elapsed = time.monotonic() - self._start_time
        delay_ms = max(1, int((MIN_SPLASH_SECONDS - elapsed) * 1000))
        GLib.timeout_add(delay_ms, self._open_main)
        return False

    def _open_main(self):
        try:
            localizer = GuiLocalizer(self.app_name, self.lang_code)
        except ValueError:
            # The splash has shown that the language is unknown.
            self.quit()
            return False

        if not self.main_window:
            self.main_window = MainWindow(
                application=self,
                localizer=localizer,
                app_name=self.app_name,
                lang_code=self.lang_code,
            )
        self.main_window.present()
        if self.splash:
            self.splash.close()
            self.splash = None
        return False
