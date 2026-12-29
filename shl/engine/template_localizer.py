"""
File: template_localizer.py
Author: Tuomas Lähteenmäki
Version: 0.2.0
License: MIT
Description:
    Self-Healing Localizer for AI prompt templates.

    - Creates missing template language files automatically
    - Copies base language templates as fallback
    - Adds missing keys on the fly
    - Ensures template consistency across languages
    - Validates template keys and handles corruption gracefully
    - Uses atomic saves with temporary files
    - Supports dirty flag for batch saves
    - Caches loaded languages for performance
"""

import atexit
import json
import logging
import os
import shutil
import threading
from datetime import datetime
from typing import Any

from shl.config.settings import get_saved_language
from shl.json_file import write_json
from shl.utils.defaults import DEFAULT_LANGUAGE
from shl.utils.lang_utils import (
    base_language,
    normalize_full_tag,
)
from shl.utils.language_file import (
    file_state,
    locked_folder,
    merge_texts,
    take_changes,
)

logger = logging.getLogger(__name__)


class TemplateLocalizer:
    """Reads and writes the prompt templates of one language.

    The engine creates the localizers, so you seldom need to.

    Args:
        lang_code: Language of the templates. By default the saved setting,
            and then the language of the system.
        base_lang: Language that is used when a template is missing.
        folder: Folder of the prompt templates.
    """

    def __init__(
        self,
        lang_code: str | None = None,
        base_lang: str = DEFAULT_LANGUAGE,
        folder: str = "prompts",
    ):
        self.folder = folder
        self._dirty = False
        self._alive = True
        self._shutting_down = False

        # _lock protects the templates in memory and _save_lock the file, so
        # that reading does not wait for the disk. When both are needed,
        # _save_lock is always taken first.
        self._lock = threading.RLock()
        self._save_lock = threading.RLock()

        # Content of the file when it was last read or written. It tells
        # which templates have been changed here and which by others.
        self._known: dict[str, Any] = {}
        self._file_state: tuple[int, int, int] | None = None

        self._loaded_langs: dict[
            str,
            dict[str, Any],
        ] = {}

        lang_code = (
            lang_code
            or self._detect_language()
            or base_lang
        )

        self.lang_code = normalize_full_tag(lang_code)
        self.base_lang_tag = normalize_full_tag(base_lang)
        self.base_lang = base_language(self.base_lang_tag)

        os.makedirs(self.folder, exist_ok=True)

        self.lang_file = os.path.join(
            self.folder,
            f"{self.lang_code}.json",
        )
        self.base_file = os.path.join(
            self.folder,
            f"{self.base_lang_tag}.json",
        )

        self.templates = self._load_or_create()
        atexit.register(self._atexit_save)

    # ------------------------------------------------------------------
    # Detection and validation
    # ------------------------------------------------------------------

    def _detect_language(self) -> str | None:
        saved = get_saved_language()

        if saved:
            return saved

        value = os.environ.get("SHL_LANGUAGE")

        if value:
            return value.strip()

        value = os.environ.get("LANG", "")

        if value:
            value = value.split(".")[0]

            if "_" in value:
                parts = value.split("_")

                if len(parts) == 2:
                    return (
                        f"{parts[0].lower()}-"
                        f"{parts[1].upper()}"
                    )

            return value.lower()

        return None

    def _validate_key(self, key: str) -> str:
        if not isinstance(key, str):
            logger.warning(
                "Invalid template key type: %s",
                type(key),
            )
            return ""

        return key.strip()

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _invalidate_cache(self) -> None:
        with self._lock:
            self._loaded_langs.clear()

    # ------------------------------------------------------------------
    # JSON handling
    # ------------------------------------------------------------------

    def _load_json_safe(
        self,
        filepath: str,
    ) -> dict[str, Any] | None:
        if not os.path.exists(filepath):
            return None

        try:
            with open(
                filepath,
                "r",
                encoding="utf-8",
            ) as file:
                data = json.load(file)

            if not isinstance(data, dict):
                self._backup_corrupted_file(filepath)
                return None

            return data

        except (
            json.JSONDecodeError,
            UnicodeDecodeError,
            OSError,
        ) as error:
            logger.error(
                "Could not load JSON file %s: %s",
                filepath,
                error,
            )
            self._backup_corrupted_file(filepath)
            return None

        except Exception as error:
            logger.error(
                "Unexpected loading error for %s: %s",
                filepath,
                error,
            )
            return None

    def _backup_corrupted_file(
        self,
        filepath: str,
    ) -> None:
        try:
            if not os.path.exists(filepath):
                return

            timestamp = datetime.now().strftime(
                "%Y%m%d_%H%M%S"
            )

            shutil.copy2(
                filepath,
                f"{filepath}.{timestamp}.bak",
            )

        except OSError as error:
            logger.error(
                "Backup creation failed for %s: %s",
                filepath,
                error,
            )

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def _save_templates(
        self,
        templates: dict[str, Any],
        filepath: str | None = None,
    ) -> bool:
        filepath = filepath or self.lang_file
        try:
            write_json(filepath, templates)

            if not self._shutting_down:
                logger.debug(
                    "Saved %s templates to %s",
                    len(templates),
                    filepath,
                )

            return True

        except Exception as error:
            if not self._shutting_down:
                logger.error(
                    "Save failed for %s: %s",
                    filepath,
                    error,
                )

            return False

    def _save(self) -> bool:
        """Save the changes, and keep the changes of other programs."""
        with self._save_lock, locked_folder(self.folder):
            filepath = self.lang_file
            on_disk = self._load_json_safe(filepath)

            # Copied, because other threads may add templates during the write.
            with self._lock:
                templates = dict(self.templates)
                self._dirty = False

            merged = (
                templates if on_disk is None
                else merge_texts(self._known, templates, on_disk)
            )

            if not self._save_templates(merged, filepath):
                self._mark_dirty()
                return False

            with self._lock:
                take_changes(self.templates, templates, merged)

            self._known = merged
            self._file_state = file_state(filepath)
            return True

    def read_changes(self) -> None:
        """Read the templates that another program or the user has saved."""
        if file_state(self.lang_file) == self._file_state:
            return

        with self._save_lock:
            # Read first: a change during the read is then noticed later.
            self._file_state = file_state(self.lang_file)
            on_disk = self._load_json_safe(self.lang_file)

            if on_disk is None:
                return

            with self._lock:
                templates = dict(self.templates)
                merged = merge_texts(self._known, templates, on_disk)
                take_changes(self.templates, templates, merged)

            self._known = on_disk

    def _save_if_dirty(self) -> bool:
        # Wait for a save that is going on, because it may still fail.
        with self._save_lock:
            return self._save() if self._dirty else True

    def save(self) -> bool:
        """Save the changes now. Otherwise they are saved when the program ends."""
        return self._save()

    def _atexit_save(self) -> None:
        if not self._alive or not self._dirty:
            return
        self._shutting_down = True
        try:
            self._save()
        finally:
            self._shutting_down = False

    def close(self) -> bool:
        """Save the changes and stop using the file. Return False if saving failed."""
        if not self._alive:
            return True

        if not self._save_if_dirty():
            return False

        self._alive = False
        return True

    def __del__(self):
        self._alive = False

    # ------------------------------------------------------------------
    # Loading and migration
    # ------------------------------------------------------------------

    def _migrate_legacy_file(
        self,
        legacy_path: str,
        new_path: str,
    ) -> dict[str, Any] | None:
        if not os.path.exists(legacy_path):
            return None

        data = self._load_json_safe(legacy_path)

        if data is None:
            return None

        if self._save_templates(data, new_path):
            return data

        return None

    def _load_or_create(self) -> dict[str, Any]:
        # Another program may be creating the same file.
        with locked_folder(self.folder):
            self._file_state = file_state(self.lang_file)
            templates = self._read_or_create()
            self._known = dict(templates)
            return templates

    def _read_or_create(self) -> dict[str, Any]:
        if os.path.exists(self.lang_file):
            data = self._load_json_safe(self.lang_file)

            if data is not None:
                return data

        legacy_file = os.path.join(
            self.folder,
            f"lang_{self.lang_code}.json",
        )

        data = self._migrate_legacy_file(
            legacy_file,
            self.lang_file,
        )

        if data is not None:
            return data

        base_data: dict[str, Any] = {}

        if os.path.exists(self.base_file):
            data = self._load_json_safe(self.base_file)

            if data is not None:
                base_data = data

        self._save_templates(
            base_data,
            self.lang_file,
        )

        return base_data

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def ensure_key(
        self,
        key: str,
        default_value: str = "",
    ) -> str:
        """Return a template. A missing key is saved with the default."""
        key = self._validate_key(key)

        if not key:
            return default_value or ""

        value = (
            default_value
            if default_value is not None
            else ""
        )

        if key not in self.templates:
            self.read_changes()

        with self._lock:
            missing = key not in self.templates
            if missing:
                self.templates[key] = value
                self._mark_dirty()
                self._invalidate_cache()
            value = self.templates[key]

        if missing:
            self.save()

        return value or ""

    def get(
        self,
        key: str,
        default_value: str = "",
    ) -> str:
        """The same as ensure_key()."""
        return self.ensure_key(
            key,
            default_value,
        )

    def get_template(
        self,
        key: str,
        lang_code: str | None = None,
        fallback: bool = True,
    ) -> str | None:
        """Return a template without adding it, or None.

        With fallback the template of the base language is used when it is missing.
        """
        key = self._validate_key(key)

        if not key:
            return None

        language = normalize_full_tag(
            lang_code or self.lang_code
        )

        value = self._get_template_from_lang(
            key,
            language,
        )

        if value is not None:
            return value

        if (
            fallback
            and language != self.base_lang_tag
        ):
            return self._get_template_from_lang(
                key,
                self.base_lang_tag,
            )

        return None

    def _get_template_from_lang(
        self,
        key: str,
        lang_code: str,
    ) -> str | None:
        language = normalize_full_tag(lang_code)

        with self._lock:
            if language == self.lang_code:
                return self.templates.get(key)

            if language in self._loaded_langs:
                return self._loaded_langs[language].get(key)

            filepath = os.path.join(
                self.folder,
                f"{language}.json",
            )

            data = self._load_json_safe(filepath) or {}
            self._loaded_langs[language] = data

            return data.get(key)

    def set_template(
        self,
        key: str,
        value: str | None,
    ) -> str:
        """Change a template, save it and return it."""
        key = self._validate_key(key)

        if not key:
            return ""

        value = value if value is not None else ""

        with self._lock:
            self.templates[key] = value
            self._mark_dirty()
            self._invalidate_cache()
        self.save()

        return value

    def set_language(
        self,
        lang_code: str,
    ) -> bool:
        """Save the changes and read the templates of another language."""
        language = normalize_full_tag(lang_code)

        if language == self.lang_code:
            return True

        # Nothing may be added between the save and the change.
        with self._save_lock, self._lock:
            if not self.save():
                return False

            self.lang_code = language
            self.lang_file = os.path.join(
                self.folder,
                f"{language}.json",
            )

            self.templates = self._load_or_create()
            self._invalidate_cache()
            self._dirty = False

            return True

    def format_template(
        self,
        key: str,
        **kwargs: Any,
    ) -> str:
        """Return a template with the values filled in.

        If a value is missing, the template is returned as it is.
        """
        key = self._validate_key(key)

        if not key:
            return ""

        value = self.get_template(key)

        if value is None:
            return key

        try:
            return value.format(**kwargs) if kwargs else value

        except (KeyError, ValueError) as error:
            logger.warning(
                "Template formatting failed: %s",
                error,
            )
            return value

    # ------------------------------------------------------------------
    # Mapping API
    # ------------------------------------------------------------------

    def has_key(self, key: str) -> bool:
        """Return True when the active language has the key."""
        key = self._validate_key(key)
        return bool(key and key in self.templates)

    def keys(self):
        """Return the keys of the active language."""
        return list(self.templates.keys())

    def values(self):
        """Return the templates of the active language."""
        with self._lock:
            return [
                value if value is not None else ""
                for value in self.templates.values()
            ]

    def items(self):
        """Return the keys and templates of the active language as pairs."""
        with self._lock:
            return [
                (
                    key,
                    value if value is not None else "",
                )
                for key, value in self.templates.items()
            ]

    def __contains__(self, key: str) -> bool:
        return self.has_key(key)

    def __getitem__(self, key: str) -> str:
        return self.get(key)

    def __setitem__(
        self,
        key: str,
        value: str | None,
    ) -> None:
        self.set_template(key, value)

    def __len__(self) -> int:
        return len(self.templates)

    def __repr__(self) -> str:
        return (
            "TemplateLocalizer("
            f"lang='{self.lang_code}', "
            f"templates={len(self.templates)}"
            ")"
        )
