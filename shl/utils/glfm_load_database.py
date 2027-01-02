"""
File: glfm_load_database.py
Author: Tuomas Lähteenmäki
Version: 0.2.0
License: MIT
Description:
    Load GLFM (Global Language Family Mapper) database from JSON or
    gzipped JSON.

    Uses only Python standard library.

    Supported databases:
    - GLFM Lite: languages_top20.json.gz. The user's own file is used if
      GLFM has downloaded or built one, and otherwise the one that comes
      with SHL.
    - The research dataset of the user, if it is chosen in shl-config.json.
    - Custom databases: .json or .json.gz files
"""

import gzip
import json
import logging
import os
import zlib
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# glfm_load_database.py is located in shl/utils.
# The database itself is located in shl/data.
DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
)

# The datasets of GLFM and their files. The research dataset also has the
# languages that are extinct, historical or not written.
DATASETS: dict[str, str] = json.loads(
    (DATA_DIR / "glfm_datasets.json").read_text(encoding="utf-8")
)

# The dataset that comes with SHL
CONSUMER = "consumer"

LITE_DB_PATH = DATA_DIR / DATASETS[CONSUMER]


# The fields of a language that SHL reads. Data without them was made by an
# older or a newer GLFM that SHL does not know.
REQUIRED_FIELDS = frozenset(
    {
        "alphabet_locale",
        "alphabets",
        "bcp47",
        "date_locale",
        "default_region",
        "default_script",
        "fallback",
        "family",
        "glottocode",
        "glottolog",
        "iso639_1",
        "iso639_3",
        "iso639_5",
        "name",
        "native_name",
        "plural_locale",
        "plural_rules",
        "punctuation",
        "punctuation_locale",
        "region_formats",
        "region_language",
        "related_languages",
        "script_properties",
        "text_direction",
        "written_scripts",
    }
)

# The database in use when none is given. It is chosen once, so that all
# parts of SHL have the same languages.
_default_path: Path | None = None

# Cache by key so different databases do not get mixed up.
# This matters for the custom databases used in tests.
_glfm_cache: dict[
    str,
    dict[str, Any],
] = {}


def _cache_key(db_path: Path) -> str:
    """Return a stable cache key for a database path."""
    try:
        return str(db_path.resolve())
    except OSError:
        return str(db_path.absolute())


def _is_gzip_file(db_path: Path) -> bool:
    """
    Detect gzip format from file header.

    Gzip magic bytes are:
        0x1f 0x8b
    """
    with open(db_path, "rb") as file:
        header = file.read(2)

    return header == b"\x1f\x8b"


def _load_json_file(
    db_path: Path,
) -> dict[str, Any]:
    """Load an ordinary uncompressed JSON file."""
    with open(
        db_path,
        "r",
        encoding="utf-8",
    ) as file:
        data: dict[str, Any] = json.load(file)

    return data


def _load_gzip_json_file(
    db_path: Path,
) -> dict[str, Any]:
    """Load a gzip-compressed JSON file."""
    with gzip.open(
        db_path,
        "rt",
        encoding="utf-8",
    ) as file:
        data: dict[str, Any] = json.load(file)

    return data


def get_user_db_path(dataset: str = CONSUMER) -> Path:
    """Return the file where GLFM saves a dataset of the user.

    The folder is chosen in the same way as in GLFM. The file does not have
    to exist.
    """
    folder = os.environ.get("GLFM_OUTPUT_DIR")

    if folder:
        return Path(folder).expanduser() / DATASETS[dataset]

    data_home = os.environ.get("XDG_DATA_HOME")
    root = Path(data_home) if data_home else Path.home() / ".local" / "share"

    return root / "glfm" / DATASETS[dataset]


def _find_problem(data: dict[str, Any]) -> str | None:
    """Tell why SHL cannot use the data of the user, or return None."""
    if not data:
        return "it has no languages"

    for language, info in data.items():
        if not isinstance(info, dict):
            return f"'{language}' is not a language"

        missing = REQUIRED_FIELDS - info.keys()

        if missing:
            return f"'{language}' does not have {', '.join(sorted(missing))}"

    return None


def _can_use(path: Path) -> bool:
    """Return True if SHL can use the data of the user in a file."""
    try:
        problem = _find_problem(load_language_data(path))
    except (OSError, EOFError, ValueError, zlib.error) as error:
        problem = str(error)

    if problem is None:
        return True

    _glfm_cache.pop(_cache_key(path), None)
    logger.warning(
        "The GLFM data of the user is not used: %s: %s",
        path,
        problem,
    )

    return False


def _choose_default() -> Path:
    """Return the database of the user if SHL can use it, or the one of SHL.

    The user chooses the dataset in shl-config.json. If it cannot be used,
    the consumer dataset is used.
    """
    # The settings are not ready yet when this module is imported.
    from shl.config.config import get_config_value

    chosen = get_config_value("glfm.dataset") or CONSUMER

    for dataset in dict.fromkeys((chosen, CONSUMER)):
        path = get_user_db_path(dataset)

        if path.is_file():
            if _can_use(path):
                return path
        elif dataset != CONSUMER:
            logger.warning(
                "The GLFM dataset '%s' is chosen in the settings, but %s does "
                "not exist. Get it with: glfm download --install --tier %s",
                dataset,
                path,
                dataset,
            )

    return LITE_DB_PATH


