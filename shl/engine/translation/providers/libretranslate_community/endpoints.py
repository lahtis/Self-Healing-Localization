"""
File: shl/engine/translation/providers/libretranslate_community/endpoints.py
Author: Tuomas Lähteenmäki
Version: 0.4.0
License: MIT
Description:
    Loads the LibreTranslate Community endpoint list.

    The endpoints are only in ~/.config/shl/libretranslate_endpoints.json.
    The code has no endpoints of its own. If the file does not exist, it is
    created with an empty list, so that the user has a file to edit:

        {
            "endpoints": [
                "https://libretranslate.example",
                "http://localhost:5000"
            ]
        }

    A server on this computer may use HTTP. Every other URL must be HTTPS
    and resolve to public IPs so it passes validation in
    shl/utils/safe_http.py.

    The path of the file is resolved at call time, not at import time.

    This module performs no HTTP calls. It only reads and writes a
    local file.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


# Name of the endpoint file in ~/.config/shl.
_USER_ENDPOINTS_FILENAME = "libretranslate_endpoints.json"


def _user_endpoints_path() -> Path:
    """Return the path to the endpoint file.

    Resolved on each call, so a change of the home directory after
    import is honoured.
    """
    return Path.home() / ".config" / "shl" / _USER_ENDPOINTS_FILENAME


def _create_user_file(path: Path) -> None:
    """Create the endpoint file with an empty list."""
    try:
        path.write_text('{\n    "endpoints": []\n}\n', encoding="utf-8")
        logger.info("Created %s", path)
    except OSError as exc:
        logger.debug("Could not create %s: %s", path, exc)


def load_endpoints() -> list[str]:
    """Return the endpoints of libretranslate_endpoints.json.

    The list is empty when the file has no endpoints or cannot be read.
    """
    path = _user_endpoints_path()

    if not path.exists():
        _create_user_file(path)
        return []

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Unable to read %s: %s", path, exc)
        return []

    endpoints = data.get("endpoints") if isinstance(data, dict) else None

    if not isinstance(endpoints, list):
        logger.warning("%s has no list named 'endpoints'.", path)
        return []

    return [
        url.strip().rstrip("/")
        for url in endpoints
        if isinstance(url, str) and url.strip()
    ]
