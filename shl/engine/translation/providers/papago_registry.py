"""
File: shl/engine/translation/providers/papago_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported Papago language pairs to avoid
    wasteful network API calls.

    This module performs no HTTP calls. It only tracks which pairs
    Papago has rejected at runtime.
"""

from .pair_registry import PairRegistry


class PapagoRegistry(PairRegistry):
    """The language pairs that Papago has refused."""

    service = "papago"
