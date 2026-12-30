"""Command shl text: translate one text."""

import argparse
import json
import sqlite3
import sys

from shl.engine.translation import TranslationError
from shl.engine.translation.metadata import context_request
from shl.engine.translation.router import translate_text_with_metadata
from shl.language_parser import LanguageParser


def main(argv: list[str]) -> int:
    """Return 0, 1 if the text could not be translated, or 2 after an error."""
    parser = argparse.ArgumentParser(
        prog="shl text",
        description=(
            "Translate one text. It is sent to the services that are on in "
            "shl-policy-config.json."
        ),
    )
    parser.add_argument(
        "text", nargs="?", help="Without it the text is read from another command"
    )
    parser.add_argument(
        "--from",
        dest="source_lang",
        required=True,
        metavar="LANGUAGE",
        help="Language of the text, such as en",
    )
    parser.add_argument(
        "--to",
        dest="target_lang",
        required=True,
        metavar="LANGUAGE",
        help="Language of the translation, such as fi",
    )
    parser.add_argument("--context", help="Sentence that tells the meaning of the text")
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Do not use the saved translations of the cache",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON, which tells also the service. For other programs and AI",
    )
    args = parser.parse_args(argv)
    text = args.text

    if text is None:
        if sys.stdin.isatty():
            parser.error("the text is missing")

        text = sys.stdin.read().rstrip("\r\n")

    if not text.strip():
        parser.error("the text is empty")

    try:
        languages = LanguageParser()
        source_lang = languages.get_code(args.source_lang)
        target_lang = languages.get_code(args.target_lang)

        if languages.get_text_id(source_lang) == languages.get_text_id(target_lang):
            raise ValueError("The languages are the same")

        result = translate_text_with_metadata(
            text,
            target_lang=target_lang,
            source_lang=source_lang,
            use_cache=not args.no_cache,
            request=context_request(text, source_lang, target_lang, args.context),
        )
    except (TranslationError, OSError, ValueError, sqlite3.Error) as error:
        if args.json:
            _print_json(args, text, error=str(error))
        else:
            print(f"error: {error}", file=sys.stderr)

        return 1 if isinstance(error, TranslationError) else 2

    if args.json:
        _print_json(args, text, result.translated_text, result.source)
    else:
        print(result.translated_text)

    return 0


def _print_json(
    args: argparse.Namespace,
    text: str,
    translation: str | None = None,
    service: str | None = None,
    error: str | None = None,
) -> None:
    """Print the same fields every time, so that a program can rely on them."""
    report = {
        "text": text,
        "translation": translation,
        "from": args.source_lang,
        "to": args.target_lang,
        "context": args.context,
        "service": service,
        "error": error,
    }
    print(json.dumps(report, ensure_ascii=False, indent=4))
