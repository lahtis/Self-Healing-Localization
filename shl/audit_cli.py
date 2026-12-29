"""Command shl audit: a language model gives scores to the translations."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from shl.audit.auditor import SERVICES, AuditResult, audit
from shl.audit.scoring import AuditServiceError
from shl.audit.settings import AuditSettings, AuditSettingsError, read_settings
from shl.audit.texts import AuditText, collect_texts
from shl.config.policy_manager import ConfigManager
from shl.config.settings import load_settings
from shl.engine.translation.glossary import Glossary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shl audit",
        description=(
            "Give scores to the translations of a program with a language model. "
            "Nothing is changed. The texts are sent to the service that is on in "
            "the audit section of shl-policy-config.json."
        ),
    )
    parser.add_argument("folder", type=Path, help="Folder of the language files")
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
    parser.add_argument("--json", action="store_true", help="Print JSON")
    return parser


def _collect(args: argparse.Namespace) -> tuple[list[AuditText], set[str]]:
    base_lang = args.base_lang or load_settings().get("base_lang")

    if not base_lang:
        raise ValueError("Tell the language of the original texts with --base-lang")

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


def _as_json(result: AuditResult, settings: AuditSettings) -> dict[str, Any]:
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
        "problem": result.problem or None,
    }


def _print_report(
    results: list[AuditResult],
    settings: AuditSettings,
    without_original: set[str],
) -> None:
    flagged = [result for result in results if _is_flagged(result, settings)]
    flagged.sort(key=lambda result: result.score.score if result.score else 0)

    if flagged:
        print(f"Score below {settings.min_score:g}:")

    for result in flagged:
        text, score = result.text, result.score
        assert score is not None
        service = result.service or "unknown"
        print(
            f"\n  {score.score:>3}  {text.text} -> {text.translation}"
            f"  ({text.target_lang}, {service})\n"
            f"       fluency {score.fluency}, fidelity {score.fidelity}. {score.reason}"
        )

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


def main(argv: list[str]) -> int:
    """Return 0, or 1 if translations were flagged, or 2 after an error."""
    args = _build_parser().parse_args(argv)
    results: list[AuditResult] = []

    try:
        with ConfigManager() as policy:
            try:
                settings = read_settings(policy.get_value("audit"), SERVICES)
            except AuditSettingsError as error:
                raise AuditSettingsError(f"{policy.path}: {error}") from error

        texts, without_original = _collect(args)
        texts = [text for text in texts if text.is_in_sample(settings.sample_rate)]
        problem = ""

        try:
            for result in audit(texts, settings):
                results.append(result)

                if sys.stderr.isatty():
                    print(f"\r{len(results)}/{len(texts)}", end="", file=sys.stderr)
        except AuditServiceError as error:
            problem = str(error)
        except KeyboardInterrupt:
            problem = "Stopped. The scores so far are saved"
        finally:
            if sys.stderr.isatty():
                print("\r", end="", file=sys.stderr)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if args.json:
        report = {
            "audit_service": settings.service,
            "model": settings.model,
            "min_score": settings.min_score,
            "summary": _summarize(results, settings),
            "results": [_as_json(result, settings) for result in results],
            "without_original": sorted(without_original),
        }
        print(json.dumps(report, ensure_ascii=False, indent=4))
    elif results or not problem:
        _print_report(results, settings, without_original)

    if problem:
        left = len(texts) - len(results)
        print(f"error: {problem} ({left} texts were not audited)", file=sys.stderr)
        return 2

    return int(any(_is_flagged(result, settings) for result in results))
