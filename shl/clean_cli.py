"""
File: shl/clean_cli.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Command line interface for "shl clean".

    Older versions of SHL named the language files in other ways, such
    as fi.json or lang_fi.json. SHL copies their texts to the new file
    (fin.json) and leaves the old one in the folder. This command finds
    the old files, and deletes them only with --delete.

    Commands:
        shl clean <folder>            Show the old files
        shl clean <folder> --delete   Delete those that are not needed
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shl.language_parser import LanguageParser
from shl.utils.language_file import locked_folder

_OLD_PREFIX = "lang_"


@dataclass(frozen=True)
class OldFile:
    """A language file with a name of an older version."""

    path: Path
    new_path: Path
    reason: str = ""
    """Why the file is still needed. Empty if it can be deleted."""


def find_old_files(folder: Path) -> list[OldFile]:
    """Find the language files that have an old name.

    An old file can be deleted when the new file has exactly the same
    text for every key of it.
    """
    parser = LanguageParser()
    found = []

    for path in sorted(folder.glob("*.json")):
        try:
            language = parser.get_text_id(path.stem.removeprefix(_OLD_PREFIX))
        except ValueError:
            continue  # Not a language file

        new_path = folder / f"{language}.json"

        if path.name == new_path.name:
            continue

        found.append(OldFile(path, new_path, _why_needed(path, new_path)))

    return found


def _why_needed(path: Path, new_path: Path) -> str:
    if path.is_symlink():
        return "it is a link"

    if not new_path.exists():
        return f"{new_path.name} does not exist"

    if path.samefile(new_path):
        return f"it is the same file as {new_path.name}"

    old, new = _read(path), _read(new_path)

    if old is None or new is None:
        return f"{(path if old is None else new_path).name} cannot be read"

    missing = sum(1 for key in old if key not in new)
    different = sum(1 for key in old if key in new and old[key] != new[key])
    reasons = [
        f"{what} {new_path.name}: {count}"
        for count, what in (
            (missing, "texts missing from"),
            (different, "texts different in"),
        )
        if count
    ]
    return ", ".join(reasons)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        texts = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    return texts if isinstance(texts, dict) else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="shl clean",
        description="Find the language files that older versions have left.",
    )
    parser.add_argument("folder", type=Path, help="Folder of the language files.")
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Delete the files whose texts are all in the new file.",
    )
    args = parser.parse_args(argv)

    if not args.folder.is_dir():
        print(f"error: {args.folder} is not a directory", file=sys.stderr)
        return 2

    failed = False

    # Other programs must not change the texts between reading and deleting.
    with locked_folder(args.folder):
        files = find_old_files(args.folder)

        for file in files:
            if file.reason:
                print(f"Kept     {file.path.name}, {file.reason}")
            elif not args.delete:
                print(f"Old      {file.path.name}, all texts are in {file.new_path.name}")
            else:
                try:
                    file.path.unlink()
                    print(f"Deleted  {file.path.name}")
                except OSError as error:
                    failed = True
                    print(f"error: {file.path.name}: {error}", file=sys.stderr)

    if not files:
        print("No old language files.")
    elif not args.delete and any(not file.reason for file in files):
        print("\nNothing was deleted. Use --delete to delete the old files.")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
