"""
File: shl/translate_cli.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Commands that translate the texts of a program without starting it:

        shl translate <folder> <language>...   Make a translation
        shl sync <folder>                      Add the missing texts to all

    The texts are sent to the services that are on in
    shl-policy-config.json.
"""

import argparse
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shl.config.settings import get_project_base_lang
from shl.engine import LocalizationEngine
from shl.engine.preload import (
    KIND_TRANSLATE,
    PROBLEM_LANGUAGE,
    PROBLEM_MESSAGES,
)
from shl.extract.scanner import scan_tree
from shl.json_output import JsonParser, collected_warnings, print_json
from shl.language_parser import LanguageParser
from shl.utils.language_file import find_language_files

FIELDS: dict[str, Any] = {"folder": None, "from": None, "languages": []}


@dataclass
class LanguageReport:
    """What was done to one language.

    Attributes:
        language: The language, as in the name of its file.
        file: The language file. It is not made if nothing was translated.
        translated: Number of the new translations.
        missing: Number of the texts that are still without a translation.
        failed: Keys that were tried without success.
        problem: Why the translating stopped, or "".
    """

    language: str
    file: Path
    translated: int = 0
    missing: int = 0
    failed: list[str] = field(default_factory=list)
    problem: str = ""


def translate(argv: list[str]) -> int:
    """Run shl translate. Return 0, 1 if texts are missing, or 2 after an error."""
    parser = _build_parser(
        "translate",
        "Translate the texts of a program into one or more languages. Texts that "
        "somebody has translated or corrected are kept.",
    )
    parser.add_argument(
        "languages", nargs="+", metavar="language", help="Such as fi, fin or pt-BR"
    )
    args = parser.parse_args(argv)
    return _run(args, args.languages)


def sync(argv: list[str]) -> int:
    """Run shl sync. Return 0, 1 if texts are missing, or 2 after an error."""
    parser = _build_parser(
        "sync",
        "Translate the texts that are missing from the language files of a "
        "program. Texts that are already in the files are not changed.",
    )
    return _run(parser.parse_args(argv), None)


def _build_parser(command: str, description: str) -> JsonParser:
    parser = JsonParser(
        FIELDS,
        prog=f"shl {command}",
        description=(
            f"{description} The texts are sent to the services that are on in "
            "shl-policy-config.json."
        ),
    )
    parser.add_argument("folder", type=Path, help="Folder of the language files")
    parser.add_argument(
        "--source",
        type=Path,
        metavar="FOLDER",
        help="Folder of the source code. New texts and the contexts are found there",
    )
    parser.add_argument(
        "--base-lang",
        metavar="LANGUAGE",
        help="Language of the original texts. Default: base_lang in config.conf "
        "of this folder",
    )
    return parser


def _run(args: argparse.Namespace, languages: list[str] | None) -> int:
    reports: list[LanguageReport] = []

    if not args.json:
        error = _translate_all(args, languages, reports)

        if error:
            _show_progress("")
            print(f"error: {error}", file=sys.stderr)
    else:
        with collected_warnings() as warnings:
            error = _translate_all(args, languages, reports)

        print_json(
            {
                "folder": str(args.folder),
                "from": args.base_lang or get_project_base_lang(),
                "languages": [
                    {
                        "language": report.language,
                        "file": str(report.file) if report.file.exists() else None,
                        "translated": report.translated,
                        "missing": report.missing,
                        "not_translated": report.failed,
                        "error": PROBLEM_MESSAGES.get(report.problem),
                    }
                    for report in reports
                ],
                "error": error or None,
                "warnings": warnings,
            }
        )

    if error:
        return 2

    return int(any(report.missing for report in reports))


