"""
File: router.py — Policy-aware routing for SHL translation ecosystem.
Author: Tuomas Lähteenmäki
Version: 0.3.4
License: MIT
"""

import logging
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from functools import partial
from typing import Any

from shl.audit import get_translation_service, save_translation_service
from shl.config import get_config_value
from shl.config.policy_manager import ConfigManager
from shl.engine.language_detection.detection_router import detect_language
from shl.engine.translation.html import HTMLDetector
from shl.language_parser import LanguageParser
from shl.utils.env_loader import get_env_value
from shl.utils.safe_http import SafeHTTPError

from .cache import TranslationCache
from .exceptions import (
    InvalidRequestError,
    LanguageNotSupportedError,
    NoServiceAnsweredError,
    NoServiceEnabledError,
    NoTranslationError,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    TranslationError,
    UnchangedTranslationError,
)
from .glossary import Glossary
from .html import clean_plain_text, has_hidden_markup, is_plain_text
from .language_models.services import MAX_GROUP_CHARACTERS
from .language_models.services import SERVICES as LANGUAGE_MODELS
from .language_models.translator import LanguageModelTranslator
from .memory.memory_manager import MemoryManager
from .memory.private_mymemory import MyMemoryError
from .metadata import TranslationRequest, TranslationResult
from .processor import ProcessingResult, TranslationProcessor
from .provider_cache import load_cache
from .providers.base import TranslationProvider
from .providers.deepl import DeepLAdapter
from .providers.deepl_registry import DeepLRegistry
from .providers.google_registry import GoogleRegistry
from .providers.googlev2 import GoogleV2Adapter
from .providers.libretranslate import LibreTranslateAdapter
from .providers.libretranslate_community import (
    LibreTranslateCommunityAdapter,
    LibreTranslateCommunityRegistry,
)
from .providers.libretranslate_registry import LibreTranslateRegistry
from .providers.local_translator import LocalTranslatorAdapter
from .providers.local_translator_registry import LocalRegistry
from .providers.microsoft import MicrosoftTranslatorAdapter
from .providers.microsoft_registry import MicrosoftRegistry
from .providers.mymemory import MyMemoryAdapter
from .providers.mymemory_registry import MyMemoryRegistry
from .providers.papago import PapagoAdapter
from .providers.papago_registry import PapagoRegistry
from .providers.yandex import YandexAdapter
from .providers.yandex_registry import YandexRegistry
from .usage_tracker import UsageTracker

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# POLICY MANAGER INITIALIZATION
# ---------------------------------------------------------------------------

_policy: ConfigManager | None

try:
    _policy = ConfigManager()
    _USE_POLICY = True
    logger.debug("PolicyManager loaded from %s", _policy.path)
except Exception as error:
    _USE_POLICY = False
    _policy = None
    logger.warning("PolicyManager failed to load: %s", error)


_PROVIDER_CACHE = load_cache()

logger.debug(
    "cache_persist = %s (%s)",
    get_config_value("cache.cache_persist"),
    type(get_config_value("cache.cache_persist")).__name__,
)

_translation_cache = TranslationCache(
    ttl=get_config_value("cache.ttl"),
    max_size=get_config_value("cache.max_size"),
    persist=get_config_value("cache.cache_persist"),
    persist_path=get_config_value("cache.cache_persist_path"),
)

_memory_manager = MemoryManager()

_usage = UsageTracker()
_glossary = Glossary()

_mymemory_registry = MyMemoryRegistry()
_libre_registry = LibreTranslateRegistry()
_community_registry = LibreTranslateCommunityRegistry()
_google_registry = GoogleRegistry()
_papago_registry = PapagoRegistry()
_yandex_registry = YandexRegistry()
_deepl_registry = DeepLRegistry()
_local_registry = LocalRegistry()

_ms_registry = MicrosoftRegistry()

language_parser = LanguageParser()


# ---------------------------------------------------------------------------
# HTML POLICY
# ---------------------------------------------------------------------------

_POLICY_PROVIDER_NAMES = {
    "mymemory": "MyMemory",
    "libretranslate": "LibreTranslate",
    "libretranslate_community": "LibreTranslateCommunity",
    "deepl": "DeepL",
    "google": "Google",
    "microsoft_translator": "MicrosoftTranslator",
    "papago": "Papago",
    "yandex": "Yandex",
    "local": "Local",
}

_LANGUAGE_MODEL_NAMES = {name.lower(): name for name in LANGUAGE_MODELS}
_POLICY_PROVIDER_NAMES.update(_LANGUAGE_MODEL_NAMES)


def _get_policy_name(provider_name: str) -> str:
    """Return the name of a service in shl-policy-config.json."""
    return _POLICY_PROVIDER_NAMES.get(provider_name.lower(), provider_name)


def get_provider_html_policy(
    provider_name: str,
) -> bool | None:
    """
    Return the HTML handling policy for a provider.

    Returns:
        True:
            Provider explicitly allows HTML.

        False:
            Provider explicitly denies HTML, so SHL must preprocess it.

        None:
            Policy does not explicitly define HTML handling.
    """
    if not _USE_POLICY or _policy is None:
        return None

    policy_name = _POLICY_PROVIDER_NAMES.get(
        provider_name.lower()
    )

    if policy_name is None:
        return None

    provider = _policy.get_provider(
        policy_name
    )

    if not provider:
        return None

    allow = provider.get(
        "allow",
        [],
    )

    deny = provider.get(
        "deny",
        [],
    )

    if not isinstance(allow, list):
        allow = []

    if not isinstance(deny, list):
        deny = []

    normalized_allow = {
        str(value).lower()
        for value in allow
    }

    normalized_deny = {
        str(value).lower()
        for value in deny
    }

    # Explicit deny takes precedence.
    if "html" in normalized_deny:
        return False

    if "html" in normalized_allow:
        return True

    return None


def _require_provider_codes(
    request: TranslationRequest,
    find_code: Callable[[str], str | None],
    provider_name: str,
) -> tuple[str, str]:
    """
    Return the provider's own codes for the languages of a request.

    Raises LanguageNotSupportedError when the provider lacks either one.
    """
    codes = []

    for language in (request.source_lang, request.target_lang):
        code = find_code(language)

        if not code:
            raise LanguageNotSupportedError(
                f"{provider_name} does not support language '{language}'"
            )

        codes.append(code)

    return codes[0], codes[1]


