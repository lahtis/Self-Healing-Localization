"""
File: shl/utils/user_folder.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Chooses where the language files of an installed program are saved, and
    remembers the language that the user has chosen for the program.

    A user cannot usually write to the folder of an installed program. The
    files are then copied to ~/.config/<program>/, and the new texts of a
    program update are added to the copies.
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from shl.json_file import write_json
from shl.language_parser import LanguageParser
from shl.utils.language_file import locked_folder

logger = logging.getLogger(__name__)

# In ~/.config/<app_name>. The program may have other files there.
LANGUAGE_FILE = "shl-language.json"


def get_writable_folder(
    folder: str,
    app_name: str,
    name: str,
    base_lang: str,
) -> str:
    """Return the folder, or the one of the user if it cannot be written.

    Args:
        folder: Folder in the program.
        app_name: Name of the program in ~/.config.
        name: Name of the folder in ~/.config/<app_name>.
        base_lang: Language of the texts in the code.
    """
    user_folder = _get_user_folder(app_name)
    source = Path(folder)

    if _is_writable(source):
        return folder

    target = user_folder / name
    target.mkdir(parents=True, exist_ok=True)

    with locked_folder(str(target)):
        _copy_new_texts(source, target, base_lang)

    return str(target)


def _get_user_folder(app_name: str) -> Path:
    if not app_name.strip(" .") or Path(app_name).name != app_name:
        raise ValueError(f"The name of the program cannot be a folder: {app_name!r}")

    return Path.home() / ".config" / app_name


def read_language(app_name: str) -> str | None:
    """Return the language that the user has chosen for the program."""
    language = _read(_get_user_folder(app_name) / LANGUAGE_FILE).get("language")
    return language if isinstance(language, str) else None


def save_language(app_name: str, language: str) -> None:
    """Save the language that the user has chosen for the program."""
    file = _get_user_folder(app_name) / LANGUAGE_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    write_json(file, {"language": language})


def _is_writable(folder: Path) -> bool:
    """Return True if the folder can be written, or created."""
    for path in (folder, *folder.absolute().parents):
        if path.exists():
            # os.access() says yes for every folder on Windows. The tempfile
            # module tries again and again there if the permission is missing.
            probe = path / f".shl-{uuid.uuid4().hex}.tmp"
            try:
                probe.touch(exist_ok=False)
                probe.unlink()
            except OSError:
                return False
            return True

    return False


def _copy_new_texts(source: Path, target: Path, base_lang: str) -> None:
    """Copy the texts that the user does not have.

    The texts of the user are kept, except those that are still in the
    language of the code: the program may now have a translation for them.
    The base language itself always comes from the program.
    """
    parser = LanguageParser()
    base_id = parser.get_text_id(base_lang)
    files: dict[str, dict[str, Any]] = {}

    for path in sorted(source.glob("*.json")):
        try:
            language = parser.get_text_id(path.stem)
        except ValueError:
            language = path.stem

        # An older name, such as fi.json, does not replace the new one.
        for key, text in _read(path).items():
            texts = files.setdefault(language, {})
            if key not in texts or path.stem == language:
                texts[key] = text

    base_file = target / f"{base_id}.json"
    old_base = _read(base_file)
    new_base = files.get(base_id, {})

    for language, texts in files.items():
        file = target / f"{language}.json"
        own = _read(file)

        if language == base_id:
            merged = {**own, **texts}
        else:
            merged = {
                **texts,
                **{
                    key: text
                    for key, text in own.items()
                    if key not in texts
                    or text and text not in (old_base.get(key), new_base.get(key))
                },
            }

        if merged != own or not file.exists():
            write_json(file, merged)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}

    try:
        texts = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        logger.warning("%s cannot be read: %s", path, error)
        return {}

    return texts if isinstance(texts, dict) else {}
