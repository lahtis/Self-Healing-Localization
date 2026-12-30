"""GTK4 Application for SHL 2.0.

Orchestrates: config → splash → preload → main window.
"""
import logging

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from shl.engine.preload import BASE_LANG_MISSING
from shl.gui.app_config import AppConfig
from shl.gui.arguments import parse_arguments
from shl.gui.localizer import GuiLocalizer
from shl.gui.paths import Paths
from shl.gui.preload import preload
from shl.gui.startup import run_with_splash
from shl.gui.window import MainWindow

logger = logging.getLogger(__name__)


class ShlGuiApp(Gtk.Application):
    """SHL 2.0 GTK4 application."""

    def __init__(self, argv=None):
        super().__init__(application_id="org.shl.gui")
        self.argv = argv or []
        self._parse_args()

        self.config = None
        self.base_lang = ""

    def _parse_args(self):
        args = parse_arguments(self.argv)
        self.app_name = args.program
        self.lang_code = args.language
        self.source_path = args.folder

    def do_startup(self):
        Gtk.Application.do_startup(self)
        Paths.ensure_all(self.app_name)
        self.config = AppConfig(self.app_name)
        self.base_lang = self.config.base_lang
        self.lang_code = self.lang_code or self.config.language

    def do_activate(self):
        run_with_splash(self, self._load, self._open_main)

    def _load(self):
        # An unknown language ends the program here.
        Paths.app_lang_file(self.app_name, self.lang_code)

        if not self.base_lang:
            raise ValueError(BASE_LANG_MISSING)

        try:
            yield from preload(
                source_path=self.source_path,
                app_name=self.app_name,
                lang_code=self.lang_code,
                base_lang=self.base_lang,
            )
        except Exception:
            logger.exception("Preload failed")

        return GuiLocalizer(self.app_name, self.lang_code)

    def _open_main(self, localizer):
        MainWindow(
            application=self,
            localizer=localizer,
            app_name=self.app_name,
            lang_code=self.lang_code,
        ).present()
