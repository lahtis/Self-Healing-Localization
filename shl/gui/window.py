"""Main window for SHL 2.0."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from shl.gui.localizer import GuiLocalizer


class MainWindow(Gtk.ApplicationWindow):
    """Main SHL window showing translation state."""

    def __init__(self, application, localizer: GuiLocalizer,
                 app_name: str, lang_code: str):
        super().__init__(application=application, title="SHL")
        self.localizer = localizer
        self.app_name = app_name
        self.lang_code = lang_code
        self._ = localizer.L

        self.set_default_size(800, 600)

        header = Gtk.HeaderBar()
        self.set_titlebar(header)

        close_button = Gtk.Button(label="Close")
        close_button.connect("clicked", lambda b: self.close())
        header.pack_end(close_button)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        self.set_child(box)

        title = Gtk.Label(label="SHL 2.0")
        title.add_css_class("title-1")
        box.append(title)

        info = Gtk.Label(
            label=f"Application: {app_name}\n"
                  f"Language: {lang_code}\n"
                  f"File: {localizer.lang_file}\n"
                  f"Keys loaded: {len(localizer)}"
        )
        info.set_wrap(True)
        info.set_selectable(True)
        box.append(info)

        if len(localizer) > 0:
            table = self._create_table()
            scroller = Gtk.ScrolledWindow()
            scroller.set_vexpand(True)
            scroller.set_child(table)
            box.append(scroller)
            self.set_focus(table)
        else:
            box.append(Gtk.Label(label="No translations loaded yet."))

    def _create_table(self) -> Gtk.ColumnView:
        """Return a table of all the texts. Only the visible rows are drawn."""
        keys = Gtk.StringList.new(self.localizer.keys())
        table = Gtk.ColumnView(model=Gtk.NoSelection(model=keys))
        table.set_show_row_separators(True)

        for title, get_text in (
            ("Key", lambda key: key),
            ("Text", lambda key: self.localizer.texts[key]),
        ):
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self._create_cell)
            factory.connect("bind", self._fill_cell, get_text)

            column = Gtk.ColumnViewColumn(title=title, factory=factory)
            column.set_expand(True)
            column.set_resizable(True)
            table.append_column(column)

        return table

    @staticmethod
    def _create_cell(factory, cell):
        label = Gtk.Label(xalign=0.0, selectable=True, wrap=True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        cell.set_child(label)

    @staticmethod
    def _fill_cell(factory, cell, get_text):
        cell.get_child().set_text(get_text(cell.get_item().get_string()))
