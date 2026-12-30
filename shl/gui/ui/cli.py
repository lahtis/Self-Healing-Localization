"""CLI adapter for SHL 2.0 – consumes PreloadEvent stream."""
import sys

from shl.engine.preload import (
    BASE_LANG_MISSING,
    PROBLEM_LANGUAGE,
    PROBLEM_MESSAGES,
)
from shl.gui.app_config import AppConfig
from shl.gui.arguments import parse_arguments
from shl.gui.paths import Paths
from shl.gui.preload import preload


def run_cli(argv=None):
    """Run preload with progress output to stdout.

    Returns 0, 1 if some texts have no translation, or 2 if the translating
    could not be done.
    """
    args = parse_arguments(sys.argv if argv is None else argv)

    try:
        config = AppConfig(args.program)
        language = args.language or config.language
        Paths.app_lang_file(args.program, language)

        if not config.base_lang:
            raise ValueError(BASE_LANG_MISSING)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"App: {args.program}")
    print(f"Lang: {language}")
    print(f"Source: {args.folder}")
    print("-" * 60)

    missing = 0
    problem = ""

    for event in preload(
        source_path=args.folder,
        app_name=args.program,
        lang_code=language,
        base_lang=config.base_lang,
    ):
        fraction = event.phase_fraction
        bar = "#" * int(fraction * 30) + "-" * (30 - int(fraction * 30))
        print(f"[{bar}] {fraction * 100:3.0f}%  {event.message}")
        missing, problem = event.missing, event.problem

    print("-" * 60)

    if not missing:
        print("Done.")
        return 0

    print(f"Texts without a translation: {missing}")

    if problem and problem != PROBLEM_LANGUAGE:
        print(f"error: {PROBLEM_MESSAGES[problem]}", file=sys.stderr)
        return 2

    return 1
