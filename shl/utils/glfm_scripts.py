"""
File: shl/utils/glfm_scripts.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Script of a language in a region, such as "zh" in "TW".

    The language database has only the default script of each language.
    GLFM has the scripts of the other regions in its CLDR data, which is
    read directly from the GLFM data directory. Nothing is copied or
    changed there.
"""

import json
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from shl.utils.defaults import GLFM_PATHS
from shl.utils.env_loader import get_env_value
from shl.utils.glfm_load_database import load_language_data

logger = logging.getLogger(__name__)


def _user_dir(variable: str, default: str) -> Path:
    """Return an XDG base directory, such as ~/.cache."""
    return Path(os.environ.get(variable) or Path.home() / default)


@lru_cache(maxsize=None)
def _read_glfm_paths(config_file: Path) -> Dict[str, Any]:
    """Return the [paths] settings of the GLFM configuration file."""
    if not config_file.is_file():
        return {}

    try:
        import tomllib

        with config_file.open("rb") as file:
            paths = tomllib.load(file).get("paths", {})
    except (ImportError, OSError, ValueError) as error:
        logger.warning(
            "Cannot read the GLFM configuration %s: %s", config_file, error
        )
        return {}

    return paths if isinstance(paths, dict) else {}


def get_glfm_data_dir() -> Path:
    """
    Return the data directory of GLFM, found by the rules of GLFM itself.

    GLFM_DATA_DIR and GLFM_CACHE_DIR go before the GLFM configuration
    file, and that goes before the default directory.
    """
    config_file = Path(
        get_env_value("GLFM_CONFIG")
        or _user_dir("XDG_CONFIG_HOME", ".config") / GLFM_PATHS["config_file"]
    )
    paths = {**GLFM_PATHS, **_read_glfm_paths(config_file.expanduser())}

    data_dir = get_env_value("GLFM_DATA_DIR") or paths.get("data_dir")
    if data_dir:
        return Path(data_dir).expanduser()

    cache_dir = (
        get_env_value("GLFM_CACHE_DIR")
        or paths.get("cache_dir")
        or _user_dir("XDG_CACHE_HOME", ".cache") / paths["cache_dir_name"]
    )

    return Path(cache_dir).expanduser() / paths["data_subdir"]


@lru_cache(maxsize=None)
def _load_likely_subtags(path: Path) -> Optional[Dict[str, str]]:
    """Return the CLDR likely subtags of GLFM, None if not available."""
    try:
        data = load_language_data(path)
        return {
            str(tag).lower(): str(full_tag)
            for tag, full_tag in data["supplemental"]["likelySubtags"].items()
        }
    except FileNotFoundError:
        logger.warning(
            "GLFM has no CLDR data in %s. The script of a region is not "
            "known, so it must be in the language code.",
            path,
        )
    except (OSError, EOFError, json.JSONDecodeError, ValueError,
            KeyError, TypeError, AttributeError) as error:
        logger.warning("Cannot read the CLDR data of GLFM %s: %s", path, error)

    return None


def get_region_script(
    language_codes: Iterable[str],
    region: str,
    default_script: Optional[str],
) -> Optional[str]:
    """
    Return the script that a language has in a region.

    Args:
        language_codes: Codes of the language, such as "zh" and "zho"
        region: Region subtag, such as "TW"
        default_script: Script of the language in GLFM. CLDR lists only
                        the regions that have another script.

    Returns:
        Script subtag, such as "Hant", or None if GLFM has no CLDR data.
    """
    subtags = _load_likely_subtags(
        get_glfm_data_dir() / GLFM_PATHS["likely_subtags_file"]
    )

    if subtags is None:
        return None

    for code in language_codes:
        parts = subtags.get(f"{code}-{region}".lower(), "").split("-")

        if len(parts) == 3:
            return parts[1]

    return default_script