def get_default_db_path() -> Path:
    """Return the database that is used when none is given."""
    global _default_path

    if _default_path is None:
        _default_path = _choose_default()

    return _default_path


def load_language_data(
    db_path: Path | None = None,
) -> dict[str, Any]:
    """
    Load GLFM language data from JSON or gzip JSON.

    The database is cached by its resolved path.

    Args:
        db_path:
            Path to an ordinary JSON file or gzip JSON file.
            If omitted, the database of the user is used, or the one
            that comes with SHL.

    Returns:
        Dictionary containing language data.

    Raises:
        FileNotFoundError:
            If the database does not exist.

        json.JSONDecodeError:
            If the file contains invalid JSON.

        ValueError:
            If the JSON root is not a dictionary.
    """
    if db_path is None:
        db_path = get_default_db_path()

    db_path = Path(db_path)

    if not db_path.exists():
        raise FileNotFoundError(
            f"GLFM language database not found: {db_path}"
        )

    key = _cache_key(db_path)

    if key in _glfm_cache:
        return _glfm_cache[key]

    try:
        if _is_gzip_file(db_path):
            data = _load_gzip_json_file(db_path)
        else:
            data = _load_json_file(db_path)

        if not isinstance(data, dict):
            raise ValueError(
                "Expected dictionary, "
                f"got {type(data).__name__}"
            )

        _glfm_cache[key] = data

        logger.info(
            "GLFM database loaded: %s languages from %s",
            len(data),
            db_path,
        )

        return data

    except gzip.BadGzipFile as error:
        logger.error(
            "Invalid gzip file: %s - %s",
            db_path,
            error,
        )
        raise

    except json.JSONDecodeError as error:
        logger.error(
            "Invalid JSON in database: %s - %s",
            db_path,
            error,
        )
        raise

    except OSError as error:
        logger.error(
            "Could not read GLFM database: %s - %s",
            db_path,
            error,
        )
        raise

    except Exception as error:
        logger.error(
            "Failed to load GLFM database: %s",
            error,
        )
        raise


def get_glfm_data(
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """
    Get cached GLFM data.

    If db_path is omitted, returns the first cached database.
    """
    if db_path is not None:
        key = _cache_key(Path(db_path))
        return _glfm_cache.get(key)

    if not _glfm_cache:
        return None

    return next(iter(_glfm_cache.values()))


def clear_glfm_cache(
    db_path: Path | None = None,
) -> None:
    """
    Clear GLFM cache.

    If db_path is provided, only that database is removed.
    Otherwise, all cached databases are removed, and the default database
    is chosen again.
    """
    global _default_path

    if db_path is not None:
        key = _cache_key(Path(db_path))
        _glfm_cache.pop(key, None)

        logger.debug(
            "GLFM cache cleared for: %s",
            db_path,
        )

        return

    _glfm_cache.clear()
    _default_path = None
    logger.debug("All GLFM cache entries cleared")


def get_language_count(
    db_path: Path | None = None,
) -> int:
    """
    Get number of languages in the cache.

    Returns 0 if the requested database is not loaded.
    """
    data = get_glfm_data(db_path)

    if data:
        return len(data)

    return 0


def find_language(
    lang_code: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """
    Find a language by ISO 639-1, ISO 639-3, or BCP-47 tag.

    Uses cached data if available, otherwise loads the default database.
    """
    if not lang_code:
        return None

    data = load_language_data(db_path)

    from shl.utils.lang_utils import (
        base_language,
        normalize_full_tag,
    )

    base = base_language(lang_code)

    # Try ISO 639-1.
    for lang_id, info in data.items():
        if not isinstance(info, dict):
            continue

        iso1 = info.get(
            "iso639_1",
            "",
        )

        if (
            isinstance(iso1, str)
            and iso1.lower() == base.lower()
        ):
            return info

    # Try direct lookup by base code.
    if base in data:
        value = data[base]

        if isinstance(value, dict):
            return value

    # Try normalized full BCP-47 tag.
    full = normalize_full_tag(lang_code)

    if full in data:
        value = data[full]

        if isinstance(value, dict):
            return value

    # Try case-insensitive direct lookup.
    for lang_id, info in data.items():
        if (
            isinstance(lang_id, str)
            and lang_id.lower() == full.lower()
            and isinstance(info, dict)
        ):
            return info

    return None


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
    )

    print("=== GLFM Load Test ===")
    print()

    try:
        data = load_language_data()

        print(
            f"Loaded {len(data)} languages"
        )

        print()
        print("Testing find_language():")

        # Language codes to look up are given on the command line.
        test_codes = sys.argv[1:]

        for code in test_codes:
            info = find_language(code)

            if info:
                name = info.get(
                    "name",
                    "unknown",
                )

                iso1 = info.get(
                    "iso639_1",
                    "",
                )

                print(
                    f"  {code}: {name} "
                    f"(ISO: {iso1 or 'N/A'})"
                )

            else:
                print(
                    f"  {code}: NOT FOUND"
                )

        print()
        print(
            "Cache loaded: "
            f"{get_glfm_data() is not None}"
        )

        print(
            "Language count: "
            f"{get_language_count()}"
        )

    except FileNotFoundError as error:
        print(error)
        sys.exit(1)

    except Exception as error:
        print(f"Error: {error}")
        sys.exit(1)