def _with_native_codes(
    request: TranslationRequest,
    provider_name: str,
) -> TranslationRequest:
    """
    Return the request with the language codes that a provider uses.

    A code that the provider knows, or that has no match, is kept. So is
    a region such as in "zh-TW", because a match could lose it. Without
    the provider's own list the ISO 639-1 code from GLFM is used.
    """
    providers = language_parser.load_provider_cache().get("providers", {})
    native = list(providers.get(provider_name) or [])
    known = {code.lower() for code in native}

    def convert(language: str) -> str:
        if not language or language.lower() in known:
            return language

        try:
            if language_parser.has_other_script(language):
                code = language_parser.match_code(language, native)
            elif not language_parser.is_default_variant(language):
                return language
            elif native:
                code = language_parser.match_code(language, native)
            else:
                code = language_parser.get_iso639_1(language)
        except ValueError:
            # Not in GLFM; the provider decides.
            return language

        return code or language

    return replace(
        request,
        source_lang=convert(request.source_lang),
        target_lang=convert(request.target_lang),
    )


def _local_language_code(
    language: str,
    local_codes: list[str],
) -> str | None:
    """
    Return the code of a language in the local service, or None.
    """
    if not local_codes:
        if language_parser.has_other_script(language):
            return None

        return language_parser.get_iso639_1(language)

    return language_parser.match_code(language, local_codes)


def _without_foreign_markup(
    original: str,
    translator: Callable[[TranslationRequest], str],
) -> Callable[[TranslationRequest], str]:
    """Return the translator so that it cannot add markup to a text.

    Markup is removed from the translation of a plain text. In HTML the
    answer is refused, because there it cannot be told which part is meant.
    """
    plain = is_plain_text(original)

    def translate(request: TranslationRequest) -> str:
        translated = translator(request)

        if not isinstance(translated, str) or not is_plain_text(request.text):
            return translated

        if plain:
            cleaned = clean_plain_text(translated)

            if translated.strip() and not cleaned:
                raise NoTranslationError("The answer has only markup.")

            return cleaned

        if has_hidden_markup(translated):
            raise NoTranslationError("The answer has markup of its own.")

        return translated

    return translate


def _get_text(result: ProcessingResult) -> str:
    """Return the translated text.

    The original text after a lost placeholder must not look like a word that
    is the same in both languages.
    """
    if result.placeholder_lost:
        raise NoTranslationError("The service lost a placeholder of the text.")

    return result.text


def _translate_with_processor(
    request: TranslationRequest,
    translator: Callable[[TranslationRequest], str],
    html_policy: bool | None,
) -> str:
    """
    Translate a request through TranslationProcessor when required.

    HTML policy semantics:

        False:
            Provider denies HTML. SHL preprocesses HTML.

        True:
            Provider explicitly accepts HTML. The markup is sent to
            the provider unchanged.

        None:
            Preserve the request's existing html_format behavior.

    Placeholder configuration is carried by TranslationRequest and
    passed to TranslationProcessor unchanged.

    Every branch goes through TranslationProcessor, so placeholders are
    always protected before translation and checked after it.
    """
    translator = _without_foreign_markup(request.text, translator)

    if html_policy is True:
        html_request = replace(
            request,
            html_format=True,
        )

        return _get_text(TranslationProcessor(
            translator,
            placeholder_pattern=html_request.placeholder_pattern,
        ).process(html_request, process_html=False))

    if html_policy is False:
        if request.html_format:
            return _get_text(TranslationProcessor(
                translator,
                placeholder_pattern=request.placeholder_pattern,
            ).process(request))

        forced_request = replace(
            request,
            html_format=True,
        )

        return _get_text(TranslationProcessor(
            translator,
            placeholder_pattern=forced_request.placeholder_pattern,
        ).process(forced_request))

    # html_policy is None: preserve existing html_format behavior,
    # but always route through TranslationProcessor so that
    # placeholders are protected.
    return _get_text(TranslationProcessor(
        translator,
        placeholder_pattern=request.placeholder_pattern,
    ).process(request))


# ---------------------------------------------------------------------------
# ZERO-BUDGET DETECTION
# ---------------------------------------------------------------------------

def _has_any_paid_key() -> bool:
    """Check whether any paid translation provider API key is configured."""
    return any([
        get_env_value("MICROSOFT_TRANSLATOR_KEY"),
        get_env_value("DEEPL_API_KEY"),
        get_env_value("GOOGLE_API_KEY"),
        get_env_value("NAVER_CLIENT_ID"),
        get_env_value("YANDEX_API_KEY"),
    ])


# ---------------------------------------------------------------------------
# PROVIDER PRIORITY
# ---------------------------------------------------------------------------

