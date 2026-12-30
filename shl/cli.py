"""Command line entry point for shl."""
import sys

from shl._version import __version__


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print("Usage: shl <command>")
        print("Commands:")
        print("  audit      Give scores to the translations with a language model")
        print("  clean      Find and delete old language files")
        print("  extract    Extract translation keys (same as shl-extract extract)")
        print("  glossary   Words that are not translated, and own translations")
        print("  languages  Find the code of a language")
        print("  sync       Translate the missing texts of all the languages of a program")
        print("  text       Translate one text")
        print("  translate  Translate a program into a language")
        print("  usage      Show and limit the use of the services")
        print("  version    Print version")
        return 0
    if argv[0] in ("-v", "--version", "version"):
        print(f"shl {__version__}")
        return 0
    if argv[0] == "extract":
        from shl.extract.cli import main as extract_main

        return extract_main(argv)
    if argv[0] == "audit":
        from shl.audit_cli import main as audit_main

        return audit_main(argv[1:])
    if argv[0] == "clean":
        from shl.clean_cli import main as clean_main

        return clean_main(argv[1:])
    if argv[0] == "glossary":
        from shl.glossary_cli import main as glossary_main

        return glossary_main(argv[1:])
    if argv[0] == "languages":
        from shl.languages_cli import main as languages_main

        return languages_main(argv[1:])
    if argv[0] in ("sync", "translate"):
        from shl import translate_cli

        return getattr(translate_cli, argv[0])(argv[1:])
    if argv[0] == "text":
        from shl.text_cli import main as text_main

        return text_main(argv[1:])
    if argv[0] == "usage":
        from shl.usage_cli import main as usage_main

        return usage_main(argv[1:])
    print(f"error: unknown command {argv[0]!r}", file=sys.stderr)
    return 2

if __name__ == "__main__":
    sys.exit(main())