def _translate_all(
    args: argparse.Namespace,
    languages: list[str] | None,
    reports: list[LanguageReport],
) -> str:
    """Translate the languages, and add a report of each one.

    Returns the error that stopped the command, or "".
    """
    parser = LanguageParser()

    try:
        base_lang, chosen = _choose_languages(args, languages)

        # The prompt templates are not translated, and the engine must not
        # make a folder for them here.
        with tempfile.TemporaryDirectory() as templates:
            engine = LocalizationEngine(
                # Its file is needed for every language.
                lang_code=base_lang,
                base_lang=base_lang,
                ui_folder=str(args.folder),
                template_folder=templates,
                config={"m_translation_enabled": True},
            )

            for language in chosen:
                identity = parser.get_text_id(language)
                report = LanguageReport(identity, args.folder / f"{identity}.json")
                reports.append(report)
                is_new = not report.file.exists()
                engine.set_language(language)

                try:
                    _translate(engine, args, languages is not None, report)
                finally:
                    # Otherwise shl sync would try the language every time.
                    if is_new and not engine.ui_localizer.has_texts():
                        report.file.unlink(missing_ok=True)

                if not args.json:
                    _print_report(report)

                if report.problem and report.problem != PROBLEM_LANGUAGE:
                    return PROBLEM_MESSAGES[report.problem]
    except KeyboardInterrupt:
        return "Stopped. The finished translations are saved."
    except (OSError, ValueError, sqlite3.Error) as error:
        return str(error)

    return ""


def _choose_languages(
    args: argparse.Namespace, languages: list[str] | None
) -> tuple[str, list[str]]:
    """Return the language of the texts, and the languages to translate into.

    Everything is checked here, before any file is made.
    """
    parser = LanguageParser()
    base_lang = args.base_lang or get_project_base_lang()

    if not base_lang:
        raise ValueError(
            "Tell the language of the original texts with --base-lang, or with "
            "base_lang in the [SETTINGS] section of config.conf in this folder"
        )

    base = parser.get_text_id(base_lang)

    # The folder is made when the first language is translated.
    files = (
        find_language_files(args.folder)
        if args.folder.exists() or languages is None
        else {}
    )

    if args.source is not None and not args.source.is_dir():
        raise ValueError(f"{args.source} is not a folder")

    if base not in files and not _has_texts(args.source):
        raise ValueError(
            f"The original texts were not found. There is no file of '{base}' in "
            f"{args.folder}. Give the folder of the source code with --source"
        )

    if languages is None:
        chosen = [language for language in files if language != base]

        if not chosen:
            raise ValueError(
                f"{args.folder} has no translations. Make one with shl translate"
            )
    else:
        # A language has one file, so it is translated only once.
        codes: dict[str, str] = {}

        for language in languages:
            codes.setdefault(parser.get_text_id(language), parser.get_code(language))

        chosen = list(codes.values())

        if base in codes:
            raise ValueError(f"The original texts are already in '{base}'")

    return base_lang, chosen


def _has_texts(source: Path | None) -> bool:
    return source is not None and any(result.keys for result in scan_tree(source))


def _translate(
    engine: LocalizationEngine,
    args: argparse.Namespace,
    translate_unchanged: bool,
    report: LanguageReport,
) -> None:
    """Translate one language, and fill in its report on the way."""
    key = ""

    for event in engine.preload(
        source_path=args.source,
        translate_unchanged=translate_unchanged,
        include_base_file=True,
    ):
        report.problem = event.problem

        if event.kind != KIND_TRANSLATE:
            continue

        # An event is sent before each text and after the last one.
        if key and event.translated == report.translated:
            report.failed.append(key)

        key, report.translated = event.current_key, event.translated
        report.missing = event.missing

        if not args.json:
            _show_progress(f"{report.language}  {event.done}/{event.total}")


def _print_report(report: LanguageReport) -> None:
    _show_progress("")
    print(
        f"{report.language}  {report.translated} translated, "
        f"{report.missing} missing"
    )

    if report.problem == PROBLEM_LANGUAGE:
        print(f"  {PROBLEM_MESSAGES[report.problem]}")
    elif not report.problem:
        for key in report.failed:
            print(f"  not translated: {key}")


def _show_progress(text: str) -> None:
    if sys.stderr.isatty():
        print(f"\r{text:<40}\r", end="", file=sys.stderr, flush=True)