def get_provider_priority(
    target_lang: str,
    source_lang: str,
    deepl_key: str | None = None,
    google_api_key: str | None = None,
    papago_client_id: str | None = None,
    papago_client_secret: str | None = None,
    microsoft_api_key: str | None = None,
    mymemory_email: str | None = None,
    yandex_api_key: str | None = None,
    local_api_key: str | None = None,
    request: TranslationRequest | None = None,
) -> list[str]:
    """Return the services that can translate the language pair, in order.

    The keys replace those in .env.
    """

    # --- Policy-manager mode ---
    if _USE_POLICY and _policy is not None:
        available = _policy.get_available_providers()

        # Never fall back to the zero-budget path when policy is enabled.
        # Return the providers specified by the policy, even if the list
        # is empty.
        if not available:
            logger.warning(
                "Policy is enabled but no providers are available. "
                "Check enabled flags and requires_env in policy config."
            )

        policy_to_runtime = {
            policy_name: runtime_name
            for runtime_name, policy_name in _POLICY_PROVIDER_NAMES.items()
        }

        return [
            policy_to_runtime.get(name, name.lower())
            for name in (available or [])
        ]

    # --- Zero-budget fast path ---
    if not _has_any_paid_key():
        mymemory_email = mymemory_email or get_env_value("MYMEMORY_EMAIL")

        if mymemory_email:
            return ["mymemory"]

        return ["libretranslate"]

    providers_cache = _PROVIDER_CACHE.get("providers", {})

    pg_langs = {
        code.lower()
        for code in providers_cache.get("papago", [])
    }

    mm_langs = {
        code.lower()
        for code in providers_cache.get(
            "mymemory_iso_639_1",
            [],
        )
    }

    ms_langs = {
        code.lower()
        for code in providers_cache.get(
            "microsoft_translator",
            {},
        )
    }

    lt_langs = {
        code.lower()
        for code in providers_cache.get(
            "libretranslate",
            {},
        )
    }

    providers: list[str] = []

    ms_key = (
        microsoft_api_key
        or get_env_value("MICROSOFT_TRANSLATOR_KEY")
    )

    if (
        ms_key
        and source_lang.lower() in ms_langs
        and target_lang.lower() in ms_langs
        and _ms_registry.is_pair_supported(source_lang, target_lang)
    ):
        providers.append("microsoft_translator")

    deepl_key = deepl_key or get_env_value("DEEPL_API_KEY")

    if deepl_key:
        providers.append("deepl")

    google_api_key = (
        google_api_key
        or get_env_value("GOOGLE_API_KEY")
    )

    if google_api_key and _google_registry.is_pair_supported(
        source_lang,
        target_lang,
    ):
        providers.append("google")

    papago_client_id = (
        papago_client_id
        or get_env_value("NAVER_CLIENT_ID")
    )

    papago_client_secret = (
        papago_client_secret
        or get_env_value("NAVER_CLIENT_SECRET")
    )

    static_pg = (
        source_lang.lower() in pg_langs
        and target_lang.lower() in pg_langs
    )

    if (
        papago_client_id
        and papago_client_secret
        and static_pg
        and _papago_registry.is_pair_supported(source_lang, target_lang)
    ):
        providers.append("papago")

    yandex_api_key = (
        yandex_api_key
        or get_env_value("YANDEX_API_KEY")
    )

    if yandex_api_key and _yandex_registry.is_pair_supported(
        source_lang,
        target_lang,
    ):
        providers.append("yandex")

    if (
        source_lang.lower() in lt_langs
        and target_lang.lower() in lt_langs
    ) and _libre_registry.is_pair_supported(
        source_lang,
        target_lang,
    ):
        providers.append("libretranslate")

    mymemory_email = (
        mymemory_email
        or get_env_value("MYMEMORY_EMAIL")
    )

    if mymemory_email or (
        source_lang.lower() in mm_langs
        and target_lang.lower() in mm_langs
    ):
        providers.append("mymemory")

    if local_api_key or get_env_value("LOCAL_TRANSLATOR_API_KEY"):
        providers.append("local")

    if not providers:
        providers.append("mymemory")

    return providers


def get_provider_timeout(provider_name: str) -> float:
    """Get provider timeout from policy manager or default."""
    if _USE_POLICY and _policy is not None:
        return _policy.get_timeout(
            _get_policy_name(provider_name),
            default=10.0,
        )

    return 10.0


def get_provider_retry(
    provider_name: str,
    default: int = 2,
) -> int:
    """Get provider retry count from policy manager or default."""
    if _USE_POLICY and _policy is not None:
        return _policy.get_retry(
            _get_policy_name(provider_name),
            default=default,
        )

    return default


def get_provider_retry_delay(
    provider_name: str,
    default: float = 1.0,
) -> float:
    """Get provider retry delay from policy manager or default."""
    if _USE_POLICY and _policy is not None:
        return _policy.get_retry_delay(
            _get_policy_name(provider_name),
            default=default,
        )

    return default


# ---------------------------------------------------------------------------
# BEST PROVIDER
# ---------------------------------------------------------------------------

def get_best_provider(
    target_lang: str,
    source_lang: str,
    deepl_key: str | None = None,
    google_api_key: str | None = None,
    papago_client_id: str | None = None,
    papago_client_secret: str | None = None,
    microsoft_api_key: str | None = None,
    mymemory_email: str | None = None,
    yandex_api_key: str | None = None,
    local_api_key: str | None = None,
    request: TranslationRequest | None = None,
) -> str:
    """Return the first service of get_provider_priority()."""

    providers = get_provider_priority(
        target_lang=target_lang,
        source_lang=source_lang,
        deepl_key=deepl_key,
        google_api_key=google_api_key,
        papago_client_id=papago_client_id,
        papago_client_secret=papago_client_secret,
        microsoft_api_key=microsoft_api_key,
        mymemory_email=mymemory_email,
        yandex_api_key=yandex_api_key,
        local_api_key=local_api_key,
        request=request,
    )

    return providers[0] if providers else "mymemory"


# ---------------------------------------------------------------------------
# CLEAR UNAVAILABLE CACHE
# ---------------------------------------------------------------------------

def clear_unavailable_cache() -> None:
    """Forget which services and language pairs were found to be unavailable."""
    _libre_registry.clear_blacklist()
    _community_registry.clear_blacklist()
    _mymemory_registry.clear_blacklist()
    _deepl_registry.clear_blacklist()
    _google_registry.clear_blacklist()
    _papago_registry.clear_blacklist()
    _yandex_registry.clear_blacklist()
    _ms_registry.clear_blacklist()
    _local_registry.clear("local")


# ---------------------------------------------------------------------------
# UNAVAILABLE CACHE STATS
# ---------------------------------------------------------------------------

def get_unavailable_cache_stats() -> dict[str, Any]:
    """Return how many language pairs each service is avoided for."""

    local_pairs, local_avoided = _local_registry.count_pairs("local")

    return {
        "blacklisted_mymemory_pairs": len(
            _mymemory_registry._unsupported_pairs_cache
        ),
        "blacklisted_google_pairs": len(
            _google_registry._unsupported_pairs_cache
        ),
        "blacklisted_deepl_pairs": len(
            _deepl_registry._unsupported_pairs_cache
        ),
        "blacklisted_libre_pairs": len(
            _libre_registry._unsupported_pairs_cache
        ),
        "blacklisted_libre_community_pairs": len(
            _community_registry._unsupported_pairs_cache
        ),
        "blacklisted_papago_pairs": len(
            _papago_registry._unsupported_pairs_cache
        ),
        "blacklisted_yandex_pairs": len(
            _yandex_registry._unsupported_pairs_cache
        ),
        "local_tracked_pairs": local_pairs,
        "local_blacklisted_pairs": local_avoided,
        "blacklisted_microsoft_pairs": len(
            _ms_registry._unsupported_pairs_cache
        ),
    }


