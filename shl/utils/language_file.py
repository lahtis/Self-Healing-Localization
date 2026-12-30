"""
File: shl/utils/language_file.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Finds the language files of a program, and lets several programs save
    texts in the same file.

    A program holds the lock of the folder while it reads the file,
    merges its own changes with the changes of the others, and writes
    the result.
"""

import contextlib
import logging
import os
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from shl.language_parser import LanguageParser

try:
    import fcntl
except ImportError:  # Not available on Windows
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# A program that has stopped must not stop the others for ever.
LOCK_TIMEOUT_SECONDS = 10.0

_MISSING = object()


def find_language_files(folder: Path) -> dict[str, Path]:
    """Return the language files of a folder by the identity of the language."""
    if not folder.is_dir():
        raise ValueError(f"{folder} is not a folder")

    parser = LanguageParser()
    files: dict[str, Path] = {}

    for path in sorted(folder.glob("*.json")):
        try:
            language = parser.get_text_id(path.stem)
        except ValueError:
            continue

        # An older version may have left a file with another name, such as
        # fi.json. The one that is named by the identity is in use.
        if language not in files or path.stem == language:
            files[language] = path

    return files


@contextlib.contextmanager
def locked_folder(folder: str | os.PathLike[str]) -> Iterator[None]:
    """Keep other programs from saving in the folder.

    The folder itself is locked, so no lock files are left in it. The
    lock is released when the program ends, even if it crashes. If the
    folder cannot be locked, the work is done without the lock.
    """

    descriptor = _lock(folder)

    try:
        yield
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _lock(folder: str | os.PathLike[str]) -> int | None:
    if fcntl is None:
        return None

    try:
        descriptor = os.open(folder or os.curdir, os.O_RDONLY)
    except OSError as error:
        logger.debug("Folder %s cannot be locked: %s", folder, error)
        return None

    end = time.monotonic() + LOCK_TIMEOUT_SECONDS

    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return descriptor
        except BlockingIOError:
            if time.monotonic() < end:
                time.sleep(0.005)
                continue
            logger.warning("Another program keeps %s locked", folder)
        except OSError as error:
            logger.debug("Folder %s cannot be locked: %s", folder, error)

        os.close(descriptor)
        return None


def file_state(path: str | os.PathLike[str]) -> tuple[int, int, int] | None:
    """Return a value that changes when the file is written."""
    try:
        status = os.stat(path)
    except OSError:
        return None

    return status.st_ino, status.st_mtime_ns, status.st_size


def merge_texts(
    known: Mapping[str, Any],
    mine: Mapping[str, Any],
    file: Mapping[str, Any],
) -> dict[str, Any]:
    """Merge the changes of this program with the content of the file.

    known is the content of the file when this program last read or
    wrote it. A text that differs from it in mine was changed here, and
    that change is kept. Every other text is taken from the file.
    """

    merged = dict(file)

    for key in known.keys() | mine.keys():
        value = mine.get(key, _MISSING)

        if value == known.get(key, _MISSING):
            continue

        if value is _MISSING:
            merged.pop(key, None)
        elif key in file:
            merged[key] = value

    # New texts in the order in which they were added.
    for key, value in mine.items():
        if key not in merged and value != known.get(key, _MISSING):
            merged[key] = value

    return merged


def take_changes(
    texts: dict[str, Any],
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> None:
    """Change texts from before to after, in place.

    A text that another thread has changed in the meantime is kept.
    """

    for key in before.keys() | after.keys():
        if texts.get(key, _MISSING) != before.get(key, _MISSING):
            continue

        if key in after:
            texts[key] = after[key]
        else:
            texts.pop(key, None)
