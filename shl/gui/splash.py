"""Splash window for SHL 2.0."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


class SplashWindow(Gtk.Window):
    """Borderless splash with progress bar and status text."""

    def __init__(self, application, title="SHL"):
        super().__init__(application=application)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_default_size(460, 240)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(32)
        box.set_margin_bottom(32)
        box.set_margin_start(32)
        box.set_margin_end(32)
        self.set_child(box)

        self.set_title(title)
        heading = Gtk.Label(label=title)
        heading.add_css_class("title-1")
        box.append(heading)

        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(True)
        self.progress.set_fraction(0.0)
        box.append(self.progress)

        self.status = Gtk.Label(label="")
        self.status.set_wrap(True)
        box.append(self.status)

        self.spinner = Gtk.Spinner()
        self.spinner.start()
        box.append(self.spinner)
        self.box = box

    def ask_to_continue(self, message, on_continue):
        """Show a message until the user presses the button."""
        self.set_status(message, 1.0)
        self.box.remove(self.spinner)

        button = Gtk.Button(label="OK", halign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _: on_continue())
        self.box.append(button)
        button.grab_focus()

    def set_status(self, message: str, fraction: float | None = None):
        self.status.set_text(message)
        if fraction is not None:
            self.progress.set_fraction(max(0.0, min(1.0, fraction)))
