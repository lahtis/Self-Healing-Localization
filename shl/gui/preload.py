"""Preload generator for SHL 2.0.

Scans source code, translates missing keys, yields PreloadEvent
instances. UI adapters consume the event stream and display
progress however they choose.

This module is UI-agnostic. It does not import GTK, Flet or any
other GUI toolkit.
"""
import json
import logging
from collections.abc import Iterator
from functools import partial
from pathlib import Path

from shl.engine.localizer import Localizer
from shl.engine.preload import (
    BASE_LANG_MISSING,
    KIND_LANGUAGE,
    KIND_READY,
    KIND_SCAN,
    KIND_TRANSLATE,
    PROBLEM_LANGUAGE,
    PROBLEM_MESSAGES,
    PreloadEvent,
    ServiceWatch,
)
from shl.engine.translation import get_own_translation, translate_text
from shl.engine.translation.exceptions import LanguageNotSupportedError
from shl.engine.translation.groups import GroupTranslator, translate_in_group
from shl.engine.translation.metadata import TranslationRequest
from shl.extract.scanner import (
    merge_contexts,
    merge_keys,
    merge_plurals,
    scan_tree,
)
from shl.gui.paths import Paths
from shl.json_file import write_json
from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator
from shl.plurals import PluralText, add_contexts, get_rules, plan_texts
from shl.utils.language_file import locked_folder

logger = logging.getLogger(__name__)


def _load_json(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items() if v is not None}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load %s: %s", path, exc)
        return {}


def _save_json(path: Path, data: dict[str, str]) -> bool:
    """Add the missing texts to the file.

    The texts that another program or the user has saved are kept, and
    copied to data.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with locked_folder(path.parent):
            data.update(_load_json(path))
            write_json(path, data, indent=2)
        return True
    except OSError as exc:
        logger.error("Failed to save %s: %s", path, exc)
        return False


def preload(
    source_path: Path,
    app_name: str,
    lang_code: str,
    base_lang: str,
    use_translation: bool = True,
) -> Iterator[PreloadEvent]:
    """Scan source, translate missing keys, yield progress events.

    Steps:
        1. Scan all .py files under source_path for translation keys.
        2. Load the language file. If it does not exist, it is created
           from a file with an older name, such as fi.json.
        3. Determine which keys are missing.
        4. Translate missing keys one by one, saving after each
           success so an interrupted run keeps its progress.
        5. Save anything still unsaved.

    A key is written to the locale file only when it has a real value:
    its translation, or the source text when lang_code is the base
    language. Keys that could not be translated stay missing, so the
    next run tries them again.

    base_lang is the language of the texts in the code. ValueError is raised
    if it is empty.

    Every step yields PreloadEvent so the caller can display progress.
    """
    if not base_lang:
        raise ValueError(BASE_LANG_MISSING)

    Paths.ensure_all(app_name)
    lang_file = Paths.app_lang_file(app_name, lang_code)
    source_path = Path(source_path)

    # ---------- Step 1: scan ----------
    yield PreloadEvent(
        kind=KIND_SCAN,
        done=0,
        total=1,
        message="Scanning source files...",
    )

    scan_results = list(scan_tree(source_path))
    keys = merge_keys(scan_results)
    contexts = merge_contexts(scan_results)

    yield PreloadEvent(
        kind=KIND_SCAN,
        done=1,
        total=1,
        message=f"Found {len(keys)} translation keys",
        translated=0,
        missing=len(keys),
    )

    # ---------- Step 2: load existing ----------
    # The library knows the older names, and keeps a copy of a broken file.
    Localizer(lang_code, base_lang, str(lang_file.parent)).close()
    existing = _load_json(lang_file)
    parser = LanguageParser()
    is_base_lang = parser.get_text_id(lang_code) == parser.get_text_id(base_lang)
    plural_texts: dict[str, PluralText] = {}

    if not is_base_lang:
        validator = LanguageValidator()
        plurals = merge_plurals(scan_results)
        keys, plural_texts = plan_texts(
            keys,
            plurals,
            get_rules(validator, base_lang),
            get_rules(validator, lang_code),
        )
        add_contexts(contexts, plurals, plural_texts)

    missing = {k: v for k, v in keys.items() if k not in existing}

    yield PreloadEvent(
        kind=KIND_LANGUAGE,
        done=0,
        total=1,
        message=f"{len(existing)} existing, {len(missing)} missing",
        translated=len(existing),
        missing=len(missing),
    )

    # ---------- Step 3: translate missing ----------
    total = len(missing)
    added_count = 0
    failed_count = 0
    unsaved = False
    unsupported = False
    services = ServiceWatch()
    # The glossary works also for a language that no service has.
    own_texts = {
        key: get_own_translation(default or key, lang_code, base_lang)
        for key, default in missing.items()
        if key not in plural_texts or plural_texts[key].is_exact
    }

    groups = GroupTranslator(
        {
            key: TranslationRequest(
                text=(
                    plural_texts[key].source if key in plural_texts else default or key
                ),
                source_lang=base_lang,
                target_lang=lang_code,
                context=contexts.get(key),
            )
            for key, default in missing.items()
            if own_texts.get(key) is None
        }
    )

    for i, (key, default) in enumerate(missing.items()):
        source_text = default or key
        value = source_text if is_base_lang else None

        if use_translation and not is_base_lang:
            value = own_texts.get(key)

        if (
            use_translation
            and not is_base_lang
            and not value
            and not unsupported
            and not services.stopped
        ):
            try:
                translate = partial(
                    translate_in_group,
                    services,
                    groups,
                    key,
                    translate_text,
                    base_lang,
                    lang_code,
                    contexts.get(key),
                )
                plural = plural_texts.get(key)
                value = (
                    plural.translate(translate, base_lang, lang_code)
                    if plural
                    else translate(source_text)
                )
            except LanguageNotSupportedError as exc:
                # Every remaining key would fail the same way.
                logger.warning(
                    "Language pair %s -> %s is not supported: %s",
                    base_lang, lang_code, exc,
                )
                unsupported = True
            except Exception as exc:
                logger.warning(
                    "Translation failed for key %r: %s", key, exc
                )

        if use_translation and not value:
            failed_count += 1

        if value:
            existing[key] = value
            added_count += 1
            unsaved = True
            if not is_base_lang:
                unsaved = not _save_json(lang_file, existing)

        yield PreloadEvent(
            kind=KIND_TRANSLATE,
            done=i + 1,
            total=total,
            message=f"Translating {i + 1}/{total}",
            translated=added_count,
            missing=total - added_count,
            current_key=key,
        )

    # ---------- Step 4: save ----------
    if unsaved or not lang_file.exists():
        saved = _save_json(lang_file, existing)
    else:
        saved = True

    if saved:
        message = f"Saved {len(existing)} keys to {lang_file.name}"
    else:
        message = f"Failed to save {lang_file.name}"

    problem = PROBLEM_LANGUAGE if unsupported else services.problem

    if problem and failed_count:
        message += (
            f" ({failed_count} translations failed. {PROBLEM_MESSAGES[problem]})"
        )
    elif failed_count:
        message += f" ({failed_count} translations failed)"

    yield PreloadEvent(
        kind=KIND_READY,
        done=1,
        total=1,
        message=message,
        translated=len(existing),
        missing=total - added_count if saved else total,
        problem=problem if failed_count else "",
    )
