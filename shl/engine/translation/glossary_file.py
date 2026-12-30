"""
File: glossary_file.py — A glossary as a file that can be given to others.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    The file is JSON. It has the words of one language or of all of them, and the
    author and the license if they are given. Nothing else is written to it.

    A file from somebody else is not trusted. Every row is checked, and what
    the user already has in the glossary is never changed.
"""

import json
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shl.json_file import write_json

from .checks import is_control
from .glossary import Glossary, GlossaryContent, check_translation
from .html import has_hidden_markup
from .router import get_language_identity

FORMAT = "shl-glossary"
VERSION = 1
LISTS = ("kept_words", "translations")


class GlossaryFileError(ValueError):
    """The file is not a glossary that this version can read."""


@dataclass
class GlossaryImport:
    """What a file has, compared with the glossary of the user.

    Attributes:
        author: Who made the file, if it is told.
        license: License of the words, if it is told.
        new: The words that can be added.
        same: How many words the glossary already has.
        different: Words that the user has decided in another way. They
            are not added.
        refused: Rows that cannot be used, and the reasons.
    """

    author: str = ""
    license: str = ""
    new: GlossaryContent = field(
        default_factory=lambda: GlossaryContent(frozenset(), {})
    )
    same: int = 0
    different: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


def one_line(text: str) -> str:
    """Return a text of a file so that it is safe to show in a terminal."""
    return " ".join("".join(" " if is_control(c) else c for c in text).split())


def export_glossary(
    glossary: Glossary,
    path: Path,
    target_lang: str | None = None,
    author: str = "",
    license_name: str = "",
) -> GlossaryContent:
    """Write the glossary to a new file, and return what was written.

    Args:
        glossary: The glossary of the user.
        path: The file. It must not exist.
        target_lang: Write only the words of this language, and those that are
            kept in all languages. By default everything is written.
        author: Who made the words.
        license_name: How others may use them.

    Raises:
        ValueError: There is nothing to write, or the language is unknown.
        FileExistsError: The file exists.
    """
    language = get_language_identity(target_lang) if target_lang else None
    content = glossary.read()
    chosen = GlossaryContent(
        frozenset(
            row for row in content.kept_words if not language or row[1] in ("", language)
        ),
        {
            key: translation
            for key, translation in content.translations.items()
            if not language or key[2] == language
        },
    )

    if not any(chosen):
        raise ValueError("The glossary has no words to export")

    if path.exists():
        raise FileExistsError(f"{path} already exists")

    data: dict[str, Any] = {"format": FORMAT, "version": VERSION}
    data |= {
        name: value
        for name, value in (("author", author), ("license", license_name))
        if value
    }
    data["kept_words"] = [
        {"word": word, "target_lang": target or None}
        for word, target in sorted(chosen.kept_words)
    ]
    data["translations"] = [
        {
            "text": text,
            "translation": translation,
            "source_lang": source,
            "target_lang": target,
        }
        for (source, text, target), translation in sorted(
            chosen.translations.items(), key=lambda row: (row[0][1], row[0])
        )
    ]
    write_json(path, data, indent=2, end="\n")
    return chosen


def read_glossary_file(glossary: Glossary, path: Path) -> GlossaryImport:
    """Read a file and compare it with the glossary. Nothing is saved.

    Raises:
        GlossaryFileError: The file is not a glossary.
        OSError: The file cannot be read.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError) as error:
        raise GlossaryFileError(f"{path} is not a JSON file: {error}") from error

    return compare_glossary(glossary, data, str(path))


def compare_glossary(glossary: Glossary, data: object, name: str) -> GlossaryImport:
    """Compare the content of a glossary file with the glossary. Nothing is saved.

    Args:
        glossary: The glossary of the user.
        data: The content. It is not trusted.
        name: Where the content is from, for the errors.

    Raises:
        GlossaryFileError: The content is not a glossary.
    """
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise GlossaryFileError(f"{name} is not a glossary of SHL")

    if data.get("version") != VERSION:
        raise GlossaryFileError(f"{name} needs another version of SHL")

    kept_rows, translation_rows = (
        data.get(key, []) for key in LISTS
    )

    if not isinstance(kept_rows, list) or not isinstance(translation_rows, list):
        raise GlossaryFileError(f"{name} has no lists of words")

    own = glossary.read()
    kept: set[tuple[str, str]] = set()
    translations: dict[tuple[str, str, str], str] = {}
    result = GlossaryImport(
        author=one_line(str(data.get("author") or "")),
        license=one_line(str(data.get("license") or "")),
    )

    for number, row in enumerate(translation_rows, start=1):
        try:
            text, translation = _read_text(row, "text"), _read_text(row, "translation")
            check_translation(text, translation)

            if has_hidden_markup(translation) and not has_hidden_markup(text):
                raise ValueError("The HTML tags must be the same")

            key = (
                get_language_identity(_read_text(row, "source_lang")),
                text,
                get_language_identity(_read_text(row, "target_lang")),
            )
        except ValueError as error:
            result.refused.append(f"translation {number}: {one_line(str(error))}")
            continue

        previous = own.translations.get(key, translations.get(key))

        if previous == translation:
            result.same += 1
        elif previous is not None or _is_kept(own.kept_words, text, key[2]):
            result.different.append(f"{text} -> {translation}")
        else:
            translations[key] = translation

    # A word cannot be both kept and translated.
    translated: dict[str, set[str]] = {}

    for _, text, language in own.translations | translations:
        translated.setdefault(text, set()).add(language)

    for number, row in enumerate(kept_rows, start=1):
        try:
            word = _read_text(row, "word")
            target = (
                get_language_identity(_read_text(row, "target_lang"))
                if row.get("target_lang") is not None
                else ""
            )
        except ValueError as error:
            result.refused.append(f"kept word {number}: {one_line(str(error))}")
            continue

        languages = translated.get(word, set())

        if _is_kept(own.kept_words, word, target) or _is_kept(kept, word, target):
            result.same += 1
        elif target in languages or (languages and not target):
            result.different.append(word)
        else:
            kept.add((word, target))

    result.new = GlossaryContent(frozenset(kept), translations)
    return result


def _is_kept(
    kept_words: AbstractSet[tuple[str, str]], word: str, language: str
) -> bool:
    return (word, "") in kept_words or (word, language) in kept_words


def _read_text(row: object, name: str) -> str:
    text = row.get(name) if isinstance(row, dict) else None

    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{name} is missing")

    if any(is_control(letter) and letter not in "\n\t" for letter in text):
        raise ValueError(f"{name} has control characters")

    return text.strip()
