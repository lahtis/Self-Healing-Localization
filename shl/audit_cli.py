"""Command shl audit: a language model gives scores to the translations."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from shl.audit import save_translation_service
from shl.audit.auditor import AuditResult, audit, choose_model, suggest
from shl.audit.corrections import CorrectionError, save_correction
from shl.audit.remarks import find_remarks
from shl.audit.scoring import AuditScore
from shl.audit.settings import AuditSettings, read_settings
from shl.audit.texts import AuditText, collect_texts
from shl.config.policy_manager import ConfigManager
from shl.config.settings import load_settings
from shl.engine.translation.glossary import Glossary
from shl.engine.translation.language_models.services import SERVICES, list_models
from shl.engine.translation.language_models.settings import (
    ModelServiceError,
    ModelSettingsError,
)
from shl.engine.translation.router import replace_translation


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shl audit",
        description=(
            "Give scores to the translations of a program with a language model. "
            "Nothing is changed without --accept. The texts are sent to the service "
            "that is on in the audit section of shl-policy-config.json."
        ),
    )
    parser.add_argument(
        "folder", nargs="?", type=Path, help="Folder of the language files"
    )
    parser.add_argument(
        "--service",
        help="Use this service, if several are on. Default: the smallest priority",
    )
    parser.add_argument(
        "--models",
        nargs="?",
        const="",
        metavar="SERVICE",
        help="Show the models of a service, and do nothing else",
    )
    parser.add_argument("--language", help="Default: all languages in the folder")
    parser.add_argument(
        "--base-lang",
        metavar="LANGUAGE",
        help="Language of the original texts. Default: base_lang in the settings",
    )
    parser.add_argument(
        "--source",
        type=Path,
        metavar="FOLDER",
        help="Folder of the source code. The contexts of the texts are found there",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="Print JSON")
    output.add_argument(
        "--accept",
        action="store_true",
        help="Ask for corrections, and choose one by one which of them are saved",
    )
    return parser


def _collect(args: argparse.Namespace) -> tuple[list[AuditText], set[str]]:
    base_lang = args.base_lang or load_settings().get("base_lang")

    if not base_lang:
        raise ValueError(
            "Tell the language of the original texts with --base-lang, or with "
            "base_lang in the [SETTINGS] section of config.conf in this folder"
        )

    glossary = Glossary()

    def is_own(text: AuditText) -> bool:
        own = glossary.get_translation(text.text, text.target_lang, text.source_lang)
        return own == text.translation

    found = collect_texts(
        args.folder,
        base_lang,
        args.language,
        args.source,
        is_own_translation=is_own,
        find_kept_words=glossary.get_kept_words,
    )
    return (
        [text for texts in found.languages.values() for text in texts],
        found.without_original,
    )


def _is_flagged(result: AuditResult, settings: AuditSettings) -> bool:
    return result.score is not None and result.score.score < settings.min_score


def _find_flagged(
    results: list[AuditResult],
    settings: AuditSettings,
) -> list[tuple[AuditResult, AuditScore]]:
    """Return the flagged translations, the lowest score first."""
    flagged = [
        (result, result.score)
        for result in results
        if result.score is not None and _is_flagged(result, settings)
    ]
    return sorted(flagged, key=lambda row: row[1].score)


def _summarize(
    results: list[AuditResult],
    settings: AuditSettings,
) -> list[dict[str, Any]]:
    """Return the number and the average score by language and service."""
    groups: dict[tuple[str, str], list[AuditResult]] = {}

    for result in results:
        if result.score is not None:
            group = (result.text.target_lang, result.service or "unknown")
            groups.setdefault(group, []).append(result)

    return [
        {
            "language": language,
            "service": service,
            "texts": len(rows),
            "average": round(
                sum(row.score.score for row in rows if row.score) / len(rows)
            ),
            "flagged": sum(_is_flagged(row, settings) for row in rows),
        }
        for (language, service), rows in sorted(groups.items())
    ]


def _as_json(
    result: AuditResult,
    settings: AuditSettings,
    suggestions: dict[AuditText, str],
) -> dict[str, Any]:
    text, score = result.text, result.score
    return {
        "key": text.key,
        "language": text.target_lang,
        "text": text.text,
        "context": text.context,
        "translation": text.translation,
        "service": result.service,
        "score": score.score if score else None,
        "fluency": score.fluency if score else None,
        "fidelity": score.fidelity if score else None,
        "reason": score.reason if score else None,
        "flagged": _is_flagged(result, settings),
        "suggestion": suggestions.get(text) or None,
        "remarks": find_remarks(text),
        "problem": result.problem or None,
    }


def _print_report(
    results: list[AuditResult],
    settings: AuditSettings,
    without_original: set[str],
    suggestions: dict[AuditText, str],
) -> None:
    flagged = _find_flagged(results, settings)

    if flagged:
        print(f"Score below {settings.min_score:g}:")

    for result, score in flagged:
        text = result.text
        service = result.service or "unknown"
        print(
            f"\n  {score.score:>3}  {text.text} -> {text.translation}"
            f"  ({text.target_lang}, {service})\n"
            f"       fluency {score.fluency}, fidelity {score.fidelity}. {score.reason}"
        )

        if suggestions.get(text):
            print(f"       suggestion: {suggestions[text]}")

    remarks = [(result.text, find_remarks(result.text)) for result in results]

    if any(found for _, found in remarks):
        print("\nNot usual in the language:")

    for text, found in remarks:
        if found:
            print(f"\n  {text.text} -> {text.translation}  ({text.target_lang})")

        for remark in found:
            print(f"       {remark}")

    failed = [result for result in results if result.score is None]

    if failed:
        print("\nNot audited, tried again next time:")

    for result in failed:
        text = result.text
        print(f"  {text.text} -> {text.translation}: {result.problem}")

    if without_original:
        print(f"\nThe original text was not found: {len(without_original)} keys")

    print(f"\n{'Language':<10}{'Service':<26}{'Texts':>6}{'Average':>9}{'Flagged':>9}")

    for row in _summarize(results, settings):
        print(
            f"{row['language']:<10}{row['service']:<26}{row['texts']:>6}"
            f"{row['average']:>9}{row['flagged']:>9}"
        )

    earlier = sum(not result.is_new for result in results)
    print(
        f"\n{settings.service}, {settings.model}. "
        f"{len(results)} translations, {earlier} of them audited before."
    )
    print("The scores are the opinion of a language model, and it can be wrong.")


def _read_settings(
    service: str | None, needs_model: bool = True
) -> AuditSettings:
    with ConfigManager() as policy:
        try:
            return read_settings(
                policy.get_value("audit"), SERVICES, service, needs_model
            )
        except ModelSettingsError as error:
            raise ModelSettingsError(f"{policy.path}: {error}") from error


def _print_models(service: str | None) -> None:
    settings = _read_settings(service, needs_model=False)
    models = list_models(settings)
    used = choose_model(settings).model if settings.model else ""

    for model in models:
        mark = "*" if model.name == used else " "
        print(f"{mark} {model.created[:10]:<10}  {model.name}")

    print(f"\n{settings.service}: {len(models)} models.{' * is in use.' if used else ''}")


def _choose(
    flagged: list[tuple[AuditResult, AuditScore]],
    suggestions: dict[AuditText, str],
    settings: AuditSettings,
) -> int:
    """Ask the user about every flagged translation. Return how many were corrected."""
    corrected = 0

    for number, (result, score) in enumerate(flagged, start=1):
        text = result.text
        suggestion = suggestions.get(text, "")
        choices = "[y]es, [e]dit, [n]o, [q]uit" if suggestion else "[e]dit, [n]o, [q]uit"

        print(f"\n{number}/{len(flagged)}  {text.text}  ({text.target_lang})")

        if text.context:
            print(f"  context:    {text.context}")

        print(f"  now:        {text.translation}")
        print(f"  suggestion: {suggestion or 'none that can be used'}")
        print(f"  reason:     {score.reason}")

        for remark in find_remarks(text):
            print(f"  remark:     {remark}")

        while True:
            answer = input(f"Save the suggestion? {choices}: ").strip().lower()

            if answer in ("q", "quit"):
                return corrected
            if answer in ("n", "no"):
                break
            if answer in ("e", "edit"):
                correction = input("Your translation: ")
            elif answer in ("y", "yes") and suggestion:
                correction = suggestion
            else:
                continue

            try:
                new = save_correction(text, correction)
            except CorrectionError as error:
                print(f"Not saved. {error}.")
                continue

            corrected += 1
            replace_translation(
                text.text,
                text.translation,
                new,
                text.target_lang,
                text.source_lang,
                text.context,
            )

            # A translation of the user has no service.
            if correction == suggestion:
                save_translation_service(
                    text.text,
                    new,
                    text.target_lang,
                    text.source_lang,
                    settings.service.lower(),
                )

            print("Saved.")
            break

    return corrected


def main(argv: list[str]) -> int:
    """Return 0, or 1 if translations were flagged, or 2 after an error."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.models is not None:
        try:
            _print_models(args.models or args.service)
            return 0
        except (ModelServiceError, ValueError, OSError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 2

    if args.folder is None:
        parser.error("the folder of the language files is missing")

    results: list[AuditResult] = []
    suggestions: dict[AuditText, str] = {}

    try:
        settings = choose_model(_read_settings(args.service))
        texts, without_original = _collect(args)
        texts = [text for text in texts if text.is_in_sample(settings.sample_rate)]
        problem = ""

        try:
            for result in audit(texts, settings):
                results.append(result)

                if sys.stderr.isatty():
                    print(f"\r{len(results)}/{len(texts)}", end="", file=sys.stderr)

            if settings.suggest or args.accept:
                # In the order of the files, so that a group has one language.
                flagged_texts = [
                    (result.text, result.score)
                    for result in results
                    if result.score is not None and _is_flagged(result, settings)
                ]
                suggestions.update(suggest(flagged_texts, settings))
        except ModelServiceError as error:
            problem = str(error)
        except KeyboardInterrupt:
            problem = "Stopped. The scores so far are saved"
        finally:
            if sys.stderr.isatty():
                print("\r", end="", file=sys.stderr)
    except (ModelServiceError, ValueError, OSError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if args.json:
        report = {
            "audit_service": settings.service,
            "model": settings.model,
            "min_score": settings.min_score,
            "summary": _summarize(results, settings),
            "results": [_as_json(result, settings, suggestions) for result in results],
            "without_original": sorted(without_original),
        }
        print(json.dumps(report, ensure_ascii=False, indent=4))
    elif results or not problem:
        _print_report(results, settings, without_original, suggestions)

    if problem:
        left = len(texts) - len(results)
        what = f"{left} texts were not audited" if left else "Suggestions are missing"
        print(f"error: {problem} ({what})", file=sys.stderr)
        return 2

    flagged = _find_flagged(results, settings)
    corrected = 0

    if args.accept:
        try:
            corrected = _choose(flagged, suggestions, settings)
        except (EOFError, KeyboardInterrupt):
            # What was accepted before this is already saved.
            print()
            return 1
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"error: {error}", file=sys.stderr)
            return 2

    return int(len(flagged) > corrected)
