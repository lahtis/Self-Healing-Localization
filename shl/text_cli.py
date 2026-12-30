"""Command shl text: translate one text."""

import argparse
import contextlib
import json
import logging
import sqlite3
import sys
from collections.abc import Iterator
from typing import NoReturn

from shl.config.policy_manager import ConfigManager
from shl.engine.translation import TranslationError
from shl.engine.translation.metadata import context_request
from shl.engine.translation.router import translate_text_with_metadata
from shl.language_parser import LanguageParser


class _Parser(argparse.ArgumentParser):
    """Tells about a wrong argument as JSON, if the user has asked for JSON."""

    as_json = False

    def error(self, message: str) -> NoReturn:
        if not self.as_json:
            super().error(message)

        _print_json(error=message)
        sys.exit(2)


class _Collector(logging.Handler):
    """Collects the warnings of the library. The same one is kept only once."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()

        if message not in self.messages:
            self.messages.append(message)


@contextlib.contextmanager
def _collected_warnings() -> Iterator[list[str]]:
    """Collect the warnings into a list instead of showing them."""
    logger = logging.getLogger("shl")
    collector = _Collector()
    propagate, handlers = logger.propagate, logger.handlers
    logger.propagate, logger.handlers = False, [collector]

    try:
        yield collector.messages
    finally:
        logger.propagate, logger.handlers = propagate, handlers


def _build_parser() -> _Parser:
    parser = _Parser(
        prog="shl text",
        description=(
            "Translate one text. It is sent to the services that are on in "
            "shl-policy-config.json."
        ),
        allow_abbrev=False,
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
        help="Print JSON, also for errors. For other programs and AI",
    )
    return parser


def main(argv: list[str]) -> int:
    """Return 0, 1 if the text could not be translated, or 2 after an error."""
    parser = _build_parser()
    # The text itself can be "--json" after "--".
    options = argv[: argv.index("--")] if "--" in argv else argv
    parser.as_json = "--json" in options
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

    with _collected_warnings() as warnings:
        try:
            # The file was read when SHL was imported, before the warnings were
            # collected. It is read again to tell if it is broken.
            with ConfigManager():
                pass

            translation, service = _translate(args, text)
        except (TranslationError, OSError, ValueError, sqlite3.Error) as error:
            problem = str(error)
            code = _get_exit_code(error)

    _print_json(args, text, translation, service, problem, warnings)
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


def _print_json(
    args: argparse.Namespace | None = None,
    text: str | None = None,
    translation: str | None = None,
    service: str | None = None,
    error: str | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Print the same fields every time, so that a program can rely on them."""
    report = {
        "text": text,
        "translation": translation,
        "from": args.source_lang if args else None,
        "to": args.target_lang if args else None,
        "context": args.context if args else None,
        "service": service,
        "error": error,
        "warnings": warnings or [],
    }
    print(json.dumps(report, ensure_ascii=False, indent=4))
