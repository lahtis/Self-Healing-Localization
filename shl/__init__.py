"""
(SHL) A lightweight, dependency-free Python library with a preloader manager.
"""

from .manager import PreloaderManager, PreloaderEntry

from shl._version import (
    __version__,
    __author__,
    __license__,
)

from shl.logging_config import (
    setup_logging,
    get_logger,
    set_level,
    get_log_stats,
)
from shl.language_validator import LanguageValidator
from shl.utils.lang_utils import (
    parse_bcp47,
    normalize_full_tag,
    base_language,
    has_region,
    get_parent,
    split_tag
)

# Translation module
from shl.engine.translation import (
    # Main functions
    translate_text,
    get_best_provider,
    get_supported_languages,
    # Cache
    TranslationCache,
    # Metadata
    TranslationRequest,
    TranslationResult,
    # Helpers
    clear_unavailable_cache,
    get_unavailable_cache_stats,
    # Provider Adapters
    MyMemoryAdapter,
    LibreTranslateAdapter,
    DeepLAdapter,
    GoogleV2Adapter,
    PapagoAdapter,
    MicrosoftTranslatorAdapter,
    YandexAdapter,
    LocalTranslatorAdapter,
    # Exceptions
    TranslationError,
    RateLimitExceededError,
    ServiceUnavailableError,
    LanguageNotSupportedError,
    ProviderAccessError,
    InvalidRequestError,
)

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
    # Translation - cache
    "TranslationCache",
    # Translation - metadata
    "TranslationRequest",
    "TranslationResult",
    # Translation - helpers
    "clear_unavailable_cache",
    "get_unavailable_cache_stats",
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
    "LanguageNotSupportedError",
    "ProviderAccessError",
    "InvalidRequestError",
]
