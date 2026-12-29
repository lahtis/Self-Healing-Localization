"""
File: shl/engine/translation/providers/yandex_registry.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description:
    Runtime learning of unsupported Yandex Cloud Translate language pairs to avoid wasteful
    network API calls.

    The languages are not listed here. Yandex itself knows which ones it
    has.

    This module performs no HTTP calls. It only tracks which pairs
    Yandex has rejected at runtime.
"""

from .pair_registry import PairRegistry


class YandexRegistry(PairRegistry):
    """The language pairs that Yandex Cloud Translate has refused."""

    service = "yandex"