# ---------------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------------

def _check_service(service: str) -> None:
    if service not in _POLICY_PROVIDER_NAMES:
        names = ", ".join(sorted(_POLICY_PROVIDER_NAMES))
        raise ValueError(f"Unknown service '{service}'. The services are: {names}")


def get_usage_stats() -> dict[str, dict[str, Any]]:
    """Return the characters, requests and limits of each service."""
    return _usage.get_stats()


def get_account_usage() -> dict[str, dict[str, int | None]]:
    """Ask the services how much of the quota of the key has been used.

    Only DeepL can tell it. A service without a key, or one that does not
    answer, is left out. A limit that does not exist is None.
    """
    if not get_env_value("DEEPL_API_KEY"):
        return {}

    try:
        used, limit = DeepLAdapter(registry=_deepl_registry).get_account_usage()
    except TranslationError as error:
        logger.warning("DeepL did not tell the use of the key: %s", error)
        return {}

    return {"deepl": {"characters": used, "limit": limit}}


def set_usage_limit(service: str, period: str, amount: int | None) -> None:
    """Set how many characters a service may translate.

    Args:
        service: Name of the service, such as "deepl".
        period: "day", "month", "total" for all time, or "text" for the
            longest single text.
        amount: Number of characters, or None to remove the limit.
    """
    _check_service(service)
    _usage.set_limit(service, period, amount)


def reset_usage(service: str | None = None) -> None:
    """Start the count of one service, or of all, from zero."""
    if service is not None:
        _check_service(service)

    _usage.reset(service)


def _counted(
    service: str,
    adapter: TranslationProvider,
    given: Collection[str] = (),
) -> Callable[[TranslationRequest], str]:
    """Return the translate method of a service, with its use counted."""

    def translate(request: TranslationRequest) -> str:
        with _usage.count(service, request.text, given):
            return adapter.translate(request)

    return translate


# ---------------------------------------------------------------------------
# GLOSSARY
# ---------------------------------------------------------------------------

def get_language_identity(language: str) -> str:
    """Return the code of a language as it is in the glossary, such as fin."""
    try:
        return language_parser.get_text_id(language)
    except ValueError:
        raise ValueError(
            f"GLFM does not have the language '{language}'. "
            "The command 'shl languages' finds the codes"
        ) from None


def get_glossary() -> dict[str, list[dict[str, str | None]]]:
    """Return the words and translations of the glossary.

    "kept_words" has the words that are not translated, and "translations"
    has your own translations. A target_lang that is None means all
    languages.
    """
    content = _glossary.read()

    return {
        "kept_words": [
            {"word": word, "target_lang": target or None}
            for word, target in sorted(content.kept_words)
        ],
        "translations": [
            {
                "text": text,
                "translation": translation,
                "target_lang": target,
                "source_lang": source,
            }
            for (source, text, target), translation in sorted(
                content.translations.items(), key=lambda row: (row[0][1], row[0])
            )
        ],
    }


def keep_word(word: str, target_lang: str | None = None) -> None:
    """Add a word that is not translated, such as the name of a program.

    Args:
        word: The word, or several words. Upper and lower case are
            different.
        target_lang: Language in which the word is kept. By default all
            languages.
    """
    _glossary.keep_word(word, get_language_identity(target_lang) if target_lang else "")


def add_translation(
    text: str,
    translation: str,
    target_lang: str,
    source_lang: str,
) -> None:
    """Add a translation of your own. It replaces the previous one.

    It is used when the whole text is the same, also in upper and lower
    case. Then no service is called.

    Args:
        text: The text to translate.
        translation: The translation. It must have the same placeholders and
            HTML tags.
        target_lang: Language of the translation.
        source_lang: Language of the text.
    """
    _glossary.add_translation(
        text,
        translation,
        get_language_identity(target_lang),
        get_language_identity(source_lang),
    )


def remove_from_glossary(text: str, target_lang: str | None = None) -> int:
    """Remove a word and its translations, and return how many there were.

    Args:
        text: The word or the text.
        target_lang: Remove only what was added for this language. By default
            everything is removed.
    """
    return _glossary.remove(
        text, get_language_identity(target_lang) if target_lang else None
    )


def get_own_translation(
    text: str,
    target_lang: str,
    source_lang: str,
) -> str | None:
    """Return the translation of a text in the glossary, or None."""
    if not _glossary.read().translations:
        return None

    try:
        return _glossary.get_translation(
            text,
            get_language_identity(target_lang),
            get_language_identity(source_lang),
        )
    except ValueError:
        return None


def _with_kept_words(request: TranslationRequest) -> TranslationRequest:
    """Add the words of the glossary that are in the text to the request."""
    if not _glossary.read().kept_words:
        return request

    try:
        language = get_language_identity(request.target_lang)
    except ValueError:
        language = ""

    words = _glossary.get_kept_words(request.text, language)
    return replace(request, keep_words=(*request.keep_words, *words))


def _uses_language_models() -> bool:
    return (
        _USE_POLICY
        and _policy is not None
        and any(map(_policy.is_available, LANGUAGE_MODELS))
    )


def _with_own_translations(request: TranslationRequest) -> TranslationRequest:
    """Add the translated words of the glossary that are in the text.

    Only the language models get this request. The other services cannot
    inflect the words.
    """
    if not _glossary.read().translations or not _uses_language_models():
        return request

    try:
        words = _glossary.find_translations(
            request.text,
            get_language_identity(request.target_lang),
            get_language_identity(request.source_lang),
        )
    except ValueError:
        return request

    if not words:
        return request

    return replace(request, glossary={**words, **(request.glossary or {})})


def replace_translation(
    text: str,
    old: str,
    new: str,
    target_lang: str,
    source_lang: str,
    context: str = "",
) -> None:
    """Replace a wrong translation in the cache and in the translation memory.

    Otherwise the wrong one would come back when the text is translated
    again. The translation memory is changed only if it is on.

    Args:
        text: The original text.
        old: The wrong translation.
        new: The right translation.
        target_lang: Language of the translation.
        source_lang: Language of the text.
        context: The context of the text, if it has one.
    """
    request = _with_kept_words(
        TranslationRequest(
            text=text,
            source_lang=source_lang,
            target_lang=target_lang,
            context=context or None,
        )
    )
    _replace_saved_translation(request, old, new)
    assisted = _with_own_translations(request)

    if assisted is not request:
        _replace_saved_translation(assisted, old, new)


