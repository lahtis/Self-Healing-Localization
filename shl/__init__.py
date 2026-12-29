"""
(SHL) A lightweight, dependency-free Python library with a preloader manager.
"""

from shl._version import (
    __author__,
    __license__,
    __version__,
)

# Translation module
from shl.engine.translation import (
    DeepLAdapter,
    GoogleV2Adapter,
    InvalidRequestError,
    LanguageNotSupportedError,
    LibreTranslateAdapter,
    LocalTranslatorAdapter,
    MicrosoftTranslatorAdapter,
    # Provider Adapters
    MyMemoryAdapter,
    NoServiceAnsweredError,
    NoServiceEnabledError,
    PapagoAdapter,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    # Cache
    TranslationCache,
    # Exceptions
    TranslationError,
    # Metadata
    TranslationRequest,
    TranslationResult,
    YandexAdapter,
    # Helpers
    add_translation,
    clear_unavailable_cache,
    get_account_usage,
    get_best_provider,
    get_glossary,
    get_own_translation,
    get_supported_languages,
    get_unavailable_cache_stats,
    get_usage_stats,
    keep_word,
    remove_from_glossary,
    reset_usage,
    set_usage_limit,
    # Main functions
    translate_text,
)
from shl.language_validator import LanguageValidator
from shl.logging_config import (
    get_log_stats,
    get_logger,
    set_level,
    setup_logging,
)
from shl.utils.lang_utils import (
    base_language,
    get_parent,
    has_region,
    normalize_full_tag,
    parse_bcp47,
    split_tag,
)

from .manager import PreloaderEntry, PreloaderManager

__all__ = [
    # Version
    "__version__",
    "__author__",
    "__license__",
    # Logging
    "setup_logging",
    "get_logger",
    "set_level",
    "get_log_stats",
    # Preload
    "PreloaderManager", 
    "PreloaderEntry",    
    # Core
    "LanguageValidator",
    # Lang utils
    "parse_bcp47",
    "normalize_full_tag",
    "base_language",
    "has_region",
    "get_parent",
    "split_tag",
    # Translation - main functions
    "translate_text",
    "get_best_provider",
    "get_supported_languages",
    # Translation - cache
    "TranslationCache",
    # Translation - metadata
    "TranslationRequest",
    "TranslationResult",
    # Translation - helpers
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
    # Translation - providers
    "MyMemoryAdapter",
    "LibreTranslateAdapter",
    "DeepLAdapter",
    "GoogleV2Adapter",
    "PapagoAdapter",
    "MicrosoftTranslatorAdapter",
    "YandexAdapter",
    "LocalTranslatorAdapter",
    # Translation - exceptions
    "TranslationError",
    "RateLimitExceededError",
    "ServiceUnavailableError",
    "NoServiceAnsweredError",
    "NoServiceEnabledError",
    "LanguageNotSupportedError",
    "ProviderAccessError",
    "InvalidRequestError",
]
