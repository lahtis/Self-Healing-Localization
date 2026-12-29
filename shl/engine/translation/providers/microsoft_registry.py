"""
File: shl/engine/translation/providers/microsoft_registry.py
Author: Tuomas Lähteenmäki
Version: 0.4.0
License: MIT
Description:
    Runtime learning of unsupported Microsoft Translator language pairs to
    avoid wasteful network API calls.

    This module performs no HTTP calls. It only tracks which pairs
    Microsoft has rejected at runtime.
"""

from .pair_registry import PairRegistry


class MicrosoftRegistry(PairRegistry):
    """The language pairs that Microsoft Translator has refused."""

    service = "microsoft_translator"