def _replace_saved_translation(
    request: TranslationRequest, old: str, new: str
) -> None:
    glossary = request.glossary_signature

    # The cache has the codes as the program gave them, such as fi or fin.
    for source in _code_forms(request.source_lang):
        for target in _code_forms(request.target_lang):
            _translation_cache.replace(
                old,
                new,
                request.text,
                source,
                target,
                None,
                None,
                None,
                glossary,
                request.full_context,
            )

    options = {
        "source_text": request.text,
        "source_lang": request.source_lang,
        "target_lang": request.target_lang,
        "glossary": glossary,
        "context": request.full_context,
    }

    try:
        if _memory_manager.search_translation(**options) == old:
            _memory_manager.delete_translation(**options)
            _memory_manager.store_translation(translated_text=new, **options)
    except MyMemoryError as error:
        logger.warning("The translation memory was not corrected: %s", error)


def _code_forms(language: str) -> list[str]:
    """Return the ways to write the code of a language."""
    identity = language_parser.get_text_id(language)
    script = language_parser.get_script(language)
    region = language_parser.get_default_region(language)
    forms = {language, identity, language_parser.get_bcp47(language)}

    for code in (
        language_parser.get_iso639_1(language),
        language_parser.get_iso639_3(language),
    ):
        forms |= {code, f"{code}-{script}", f"{code}-{region}"} if code else set()

    # A code without the script can mean another language, as "zh" of "zh-Hant".
    codes = {
        form
        for form in forms
        if form
        and language_parser.get_text_id(form) == identity
    }
    return sorted(codes | {code.lower() for code in codes})


class _ServiceNeeded(Exception):
    """The text has something to translate."""


def _has_only_kept_words(request: TranslationRequest) -> bool:
    """Return True when there is nothing for a service to translate."""

    def translate(_: TranslationRequest) -> str:
        raise _ServiceNeeded

    if not request.keep_words:
        return False

    try:
        TranslationProcessor(
            translate, placeholder_pattern=request.placeholder_pattern
        ).process(request)
    except _ServiceNeeded:
        return False

    return True


# ---------------------------------------------------------------------------
# TRANSLATION EXECUTION
# ---------------------------------------------------------------------------

def _is_answer(error: BaseException) -> bool:
    """Return True if a service answered, so another text may succeed.

    Without a network the services raise different errors, so the original
    reason decides.
    """
    if isinstance(error, InvalidRequestError | NoTranslationError):
        return True

    if not isinstance(error, TranslationError) or isinstance(
        error,
        LanguageNotSupportedError
        | ProviderAccessError
        | RateLimitExceededError
        | ServiceUnavailableError,
    ):
        return False

    reason: BaseException | None = error

    while reason is not None:
        if isinstance(reason, SafeHTTPError):
            return reason.status_code is not None

        if isinstance(reason, OSError):
            return False

        reason = reason.__cause__ or reason.__context__

    return True


def _find_saved_translation(
    request: TranslationRequest,
    use_cache: bool = True,
) -> tuple[str, str] | None:
    """Return a saved translation and where it was, or None.

    When the glossary has words of the text, a translation that a language model
    made without them is not used.
    """
    assisted = _with_own_translations(request)
    places = [("translation_memory", _find_in_memory)]

    if use_cache:
        places.insert(0, ("cache", _find_in_cache))

    for place, find in places:
        if assisted is not request:
            translation = find(assisted)

            if translation is not None:
                return translation, place

        translation = find(request)

        if translation is not None and (
            assisted is request or not _is_made_by_language_model(request, translation)
        ):
            return translation, place

    return None


def _is_made_by_language_model(request: TranslationRequest, translation: str) -> bool:
    service = get_translation_service(
        request.text, translation, request.target_lang, request.source_lang
    )
    return service in _LANGUAGE_MODEL_NAMES


def _find_in_cache(request: TranslationRequest) -> str | None:
    return _translation_cache.get(
        request.text,
        request.source_lang,
        request.target_lang,
        request.formality,
        request.context_type,
        request.style_id,
        request.glossary_signature,
        request.full_context,
    )


def _find_in_memory(request: TranslationRequest) -> str | None:
    return _memory_manager.search_translation(
        source_text=request.text,
        source_lang=request.source_lang,
        target_lang=request.target_lang,
        style_id=request.style_id,
        glossary=request.glossary_signature,
        context=request.full_context,
        placeholder_pattern=request.placeholder_pattern,
    )


def _save_translation(
    request: TranslationRequest,
    translated: str,
    service: str,
    use_cache: bool = True,
) -> None:
    """Save a new translation, and which service made it."""
    save_translation_service(
        request.text, translated, request.target_lang, request.source_lang, service
    )

    if use_cache:
        _translation_cache.set(
            request.text,
            translated,
            request.source_lang,
            request.target_lang,
            request.formality,
            request.context_type,
            request.style_id,
            request.glossary_signature,
            request.full_context,
        )

    # Translation has succeeded. Memory persistence is best-effort and must not
    # invalidate the translation.
    try:
        _memory_manager.store_translation(
            source_text=request.text,
            translated_text=translated,
            source_lang=request.source_lang,
            target_lang=request.target_lang,
            style_id=request.style_id,
            glossary=request.glossary_signature,
            context=request.full_context,
        )
    except Exception:
        logger.exception(
            "Failed to store translation in memory for provider '%s'.",
            service,
        )


def _get_language_model(service: str) -> LanguageModelTranslator:
    """Return a language model with its settings in the policy file."""
    name = _LANGUAGE_MODEL_NAMES[service]
    return LanguageModelTranslator(name, _policy.get_provider(name) if _policy else {})


