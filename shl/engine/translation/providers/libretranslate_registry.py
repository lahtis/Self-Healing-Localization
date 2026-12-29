"""
File: shl/engine/translation/providers/libretranslate_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported LibreTranslate language pairs, to
    avoid wasteful network API calls.

    The languages are not listed here. The service itself knows which
    ones it has.

    This module performs no HTTP calls. It only tracks which pairs
    LibreTranslate has rejected at runtime.
"""

from .pair_registry import PairRegistry


class LibreTranslateRegistry(PairRegistry):
    """The language pairs that LibreTranslate has refused."""

    service = "libretranslate"
