"""
File: shl/engine/translation/providers/__init__.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description: Central export manifest for the SHL translation providers
package. Exposes routing interfaces, provider adapters, caching
mechanics, and exception taxonomy under a unified public API
namespace.
"""

from .base import TranslationProvider
from .deepl import DeepLAdapter
from .googlev2 import GoogleV2Adapter
from .libretranslate import LibreTranslateAdapter
from .local_translator import LocalTranslatorAdapter
from .microsoft import MicrosoftTranslatorAdapter
from .mymemory import MyMemoryAdapter
from .papago import PapagoAdapter
from .yandex import YandexAdapter

__all__ = [
    "DeepLAdapter",
    "GoogleV2Adapter",
    "LibreTranslateAdapter",
    "LocalTranslatorAdapter",
    "MicrosoftTranslatorAdapter",
    "MyMemoryAdapter",
    "PapagoAdapter",
    "TranslationProvider",
    "YandexAdapter",
]
