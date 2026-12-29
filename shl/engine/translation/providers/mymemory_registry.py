"""
File: shl/engine/translation/providers/mymemory_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported MyMemory language pairs to avoid wasteful network API
    calls.

    This module performs no HTTP calls. It only tracks which pairs
    MyMemory has rejected at runtime.
"""

from .pair_registry import PairRegistry


class MyMemoryRegistry(PairRegistry):
    """The language pairs that MyMemory has refused."""

    service = "mymemory"
