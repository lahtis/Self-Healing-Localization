"""Command shl glossary: words that are not translated, and own translations.

They can be given to others as a file with export and import.
"""

import argparse
import sqlite3
import sys
from pathlib import Path

from shl.config.settings import load_settings
from shl.engine.translation.glossary import GLOSSARY_FILE, Glossary, GlossaryContent
from shl.engine.translation.glossary_file import (
    export_glossary,
    one_line,
    read_glossary_file,
)
from shl.engine.translation.router import (
    add_translation,
    get_glossary,
    keep_word,
    remove_from_glossary,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shl glossary",
        description="Show the words that are not translated and your translations.",
    )
    commands = parser.add_subparsers(dest="command")

    keep = commands.add_parser("keep", help="Do not translate a word")
    keep.add_argument("word", help="The word, such as the name of a program")
    keep.add_argument("language", nargs="?", help="Default: all languages")

    add = commands.add_parser("add", help="Add a translation of your own")
    add.add_argument("text", help="The whole text, such as the text of a button")
    add.add_argument("translation")
    add.add_argument("language", help="Language of the translation")
    add.add_argument(
        "--from",
        dest="source",
        metavar="LANGUAGE",
        help="Language of the text. Default: base_lang in the settings",
    )

    remove = commands.add_parser("remove", help="Remove a word or a translation")
    remove.add_argument("text")
    remove.add_argument("language", nargs="?", help="Default: all languages")

    export = commands.add_parser("export", help="Write the words to a file")
    export.add_argument("file", type=Path, help="A new file, such as words-fi.json")
    export.add_argument(
        "language", nargs="?", help="Language of the translations. Default: all"
    )
    export.add_argument("--author", default="", help="Who made the words")
    export.add_argument("--license", default="", help="Such as CC0-1.0")

    import_ = commands.add_parser("import", help="Add the words of a file")
    import_.add_argument("file", type=Path)
    import_.add_argument("--yes", action="store_true", help="Add without asking")

    return parser


def _print_content(content: GlossaryContent) -> None:
    if content.kept_words:
        print("Not translated:")

    for word, target in sorted(content.kept_words):
        print(f"  {one_line(word)}  ({target or 'all languages'})")

    if content.translations:
        print("Translations:")

    for (source, text, target), translation in sorted(
        content.translations.items(), key=lambda row: (row[0][1], row[0])
    ):
        print(f"  {one_line(text)} -> {one_line(translation)}  ({source} -> {target})")


def _export(args: argparse.Namespace) -> int:
    content = export_glossary(
        Glossary(), args.file, args.language, args.author, args.license
    )
    _print_content(content)
    print(f"\nWritten to {args.file}. Check that others may see these words.")
    return 0


def _import(args: argparse.Namespace) -> int:
    glossary = Glossary()
    found = read_glossary_file(glossary, args.file)

    if found.author:
        print(f"Author: {found.author}")
    if found.license:
        print(f"License: {found.license}")

    _print_content(found.new)

    if found.different:
        print("Not added, because your glossary has another choice:")
    for text in found.different:
        print(f"  {one_line(text)}")

    if found.refused:
        print("Cannot be used:")
    for problem in found.refused:
        print(f"  {problem}")

    if found.same:
        print(f"Already in your glossary: {found.same}")

    count = sum(map(len, found.new))

    if not count:
        print("\nThere is nothing to add.")
        return 0

    if not args.yes and not _ask(f"\nNew words: {count}. Add them? [y/n]: "):
        print("Nothing was added.")
        return 0

    glossary.add_missing(found.new)
    print(f"Added to {GLOSSARY_FILE}")
    return 0


def _ask(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:
        print()
        return False


def _show() -> None:
    glossary = get_glossary()

    if glossary["kept_words"]:
        print("Not translated:")

    for row in glossary["kept_words"]:
        print(f"  {row['word']}  ({row['target_lang'] or 'all languages'})")

    if glossary["translations"]:
        print("Own translations:")

    for row in glossary["translations"]:
        languages = f"{row['source_lang']} -> {row['target_lang']}"
        print(f"  {row['text']} -> {row['translation']}  ({languages})")

    if not any(glossary.values()):
        print("The glossary is empty.")

    print(f"\nThe glossary is in {GLOSSARY_FILE}")


def main(argv: list[str]) -> int:
    args = _build_parser().parse_args(argv)

    try:
        if args.command == "export":
            return _export(args)
        if args.command == "import":
            return _import(args)

        if args.command == "keep":
            keep_word(args.word, args.language)
        elif args.command == "add":
            source = args.source or load_settings().get("base_lang")

            if not source:
                raise ValueError("Tell the language of the text with --from")

            add_translation(
                args.text,
                args.translation,
                args.language,
                source,
            )
        elif args.command == "remove" and not remove_from_glossary(
            args.text, args.language
        ):
            print(f"error: '{args.text}' is not in the glossary", file=sys.stderr)
            return 1

        _show()
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    return 0
