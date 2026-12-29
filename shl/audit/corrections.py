"""
File: corrections.py — Saves a correction that the user has accepted.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json

from shl.json_file import write_json
from shl.utils.language_file import locked_folder

from .suggestions import find_problem
from .texts import AuditText


class CorrectionError(ValueError):
    """The correction was not saved."""


def save_correction(text: AuditText, correction: str) -> str:
    """Replace one translation in its language file, and return the new one.

    The spaces around the present translation stay.

    Raises:
        CorrectionError: The correction cannot be used, or the translation has
            changed after the audit.
    """
    problem = find_problem(text, correction)

    if problem:
        raise CorrectionError(problem)

    present = text.translation.strip()
    new = text.translation.replace(present, correction.strip(), 1)

    with locked_folder(text.file.parent):
        texts = json.loads(text.file.read_text(encoding="utf-8"))

        if not isinstance(texts, dict) or texts.get(text.key) != text.translation:
            raise CorrectionError("The translation has changed after the audit")

        texts[text.key] = new
        write_json(text.file, texts)

    return new