def translate_next_group(
    requests: Sequence[TranslationRequest],
    previous_service: str | None = None,
) -> list[str | None]:
    """Translate the first texts at once, if a language model would do it.

    A language model is used if it is the first service, or if it made the
    previous translation, because the services before it could not.

    Args:
        requests: All the texts that wait. The languages must be the same.
        previous_service: The service that made the previous translation.

    Returns:
        The translations of the first texts, as many as fit in a group. None
        means that a text must be translated alone. The list is empty if no
        language model is used.

    Raises:
        TranslationError: The language model cannot be used.
    """
    if not requests:
        return []

    order = get_provider_priority(
        target_lang=requests[0].target_lang, source_lang=requests[0].source_lang
    )
    service = next(
        (
            name
            for name in order
            if name in _LANGUAGE_MODEL_NAMES and name in (order[0], previous_service)
        ),
        None,
    )

    if service is None:
        return []

    translator = _get_language_model(service)
    answers: list[str | None] = []
    waiting: dict[int, TranslationRequest] = {}
    length = 0

    for number, plain_request in enumerate(requests):
        request = _with_kept_words(plain_request)
        assisted = _with_own_translations(request)
        length += len(request.text) + len(request.full_context)
        length += len(assisted.glossary_signature)

        if waiting and (
            len(waiting) >= translator.group_size or length > MAX_GROUP_CHARACTERS
        ):
            break

        saved = _find_saved_translation(request)
        answers.append(saved[0] if saved else None)

        if saved is None and not _has_only_kept_words(request):
            waiting[number] = assisted

    if not waiting:
        return answers

    translations = translator.translate_group([*waiting.values()])

    for (number, request), translated in zip(
        waiting.items(), translations, strict=True
    ):
        if translated is None:
            continue

        if _accept_unchanged_translation(
            request.text, translated, request.source_lang, request.target_lang
        ):
            _save_translation(request, translated, service)
            answers[number] = translated
        elif len(order) == 1 and not HTMLDetector.contains_html(request.text):
            # The word is the same in both languages, and no other service can
            # tell otherwise. See the end of translate_text_with_metadata().
            save_translation_service(
                request.text,
                translated,
                request.target_lang,
                request.source_lang,
                service,
            )
            answers[number] = translated

    return answers


