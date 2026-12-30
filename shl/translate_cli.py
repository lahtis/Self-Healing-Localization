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
from collections.abc import Iterable
from pathlib import Path

from shl.config.settings import get_project_base_lang
from shl.engine import LocalizationEngine
from shl.engine.preload import (
    KIND_TRANSLATE,
    PROBLEM_LANGUAGE,
    PROBLEM_MESSAGES,
)
from shl.extract.scanner import scan_tree
from shl.language_parser import LanguageParser
from shl.utils.lang_utils import parse_bcp47
from shl.utils.language_file import find_language_files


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


def _build_parser(command: str, description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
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
    parser = LanguageParser()

    try:
        base_lang, chosen = _choose_languages(args, languages)
        missing = 0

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
                file = args.folder / f"{parser.get_text_id(language)}.json"
                is_new = not file.exists()
                engine.set_language(language)

                try:
                    failed, problem = _translate(
                        engine, args.source, languages is not None
                    )
                finally:
                    # Otherwise shl sync would try the language every time.
                    if is_new and not engine.ui_localizer.has_texts():
                        file.unlink(missing_ok=True)

                missing += len(failed)

                if problem and problem != PROBLEM_LANGUAGE:
                    print(f"error: {PROBLEM_MESSAGES[problem]}", file=sys.stderr)
                    return 2
    except KeyboardInterrupt:
        print("\nStopped. The finished translations are saved.", file=sys.stderr)
        return 2
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    return int(missing > 0)


def _choose_languages(
    args: argparse.Namespace, languages: list[str] | None
) -> tuple[str, list[str]]:
    """Return the language of the texts, and the languages to translate into.

    Everything is checked here, before any file is made.
    """
    parser = LanguageParser()
    base_lang = args.base_lang or get_project_base_lang()

    if not base_lang:
        raise ValueError("Tell the language of the original texts with --base-lang")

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
            identity = parser.get_text_id(language)
            # The region is kept, but GLFM also finds a language by its name.
            is_code = parse_bcp47(language)[0] is not None
            codes.setdefault(identity, language if is_code else identity)

        chosen = list(codes.values())

        if base in codes:
            raise ValueError(f"The original texts are already in '{base}'")

    return base_lang, chosen


def _has_texts(source: Path | None) -> bool:
    return source is not None and any(result.keys for result in scan_tree(source))


def _translate(
    engine: LocalizationEngine, source: Path | None, translate_unchanged: bool
) -> tuple[list[str], str]:
    """Translate one language and print the result.

    Returns the keys that were left without a translation, and the problem
    that stopped the translating.
    """
    language = engine.ui_localizer.lang_code
    failed: list[str] = []
    translated = 0
    key = problem = ""

    for event in engine.preload(
        source_path=source,
        translate_unchanged=translate_unchanged,
        include_base_file=True,
    ):
        problem = event.problem

        if event.kind != KIND_TRANSLATE:
            continue

        # An event is sent before each text and after the last one.
        if key and event.translated == translated:
            failed.append(key)

        key, translated = event.current_key, event.translated
        _show_progress(f"{language}  {event.done}/{event.total}")

    _show_progress("")
    print(f"{language}  {translated} translated, {len(failed)} missing")

    if problem == PROBLEM_LANGUAGE:
        print(f"  {PROBLEM_MESSAGES[problem]}")
    elif not problem:
        _print_keys(failed)

    return failed, problem


def _print_keys(keys: Iterable[str]) -> None:
    for key in keys:
        print(f"  not translated: {key}")


def _show_progress(text: str) -> None:
    if sys.stderr.isatty():
        print(f"\r{text:<40}\r", end="", file=sys.stderr, flush=True)
