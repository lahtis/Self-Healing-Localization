"""Command shl glossary: words that are not translated, and own translations."""

import argparse
import sqlite3
import sys

from shl.config.settings import load_settings
from shl.engine.translation.glossary import GLOSSARY_FILE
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

    return parser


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
