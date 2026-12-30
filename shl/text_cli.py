"""Command shl text: translate one text."""

import argparse
import sqlite3
import sys

from shl.engine.translation import TranslationError
from shl.engine.translation.metadata import context_request
from shl.engine.translation.router import translate_text_with_metadata
from shl.json_output import JsonParser, collected_warnings, print_json
from shl.language_parser import LanguageParser

FIELDS = {
    "text": None,
    "translation": None,
    "from": None,
    "to": None,
    "context": None,
    "service": None,
}


def _build_parser() -> JsonParser:
    parser = JsonParser(
        FIELDS,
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
    return parser


def main(argv: list[str]) -> int:
    """Return 0, 1 if the text could not be translated, or 2 after an error."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    text = args.text

    if text is None:
        if sys.stdin.isatty():
            parser.error("the text is missing")

        text = sys.stdin.read().rstrip("\r\n")

    if not text.strip():
        parser.error("the text is empty")

    if not args.json:
        try:
            print(_translate(args, text)[0])
            return 0
        except (TranslationError, OSError, ValueError, sqlite3.Error) as error:
            print(f"error: {error}", file=sys.stderr)
            return _get_exit_code(error)

    translation = service = problem = None
    code = 0

    with collected_warnings() as warnings:
        try:
            translation, service = _translate(args, text)
        except (TranslationError, OSError, ValueError, sqlite3.Error) as error:
            problem = str(error)
            code = _get_exit_code(error)

    print_json(
        {
            "text": text,
            "translation": translation,
            "from": args.source_lang,
            "to": args.target_lang,
            "context": args.context,
            "service": service,
            "error": problem,
            "warnings": warnings,
        }
    )
    return code


def _translate(args: argparse.Namespace, text: str) -> tuple[str, str]:
    """Return the translation and the service that made it."""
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
    return result.translated_text, result.source


def _get_exit_code(error: Exception) -> int:
    return 1 if isinstance(error, TranslationError) else 2
