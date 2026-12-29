"""
File: localizer.py
Author: Tuomas Lähteenmäki
Version: 0.2.3
License: MIT
Description:
    Self-Healing Localizer for UI text.
    SETTINGS.language now overrides OS locale and GLFM completely.

    Locale file names use the canonical ISO 639-3 identity
    (e.g. "fin", "eng", "zho") so that the same file is used
    regardless of whether the caller provides ISO 639-1,
    ISO 639-3, or BCP-47 input. Another script than the default
    one of the language has its own file (e.g. "zho-Hant").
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
from shl.language_parser import LanguageParser
from shl.utils.defaults import DEFAULT_LANGUAGE
from shl.utils.lang_utils import (
    normalize_full_tag,
)
from shl.utils.language_file import (
    file_state,
    locked_folder,
    merge_texts,
    take_changes,
)

logger = logging.getLogger(__name__)


class Localizer:
    """Reads and writes the texts of one language. It does not translate.

    The engine creates the localizers, so you seldom need to.

    Args:
        lang_code: Language of the texts. By default the saved setting, and
            then the language of the system.
        base_lang: Language that is used when a text is missing.
        folder: Folder of the language files.
    """

    def __init__(
        self,
        lang_code: str | None = None,
        base_lang: str = DEFAULT_LANGUAGE,
        folder: str = "locales",
    ):
        self.folder = folder
        self._dirty = False
        self._alive = True
        self._shutting_down = False

        # _lock protects the texts in memory and _save_lock the file, so
        # that reading does not wait for the disk. When both are needed,
        # _save_lock is always taken first.
        self._lock = threading.RLock()
        self._save_lock = threading.RLock()

        # Content of the file when it was last read or written. It tells
        # which texts have been changed here and which by others.
        self._known: dict[str, Any] = {}
        self._file_state: tuple[int, int, int] | None = None

        # SETTINGS overrides everything
        if lang_code is None:
            lang_code = self._detect_language()

        if not lang_code or not lang_code.strip():
            lang_code = base_lang

        self._parser = LanguageParser()

        # Canonical ISO 639-3 identity, with the script when it is not
        # the default one of the language (zho-Hant)
        self.lang_code = self._parser.get_text_id(lang_code)      # fin
        self.base_lang = self._parser.get_text_id(base_lang)      # eng

        # File names use ISO 639-3
        self.lang_tag = self.lang_code                          # fin
        self.base_lang_tag = self.base_lang                     # eng

        self._loaded_langs: dict[str, dict[str, Any]] = {}

        os.makedirs(self.folder, exist_ok=True)

        self.lang_file = os.path.join(
            self.folder, f"{self.lang_tag}.json"
        )   # fin.json
        self.base_file = os.path.join(
            self.folder, f"{self.base_lang_tag}.json"
        )   # eng.json

        self.texts = self._load_or_create(lang_code)

        atexit.register(self._atexit_save)

        logger.debug(
            "Localizer initialized: lang=%s, base=%s, "
            "lang_tag=%s, base_tag=%s, keys=%s",
            self.lang_code,
            self.base_lang,
            self.lang_tag,
            self.base_lang_tag,
            len(self.texts),
        )

    # ------------------------------------------------------------------
    # Language detection (SETTINGS overrides locale)
    # ------------------------------------------------------------------

    def _detect_language(self) -> str | None:
        """Detect the language from the saved settings or the environment.

        Priority (highest first):
            1. The saved settings, see shl.config.settings
            2. SHL_LANGUAGE environment variable
            3. LANG environment variable (locale)
            4. None (caller falls back to base_lang)
        """
        # 1. Saved settings
        value = get_saved_language()
        if value:
            logger.debug("Language from the settings: %s", value)
            return value

        # 2. SHL_LANGUAGE environment variable
        value = os.environ.get("SHL_LANGUAGE")
        if value and value.strip():
            logger.debug("Language from SHL_LANGUAGE: %s", value)
            return str(value).strip()

        # 3. LANG environment variable (locale)
        raw = os.environ.get("LANG", "")
        if raw:
            language = raw.split(".")[0]
            if language in ("C", "POSIX"):
                # Untranslated system locale, common in containers.
                return None
            if "_" in language:
                parts = language.split("_")
                if len(parts) == 2:
                    detected = f"{parts[0].lower()}-{parts[1].upper()}"
                    logger.debug("Language from locale: %s", detected)
                    return detected
            detected = language.lower()
            logger.debug("Language from locale: %s", detected)
            return detected

        # 4. None – caller falls back to base_lang
        return None

    # ------------------------------------------------------------------
    # Validation and cache
    # ------------------------------------------------------------------

    def _validate_key(self, key: str) -> str:
        if not isinstance(key, str):
            logger.warning("Invalid key type: %s", type(key))
            return ""

        normalized_key = key.strip()
        return normalized_key

    def _invalidate_cache(self) -> None:
        with self._lock:
            if self._loaded_langs:
                self._loaded_langs.clear()
                if not self._shutting_down:
                    logger.debug("Loaded language cache cleared")

    # ------------------------------------------------------------------
    # JSON loading
    # ------------------------------------------------------------------

    def _load_json_safe(self, filepath: str) -> dict[str, Any] | None:
        if not os.path.exists(filepath):
            return None

        try:
            with open(filepath, "r", encoding="utf-8") as file:
                data = json.load(file)

            if not isinstance(data, dict):
                logger.error("JSON file is not a dictionary: %s", filepath)
                self._backup_corrupted_file(filepath)
                return None

            return data

        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            logger.error("Corrupted JSON file: %s - %s", filepath, error)
            self._backup_corrupted_file(filepath)
            return None

        except Exception as error:
            logger.error("Unexpected error loading file: %s - %s", filepath, error)
            return None

    def _backup_corrupted_file(self, filepath: str) -> None:
        try:
            if not os.path.exists(filepath):
                return

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = f"{filepath}.{timestamp}.bak"
            shutil.copy2(filepath, backup_path)

            logger.info("Backup created: %s", backup_path)

        except Exception as error:
            logger.error("Backup creation failed for %s: %s", filepath, error)

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def _save_texts(self, texts: dict[str, Any], filepath: str | None = None) -> bool:
        if filepath is None:
            filepath = self.lang_file

        try:
            write_json(filepath, texts)

            if not self._shutting_down:
                logger.debug("Saved %s keys to %s", len(texts), filepath)

            return True

        except Exception as error:
            logger.error("Save failed for %s: %s", filepath, error)
            return False

    def _save(self) -> bool:
        """Save the changes, and keep the changes of other programs."""
        with self._save_lock, locked_folder(self.folder):
            filepath = self.lang_file
            on_disk = self._load_json_safe(filepath)

            # Copied, because other threads may add texts during the write.
            with self._lock:
                texts = dict(self.texts)
                self._dirty = False

            merged = (
                texts if on_disk is None
                else merge_texts(self._known, texts, on_disk)
            )

            if not self._save_texts(merged, filepath):
                self._mark_dirty()
                return False

            with self._lock:
                take_changes(self.texts, texts, merged)

            self._known = merged
            self._file_state = file_state(filepath)
            return True

    def read_changes(self) -> None:
        """Read the texts that another program or the user has saved."""
        if file_state(self.lang_file) == self._file_state:
            return

        with self._save_lock:
            # Read first: a change during the read is then noticed later.
            self._file_state = file_state(self.lang_file)
            on_disk = self._load_json_safe(self.lang_file)

            if on_disk is None:
                return

            with self._lock:
                texts = dict(self.texts)
                merged = merge_texts(self._known, texts, on_disk)
                take_changes(self.texts, texts, merged)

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

    def _mark_dirty(self) -> None:
        self._dirty = True

    # ------------------------------------------------------------------
    # Migration and creation
    # ------------------------------------------------------------------

    def _migrate_legacy_file(self, legacy_path: str, new_path: str) -> dict[str, Any] | None:
        if not os.path.exists(legacy_path):
            return None
        legacy_texts = self._load_json_safe(legacy_path)
        if legacy_texts is None:
            return None
        if self._save_texts(legacy_texts, new_path):
            logger.info("Migrated %s keys from '%s' to '%s'", len(legacy_texts), legacy_path, new_path)
            return legacy_texts
        return None

    def _legacy_files(self, lang_code: str) -> list[str]:
        """Return file paths older SHL versions used for a language.

        Files were named after the requested tag (fi-fi.json) or the ISO
        639-1 code (fi.json), and before that with a prefix (lang_fi.json).
        The letter case of the name does not matter.
        """
        canonical = self._parser.get_text_id(lang_code)
        names = [normalize_full_tag(lang_code)]
        iso639_1 = self._parser.get_iso639_1(lang_code)

        if iso639_1 and self._parser.has_other_script(lang_code):
            # Older files without the script are in the default script.
            script = self._parser.get_script(lang_code) or ""
            iso639_1 = f"{iso639_1}-{script.lower()}"

        if iso639_1 and iso639_1 not in names:
            names.append(iso639_1)

        if iso639_1 and self._parser.is_default_variant(lang_code):
            region = self._parser.get_default_region(lang_code)
            full_name = f"{iso639_1}-{region}".lower()

            if region and full_name not in names:
                names.append(full_name)

        names = [name for name in names if name != canonical]
        names += [f"lang_{name}" for name in (*names, canonical)]

        files: dict[str, list[str]] = {}

        for file in sorted(os.listdir(self.folder)):
            files.setdefault(file.lower(), []).append(file)

        return [
            os.path.join(self.folder, file)
            for name in names
            for file in files.get(f"{name}.json".lower(), [])
            if file != os.path.basename(self.lang_file)
        ]

    def _load_or_create(self, lang_code: str) -> dict[str, Any]:
        # Another program may be creating the same file.
        with locked_folder(self.folder):
            self._file_state = file_state(self.lang_file)
            texts = self._read_or_create(lang_code)
            self._known = dict(texts)
            return texts

    def _read_or_create(self, lang_code: str) -> dict[str, Any]:
        if os.path.exists(self.lang_file):
            texts = self._load_json_safe(self.lang_file)
            if texts is not None:
                logger.debug(
                    "Loaded %s keys from file: %s",
                    len(texts),
                    self.lang_file,
                )
                return texts

        for legacy_file in self._legacy_files(lang_code):
            legacy_texts = self._migrate_legacy_file(
                legacy_file, self.lang_file
            )
            if legacy_texts is not None:
                return legacy_texts

        # Do not copy base_file → lang_file.
        # Create an empty file so engine.ui_text() can translate
        # base_lang → lang_code.
        self._save_texts({}, self.lang_file)
        return {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def L(self, key: str, default: str = "") -> str:
        """Return the text of a key. A missing key is saved with the default."""
        validated_key = self._validate_key(key)
        if not validated_key:
            return default or ""

        if validated_key not in self.texts:
            self.read_changes()

        with self._lock:
            missing = validated_key not in self.texts
            if missing:
                self.texts[validated_key] = default if default is not None else ""
                self._mark_dirty()
                self._invalidate_cache()
            value = self.texts[validated_key]

        if missing:
            self.save()

        return value or ""

    def get(self, key: str, default: str = "") -> str:
        """The same as L()."""
        return self.L(key, default)

    def get_text(self, key: str, lang_code: str | None = None, fallback: bool = True) -> str | None:
        """Return a text without adding it, or None.

        With fallback the text of the base language is used when it is missing.
        """
        validated_key = self._validate_key(key)
        if not validated_key:
            return None

        target_lang = self._parser.get_text_id(
            lang_code or self.lang_code
        )
        text = self._get_text_from_lang(validated_key, target_lang)

        if text is not None:
            return text

        if fallback and target_lang != self.base_lang:
            return self._get_text_from_lang(
                validated_key, self.base_lang
            )

        return None

    def _get_text_from_lang(self, key: str, lang_code: str) -> str | None:
        with self._lock:
            try:
                normalized_lang = self._parser.get_text_id(lang_code)

                if normalized_lang == self.lang_code:
                    return self.texts.get(key)

                if normalized_lang in self._loaded_langs:
                    return self._loaded_langs[normalized_lang].get(key)

                lang_file = os.path.join(
                    self.folder, f"{normalized_lang}.json"
                )

                existing = filter(
                    os.path.exists,
                    [lang_file, *self._legacy_files(lang_code)],
                )
                found_file = next(existing, None)

                if found_file is None:
                    self._loaded_langs[normalized_lang] = {}
                    return None

                texts = self._load_json_safe(found_file)
                if texts is None:
                    self._loaded_langs[normalized_lang] = {}
                    return None

                self._loaded_langs[normalized_lang] = texts
                return texts.get(key)

            except Exception as error:
                if not self._shutting_down:
                    logger.error(
                        "Error fetching key '%s' from language '%s': %s",
                        key,
                        lang_code,
                        error,
                    )
                return None

    def has_texts(self, lang_code: str | None = None) -> bool:
        """Return True when a language has at least one non-empty text."""
        language = self._parser.get_text_id(lang_code or self.lang_code)

        with self._lock:
            if language == self.lang_code:
                return any(self.texts.values())

            # Any lookup loads the language file into the cache.
            self._get_text_from_lang("", language)
            return any(self._loaded_langs.get(language, {}).values())

    def set_text(self, key: str, value: str | None) -> bool:
        """Change a text and save it. Return False if saving failed."""
        validated_key = self._validate_key(key)
        if not validated_key:
            return False

        normalized_value = value if value is not None else ""
        with self._lock:
            self.texts[validated_key] = normalized_value
            self._mark_dirty()
            self._invalidate_cache()

        saved = self.save()
        logger.debug("Set: '%s' = '%s'", validated_key, normalized_value)
        return saved

    def set_language(self, lang_code: str) -> bool:
        """Save the changes and read the texts of another language."""
        new_lang = self._parser.get_text_id(lang_code)
        if new_lang == self.lang_code:
            return True

        # Nothing may be added between the save and the change.
        with self._save_lock, self._lock:
            if not self.save():
                return False

            self.lang_code = new_lang
            self.lang_tag = new_lang
            self.lang_file = os.path.join(
                self.folder, f"{self.lang_tag}.json"
            )
            self.texts = self._load_or_create(lang_code)
            self._invalidate_cache()
            self._dirty = False

            return True

    # ------------------------------------------------------------------
    # Mapping API
    # ------------------------------------------------------------------

    def has_key(self, key: str) -> bool:
        """Return True when the active language has the key."""
        validated_key = self._validate_key(key)
        return bool(validated_key and validated_key in self.texts)

    def keys(self):
        """Return the keys of the active language."""
        return list(self.texts.keys())

    def values(self):
        """Return the texts of the active language."""
        with self._lock:
            return [value if value is not None else "" for value in self.texts.values()]

    def items(self):
        """Return the keys and texts of the active language as pairs."""
        with self._lock:
            return [(key, value if value is not None else "") for key, value in self.texts.items()]

    def __contains__(self, key: str) -> bool:
        return self.has_key(key)

    def __getitem__(self, key: str) -> str:
        return self.L(key)

    def __setitem__(self, key: str, value: str | None) -> None:
        self.set_text(key, value)

    def __len__(self) -> int:
        return len(self.texts)

    def __repr__(self) -> str:
        return f"Localizer(lang='{self.lang_code}', keys={len(self.texts)})"
