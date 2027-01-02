"""
File: texts.py — Collects the translations of a program for the audit.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shl.extract.scanner import (
    merge_contexts,
    merge_keys,
    merge_plurals,
    scan_tree,
)
from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator
from shl.plurals import add_contexts, find_plurals, get_rules, plan_texts
from shl.utils.language_file import find_language_files

from .database import make_id


@dataclass(frozen=True)
class AuditText:
    """A translation in a language file. The languages are GLFM identities."""

    key: str
    text: str
    translation: str
    source_lang: str
    target_lang: str
    context: str = ""
    keep: tuple[str, ...] = ()
    file: Path = Path()

    def is_in_sample(self, rate: float) -> bool:
        """Return True for a share of the texts, always for the same ones."""
        number = int(make_id(self.text, self.context)[:8], 16)
        return number < rate * 16**8


@dataclass
class ProgramTexts:
    """The translations by language.

    Attributes:
        languages: The translations of each language.
        without_original: Keys whose original text was not found.
    """

    languages: dict[str, list[AuditText]] = field(default_factory=dict)
    without_original: set[str] = field(default_factory=set)


def _read_file(path: Path) -> dict[str, str]:
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a language file")

    return {
        key: value
        for key, value in data.items()
        if isinstance(value, str) and value.strip()
    }


def collect_texts(
    folder: Path,
    base_lang: str,
    language: str | None = None,
    source_path: Path | None = None,
    is_own_translation: Callable[[AuditText], bool] = lambda _: False,
    find_kept_words: Callable[[str, str], tuple[str, ...]] = lambda *_: (),
) -> ProgramTexts:
    """Read the language files of a program.

    Args:
        folder: The folder of the language files.
        base_lang: Language of the texts in the code.
        language: Only this language. By default all but base_lang.
        source_path: Folder of the source code. The original texts that are
            not in the file of base_lang, and the contexts, are found there.
        is_own_translation: Tells if a translation is in the glossary of the
            user. It is not audited.
        find_kept_words: Returns the words of a text that are not translated
            into a language.
    """
    parser = LanguageParser()
    base = parser.get_text_id(base_lang)
    files = find_language_files(folder)
    originals: dict[str, str] = {}
    contexts: dict[str, str] = {}
    plurals: dict[str, dict[str, str]] = {}

    if source_path is not None:
        if not source_path.is_dir():
            raise ValueError(f"{source_path} is not a folder")

        results = list(scan_tree(source_path))
        contexts = merge_contexts(results)
        plurals = merge_plurals(results)
        originals = {
            key: default or key for key, default in merge_keys(results).items()
        }

    if base in files:
        base_texts = _read_file(files[base])
        only_in_file = {
            key: text for key, text in base_texts.items() if key not in originals
        }
        plurals = {**find_plurals(only_in_file), **plurals}
        originals.update(base_texts)

    if not originals:
        raise ValueError(
            f"The original texts were not found. There is no file of '{base}' in "
            f"{folder}. Give the folder of the source code"
        )

    if language is None:
        chosen = [name for name in files if name != base]
    else:
        chosen = [parser.get_text_id(language)]

        if chosen == [base]:
            raise ValueError("The language of the original texts is not audited")

    if not chosen or not files.keys() >= set(chosen):
        raise ValueError(f"{folder} has no file of {language or 'another language'}")

    texts = ProgramTexts()
    validator = LanguageValidator()
    code_originals, code_contexts = originals, contexts

    for target in chosen:
        texts.languages[target] = []
        needed, plural_texts = plan_texts(
            code_originals,
            plurals,
            get_rules(validator, base),
            get_rules(validator, target),
        )
        originals = {**code_originals, **needed}
        contexts = dict(code_contexts)
        add_contexts(contexts, plurals, plural_texts)

        for key, translation in _read_file(files[target]).items():
            if key not in originals:
                texts.without_original.add(key)
                continue

            text = AuditText(
                key=key,
                text=originals[key],
                translation=translation,
                source_lang=base,
                target_lang=target,
                context=" ".join(contexts.get(key, "").split()),
                keep=tuple(find_kept_words(originals[key], target)),
                file=files[target],
            )

            if not is_own_translation(text):
                texts.languages[target].append(text)

    return texts
