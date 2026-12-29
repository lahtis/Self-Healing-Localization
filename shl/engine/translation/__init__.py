"""
File: __init__.py — translation module initialization for SHL.
Author: Tuomas Lähteenmäki
Version: 0.2.13
License: MIT
Description: Central export manifest for the SHL translation subsystem.
             Exposes routing interfaces, provider adapters, caching mechanics,
             and exception taxonomy under a unified public API namespace.
"""

from shl._version import __version__

# Cache Management
from .cache import TranslationCache

# Exception Taxonomy
from .exceptions import (
    InvalidRequestError,
    LanguageNotSupportedError,
    NoServiceAnsweredError,
    NoServiceEnabledError,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    TranslationError,
)

# Metadata and Data Structures
from .metadata import TranslationRequest, TranslationResult
from .providers.deepl import DeepLAdapter
from .providers.googlev2 import GoogleV2Adapter
from .providers.libretranslate import (
    LibreTranslateAdapter,
    get_supported_languages,
)
from .providers.local_translator import LocalTranslatorAdapter
from .providers.microsoft import MicrosoftTranslatorAdapter

# Provider Adapters and Language Utilities
from .providers.mymemory import MyMemoryAdapter
from .providers.papago import PapagoAdapter
from .providers.yandex import YandexAdapter

# Core Routing Functions
from .router import (
    add_translation,
    clear_unavailable_cache,
    get_account_usage,
    get_best_provider,
    get_glossary,
    get_own_translation,
    get_provider_priority,
    get_unavailable_cache_stats,
    get_usage_stats,
    keep_word,
    remove_from_glossary,
    reset_usage,
    set_usage_limit,
    translate_text,
    translate_text_with_metadata,
)

__all__ = [
    "__version__",

    # Core Routing Functions
    "translate_text",
    "translate_text_with_metadata",
    "get_best_provider",
    "get_provider_priority",
    "get_supported_languages",
    "clear_unavailable_cache",
    "get_unavailable_cache_stats",
    "get_account_usage",
    "get_usage_stats",
    "reset_usage",
    "set_usage_limit",
    "add_translation",
    "get_glossary",
    "get_own_translation",
    "keep_word",
    "remove_from_glossary",

    # Cache Management
    "TranslationCache",

    # Metadata and Data Structures
    "TranslationRequest",
    "TranslationResult",

    # Provider Adapters
    "MyMemoryAdapter",
    "LibreTranslateAdapter",
    "DeepLAdapter",
    "GoogleV2Adapter",
    "PapagoAdapter",
    "MicrosoftTranslatorAdapter",
    "YandexAdapter",
    "LocalTranslatorAdapter",

    # Exception Taxonomy
    "TranslationError",
    "ServiceUnavailableError",
    "NoServiceAnsweredError",
    "NoServiceEnabledError",
    "RateLimitExceededError",
    "LanguageNotSupportedError",
    "ProviderAccessError",
    "InvalidRequestError",
]