def translate_text_with_metadata(
    text: str,
    target_lang: str,
    source_lang: str,
    use_cache: bool = True,
    mymemory_email: str | None = None,
    deepl_key: str | None = None,
    google_api_key: str | None = None,
    google_backup_api_key: str | None = None,
    papago_client_id: str | None = None,
    papago_client_secret: str | None = None,
    microsoft_api_key: str | None = None,
    yandex_api_key: str | None = None,
    local_api_key: str | None = None,
    max_retries: int | None = None,
    retry_delay: float | None = None,
    total_timeout: float = 30.0,
    placeholder_pattern: str | None = None,
    request: TranslationRequest | None = None,
) -> TranslationResult:

    """Translate a text with the first service that succeeds.

    Args:
        text: The text to translate.
        target_lang: Language of the translation.
        source_lang: Language of the text.
        use_cache: Use the saved translations.
        deepl_key, google_api_key, google_backup_api_key: Replace the keys
            in .env.
        papago_client_id, papago_client_secret: Replace the keys in .env.
        microsoft_api_key, yandex_api_key, local_api_key: Replace the keys
            in .env.
        mymemory_email: Replaces MYMEMORY_EMAIL in .env.
        max_retries, retry_delay: Replace the values of the policy.
        total_timeout: Seconds for all the services together.
        placeholder_pattern: Regular expression for placeholders of your own.
        request: A TranslationRequest that tells more about the text.

    Raises:
        LanguageNotSupportedError: No enabled service supports the language
            pair.
        ServiceUnavailableError: No service translated the text.
        NoServiceAnsweredError: The same, but because no service can be used
            now.
        NoServiceEnabledError: The same, but because no service is on.
    """
    if not text:
        return TranslationResult(
            translated_text=text,
            source="input_validation",
            request_metadata=request or TranslationRequest(
                text=text,
                source_lang=source_lang,
                target_lang=target_lang,
            ),
        )

    if not isinstance(text, str):
        text = str(text)

    if request is None:
        request = TranslationRequest(
            text=text,
            source_lang=source_lang,
            target_lang=target_lang,
            placeholder_pattern=placeholder_pattern,
        )

    own_translation = get_own_translation(text, target_lang, source_lang)
    request = _with_kept_words(request)

    if own_translation is None and _has_only_kept_words(request):
        own_translation = text

    if own_translation is not None:
        return TranslationResult(
            translated_text=own_translation,
            source="glossary",
            request_metadata=request,
        )

    start_time = time.time()

    # The languages may be written in another way in the request.
    key = replace(
        request, text=text, source_lang=source_lang, target_lang=target_lang
    )
    saved = _find_saved_translation(key, use_cache)

    if saved is not None:
        translation, place = saved
        return TranslationResult(
            translated_text=translation,
            source=place,
            request_metadata=request,
        )

    order = get_provider_priority(
        target_lang=target_lang,
        source_lang=source_lang,
        deepl_key=deepl_key,
        google_api_key=google_api_key,
        papago_client_id=papago_client_id,
        papago_client_secret=papago_client_secret,
        microsoft_api_key=microsoft_api_key,
        mymemory_email=mymemory_email,
        yandex_api_key=yandex_api_key,
        local_api_key=local_api_key,
        request=request,
    )

    logger.debug("Router provider order: %s", order)

    if not order:
        raise NoServiceEnabledError(
            "No translation service is on, or its key is missing."
        )

    assisted_key = _with_own_translations(key)
    unsupported_services = set()
    answered = False

    # Services that returned the original text, and all that have no other
    # translation to give.
    same_text_services: list[str] = []
    finished_services = set()

    # What the services told, when the text did not fit in their limits.
    full_limits: list[str] = []

    ms_key = (
        microsoft_api_key
        or get_env_value("MICROSOFT_TRANSLATOR_KEY")
    )

    for service in order:
        if time.time() - start_time > total_timeout:
            break

        if service == "deepl":
            deepl_source_lang = language_parser.get_provider_code(
                request.source_lang,
                "deepl",
            )
            deepl_target_lang = language_parser.get_provider_code(
                request.target_lang,
                "deepl",
            )

            logger.debug(
                "DeepL language mapping: source=%r -> %r, "
                "target=%r -> %r",
                request.source_lang,
                deepl_source_lang,
                request.target_lang,
                deepl_target_lang,
            )

            if (
                not deepl_source_lang
                or not deepl_target_lang
                or not _deepl_registry.is_pair_supported(
                    deepl_source_lang,
                    deepl_target_lang,
                )
            ):
                logger.debug(
                    "Skipping DeepL for unavailable or blacklisted language "
                    "pair '%s' -> '%s'.",
                    deepl_source_lang,
                    deepl_target_lang,
                )
                unsupported_services.add(service)
                continue

        provider_timeout = get_provider_timeout(service)

        if max_retries is not None:
            provider_retry = max(0, int(max_retries))
        else:
            # A service that is on is tried at least once.
            provider_retry = max(1, get_provider_retry(service))

        if service in _LANGUAGE_MODEL_NAMES and service != order[-1]:
            # Its delay is long, so the next service is faster.
            provider_retry = min(1, provider_retry)

        if retry_delay is not None:
            provider_retry_delay = max(0.0, float(retry_delay))
        else:
            provider_retry_delay = get_provider_retry_delay(service)

        service_deadline = min(
            start_time + total_timeout,
            time.time() + provider_timeout,
        )

        for attempt in range(provider_retry):
            if time.time() > service_deadline:
                break

            try:
                translated = None
                adapter: TranslationProvider

                if service == "microsoft_translator":
                    adapter = MicrosoftTranslatorAdapter(
                        api_key=ms_key,
                        registry=_ms_registry,
                    )
                    translated = _translate_with_processor(
                        _with_native_codes(request, service),
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "mymemory":
                    adapter = MyMemoryAdapter(
                        email=mymemory_email,
                        registry=_mymemory_registry,
                    )

                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            lambda language: language_parser.get_provider_code(
                                language,
                                "mymemory_iso_639_1",
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(
                            service,
                            adapter,
                            {"MYMEMORY_EMAIL"} if mymemory_email else (),
                        ),
                        get_provider_html_policy(service),
                    )

                elif service == "deepl":
                    adapter = DeepLAdapter(
                        api_key=deepl_key,
                        registry=_deepl_registry,
                    )

                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            lambda language: language_parser.get_provider_code(
                                language,
                                "deepl",
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "google":
                    adapter = (
                        GoogleV2Adapter(
                            api_key=google_api_key,
                            backup_api_key=google_backup_api_key,
                            registry=_google_registry,
                        )
                        if google_api_key
                        else GoogleV2Adapter(registry=_google_registry)
                    )
                    translated = _translate_with_processor(
                        _with_native_codes(request, service),
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "papago":
                    adapter = (
                        PapagoAdapter(
                            client_id=papago_client_id,
                            client_secret=papago_client_secret,
                            registry=_papago_registry,
                        )
                        if (
                            papago_client_id
                            and papago_client_secret
                        )
                        else PapagoAdapter(registry=_papago_registry)
                    )

                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            lambda language: language_parser.get_provider_code(
                                language,
                                "papago",
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "yandex":
                    adapter = (
                        YandexAdapter(
                            api_key=yandex_api_key,
                            registry=_yandex_registry,
                        )
                        if yandex_api_key
                        else YandexAdapter(registry=_yandex_registry)
                    )
                    translated = _translate_with_processor(
                        _with_native_codes(request, service),
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "libretranslate":
                    adapter = LibreTranslateAdapter(registry=_libre_registry)

                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            lambda language: language_parser.get_provider_code(
                                language,
                                "libretranslate",
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "libretranslate_community":
                    adapter = LibreTranslateCommunityAdapter(
                        registry=_community_registry,
                    )

                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            lambda language: language_parser.get_provider_code(
                                language,
                                "libretranslate_community",
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service == "local":
                    local_adapter = LocalTranslatorAdapter(
                        api_key=local_api_key,
                        registry=_local_registry,
                    )
                    adapter = local_adapter

                    # The running service tells which languages it has.
                    local_codes = sorted(local_adapter.supported_languages)
                    source_provider_lang, target_provider_lang = (
                        _require_provider_codes(
                            request,
                            partial(
                                _local_language_code,
                                local_codes=local_codes,
                            ),
                            service,
                        )
                    )

                    provider_request = replace(
                        request,
                        source_lang=source_provider_lang,
                        target_lang=target_provider_lang,
                    )

                    translated = _translate_with_processor(
                        provider_request,
                        _counted(service, adapter),
                        get_provider_html_policy(service),
                    )

                elif service in _LANGUAGE_MODEL_NAMES:
                    translated = _get_language_model(service).translate(
                        replace(request, glossary=assisted_key.glossary),
                        timeout=max(1.0, start_time + total_timeout - time.time()),
                    )

                if translated is not None:
                    answered = True

                    if not _accept_unchanged_translation(
                        text,
                        translated,
                        source_lang,
                        target_lang,
                    ):
                        same_text_services.append(service)
                        finished_services.add(service)
                        break

                    logger.info(
                        "Translation accepted: provider=%s, source=%s, target=%s",
                        service,
                        source_lang,
                        target_lang,
                    )

                    _save_translation(
                        assisted_key if service in _LANGUAGE_MODEL_NAMES else key,
                        translated,
                        service,
                        use_cache,
                    )

                    return TranslationResult(
                        translated_text=translated,
                        source=service,
                        request_metadata=request,
                    )

            except LanguageNotSupportedError:
                unsupported_services.add(service)

                if service == "microsoft_translator":
                    _ms_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "google":
                    _google_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "libretranslate":
                    _libre_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "mymemory":
                    _mymemory_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "deepl":
                    _deepl_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "papago":
                    _papago_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                elif service == "yandex":
                    _yandex_registry.mark_pair_unsupported(
                        source_lang,
                        target_lang,
                    )

                break

            except RateLimitExceededError as error:
                answered = answered or _is_answer(error)
                full_limits.append(str(error).rstrip("."))
                break

            except (InvalidRequestError, ProviderAccessError) as error:
                answered = answered or _is_answer(error)

                # The answer would be the same again: the text is too long
                # for the service, or the key is wrong.
                logger.warning("Provider '%s' refused: %s", service, error)
                break

            except UnchangedTranslationError:
                answered = True
                same_text_services.append(service)
                finished_services.add(service)
                break

            except NoTranslationError as error:
                answered = True
                finished_services.add(service)
                logger.debug("Provider '%s' was skipped: %s", service, error)
                break

            except TranslationError as error:
                answered = answered or _is_answer(error)
                logger.debug(
                    "Provider '%s' failed for '%s' -> '%s' "
                    "(attempt %d/%d): %s: %s",
                    service,
                    source_lang,
                    target_lang,
                    attempt + 1,
                    provider_retry,
                    type(error).__name__,
                    error,
                )

                backoff = provider_retry_delay * (attempt + 1)

                if time.time() + backoff > service_deadline:
                    logger.debug(
                        "Provider '%s' service deadline reached "
                        "after attempt %d/%d.",
                        service,
                        attempt + 1,
                        provider_retry,
                    )
                    break

                if attempt < provider_retry - 1:
                    logger.debug(
                        "Retrying provider '%s' in %.1f seconds.",
                        service,
                        backoff,
                    )
                    time.sleep(backoff)

                continue

            except Exception:
                logger.exception(
                    "Unexpected exception from provider '%s'",
                    service,
                )

                break

    if order and len(unsupported_services) == len(order):
        raise LanguageNotSupportedError(
            "No enabled translation provider supports language pair "
            f"'{source_lang}' -> '{target_lang}'."
        )

    # A word can be the same in both languages. It is accepted when no service
    # has anything else to give. It is not saved in the cache or the memory,
    # so that a service turned on later can still give a better one.
    if (
        same_text_services
        and finished_services | unsupported_services >= set(order)
        and not HTMLDetector.contains_html(text)
    ):
        logger.info("'%s' is the same in '%s'", text, target_lang)
        save_translation_service(
            text, text, target_lang, source_lang, same_text_services[0]
        )
        return TranslationResult(
            translated_text=text,
            source=same_text_services[0],
            request_metadata=request,
        )

    failure = ServiceUnavailableError if answered else NoServiceAnsweredError

    if full_limits:
        if len(full_limits) + len(unsupported_services) < len(order):
            full_limits.append("The other services failed or timed out")

        raise failure(f"No service translated the text. {'. '.join(full_limits)}.")

    raise failure(
        f"All translation services failed or timed out "
        f"within {total_timeout}s."
    )


def _accept_unchanged_translation(
    text: str,
    translated: str,
    source_lang: str,
    target_lang: str,
) -> bool:
    """Validate a translation result.

    A translation that differs from the original is accepted as-is.
    The language-detection check is only applied when the translation
    is identical to the original — in that case the detection is used
    to decide whether the source and target are really the same
    language, or whether the provider simply returned the original
    unchanged. In the latter case the other services are asked first.
    """

    logger.info(
        "Checking translation result: '%s' -> '%s' (%s -> %s)",
        text,
        translated,
        source_lang,
        target_lang,
    )

    # If the translation differs from the original, accept it.
    # The provider did real work; language detection is not needed.
    if text.strip() != translated.strip():
        logger.info("Translation changed; accepting result.")
        return True

    # The translation is identical to the original.
    if source_lang == target_lang:
        logger.info("Source and target are identical; accepting result.")
        return True

    try:
        detections = detect_language(
            text,
            source_lang=source_lang,
            target_lang=target_lang,
        )

        logger.info(
            "Language detection for unchanged text '%s': %s",
            text,
            detections,
        )

        if not detections:
            logger.info("No language detections; rejecting result.")
            return False

        target_normalized = language_parser.normalize(
            target_lang
        )

        detected_languages = [
            language_parser.normalize(detection.language)
            for detection in detections
        ]

        logger.info(
            "Unchanged translation language check: "
            "target=%s (%s), detected=%s",
            target_lang,
            target_normalized,
            detected_languages,
        )

        return target_normalized in detected_languages

    except Exception as error:
        logger.debug(
            "Language detection failed for unchanged translation: %s",
            error,
            exc_info=True,
        )
        return False


# ---------------------------------------------------------------------------
# RAW TRANSLATION WRAPPER
# ---------------------------------------------------------------------------

def translate_text(
    text: str,
    target_lang: str,
    source_lang: str,
    use_cache: bool = True,
    mymemory_email: str | None = None,
    deepl_key: str | None = None,
    google_api_key: str | None = None,
    google_backup_api_key: str | None = None,
    papago_client_id: str | None = None,
    papago_client_secret: str | None = None,
    microsoft_api_key: str | None = None,
    yandex_api_key: str | None = None,
    local_api_key: str | None = None,
    max_retries: int | None = None,
    retry_delay: float | None = None,
    total_timeout: float = 30.0,
    placeholder_pattern: str | None = None,
    request: TranslationRequest | None = None,
    raise_on_language_not_supported: bool = False,
    raise_on_no_answer: bool = False,
) -> str | None:
    """Translate a text, or return None when it cannot be translated.

    The parameters are the same as in translate_text_with_metadata(), and
    raise_on_language_not_supported raises LanguageNotSupportedError instead
    of returning None. raise_on_no_answer raises NoServiceAnsweredError when
    no service can be used now.
    """

    try:
        result = translate_text_with_metadata(
            text=text,
            target_lang=target_lang,
            source_lang=source_lang,
            use_cache=use_cache,
            mymemory_email=mymemory_email,
            deepl_key=deepl_key,
            google_api_key=google_api_key,
            google_backup_api_key=google_backup_api_key,
            papago_client_id=papago_client_id,
            papago_client_secret=papago_client_secret,
            microsoft_api_key=microsoft_api_key,
            yandex_api_key=yandex_api_key,
            local_api_key=local_api_key,
            max_retries=max_retries,
            retry_delay=retry_delay,
            total_timeout=total_timeout,
            placeholder_pattern=placeholder_pattern,
            request=request,
        )

        return result.translated_text

    except LanguageNotSupportedError:
        logger.debug(
            "LanguageNotSupportedError caught in router, "
            "raise_on_language_not_supported=%s",
            raise_on_language_not_supported,
        )

        if raise_on_language_not_supported:
            raise

        return None

    except ServiceUnavailableError as error:
        if raise_on_no_answer and isinstance(error, NoServiceAnsweredError):
            raise

        logger.debug(
            "Translation failed for '%s...' (%s -> %s): %s",
            text[:50],
            source_lang,
            target_lang,
            error,
        )
        return None

    except Exception:
        logger.exception(
            "Unexpected translation error for '%s...'",
            text[:50],
        )
        return None
