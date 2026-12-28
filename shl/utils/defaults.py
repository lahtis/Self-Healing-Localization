"""
File: shl/utils/defaults.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Library defaults, read from shl/data/defaults.json so that no
    language is fixed in the code.
"""

import json
from pathlib import Path


_DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "data" / "defaults.json"

_DEFAULTS = json.loads(_DEFAULTS_FILE.read_text(encoding="utf-8"))

# The base language when the application does not give one.
DEFAULT_LANGUAGE: str = _DEFAULTS["language"]

# Where GLFM keeps its data, when its own settings do not tell otherwise.
GLFM_PATHS: dict[str, str] = _DEFAULTS["glfm"]
