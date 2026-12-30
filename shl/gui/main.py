"""SHL 2.0 GUI entry point (shl-gui command)."""
import sys

from shl.gui.arguments import parse_arguments


def main(argv=None):
    if argv is None:
        argv = sys.argv

    # Before GTK, so that --help works without it.
    if parse_arguments(argv).cli:
        from shl.gui.ui.cli import run_cli
        return run_cli(argv)

    try:
        import gi
        gi.require_version("Gtk", "4.0")
    except (ImportError, ValueError) as exc:
        print(
            f"GTK4 not available: {exc}\n"
            "Install GTK4 and PyGObject from your distribution:\n"
            "  Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-4.0\n"
            "  Fedora:        sudo dnf install python3-gobject gtk4\n"
            "  Arch:          sudo pacman -S python-gobject gtk4\n"
            "In a virtual environment, create it with "
            "--system-site-packages.\n"
            "Or run in CLI mode: shl-gui --cli <app_name> <lang> <source_path>",
            file=sys.stderr,
        )
        return 1

    from shl.gui.app import ShlGuiApp
    app = ShlGuiApp(argv)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
