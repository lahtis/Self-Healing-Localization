"""CLI adapter for SHL 2.0 – consumes PreloadEvent stream."""
import sys
from pathlib import Path

from shl.engine.preload import BASE_LANG_MISSING
from shl.gui.app_config import AppConfig
from shl.gui.paths import Paths
from shl.gui.preload import preload
from shl.utils.defaults import DEFAULT_LANGUAGE


def run_cli(argv=None):
    """Run preload with progress output to stdout."""
    if argv is None:
        argv = sys.argv

    args = [a for a in argv[1:] if not a.startswith("-")]
    app_name = args[0] if len(args) > 0 else "shl-gui"
    lang_code = args[1] if len(args) > 1 else DEFAULT_LANGUAGE
    source_path = Path(args[2]) if len(args) > 2 else Path.cwd()

    Paths.ensure_all(app_name)
    config = AppConfig(app_name)

    print(f"App: {app_name}")
    print(f"Lang: {lang_code}")
    print(f"Source: {source_path}")
    print("-" * 60)

    try:
        Paths.app_lang_file(app_name, lang_code)

        if not config.base_lang:
            raise ValueError(BASE_LANG_MISSING)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    for event in preload(
        source_path=source_path,
        app_name=app_name,
        lang_code=lang_code,
        base_lang=config.base_lang,
    ):
        fraction = event.phase_fraction
        bar = "#" * int(fraction * 30) + "-" * (30 - int(fraction * 30))
        print(f"[{bar}] {fraction * 100:3.0f}%  {event.message}")

    print("-" * 60)
    print("Done.")
    return 0
