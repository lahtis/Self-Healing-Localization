"""
File: shl/engine/translation/providers/google_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported Google Cloud Translation language pairs to avoid
    wasteful network API calls.

    This module performs no HTTP calls. It only tracks which pairs
    Google has rejected at runtime.
"""

from .pair_registry import PairRegistry


class GoogleRegistry(PairRegistry):
    """The language pairs that Google Cloud Translation has refused."""

    service = "google"
