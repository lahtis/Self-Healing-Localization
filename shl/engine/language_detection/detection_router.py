"""
File: shl/engine/language_detection/detection_router.py — Policy-aware
routing for SHL language detection.
Author: Tuomas Lähteenmäki
Version: 0.3.1
License: MIT
"""

import logging
import time

from shl.config.policy_manager import ConfigManager
from shl.engine.errors import ErrorParser
from shl.engine.errors.codes import (
    INVALID_RESPONSE,
    QUOTA_EXCEEDED,
    SERVICE_UNAVAILABLE,
    UNKNOWN_ERROR,
)
from shl.engine.errors.models import NormalizedError
from shl.engine.errors.providers import DEEPL, DETECTLANGUAGE
from shl.engine.translation.language_models.services import SERVICES
from shl.engine.translation.language_models.settings import (
    ModelError,
    ModelLimitError,
    ModelServiceError,
)
from shl.language_parser import LanguageParser

from .provider_cache import get_languages
from .providers.base import (
    LanguageDetectionProvider,
    LanguageDetectionResult,
)
from .providers.deepl import (
    DeepLDetectionAdapter,
)
from .providers.detect_language import (
    DetectLanguageAdapter,
)
from .providers.language_model import LanguageModelDetector

logger = logging.getLogger(__name__)

_language_parser = LanguageParser()

# The names of the language models in the policy file.
_LANGUAGE_MODEL_NAMES = {name.lower(): name for name in SERVICES}


# ---------------------------------------------------------------------------
# POLICY MANAGER INITIALIZATION
# ---------------------------------------------------------------------------

_policy: ConfigManager | None

try:
    _policy = ConfigManager()
    _USE_POLICY = True
    logger.info(
        "PolicyManager loaded from %s",
        _policy.path,
    )
except Exception as error:
    _USE_POLICY = False
    _policy = None
    logger.warning(
        "PolicyManager failed to load: %s",
        error,
    )


# ---------------------------------------------------------------------------
# PROVIDER PRIORITY
# ---------------------------------------------------------------------------

def get_provider_priority() -> list[str]:
    """Return the services that the user has turned on, in order.

    They have `detection_enabled` and a `detection_priority` in the policy. If
    there are none, or the policy cannot be read, no service is used, because
    the text would be sent to a service that the user has not chosen.
    """

    if _USE_POLICY and _policy is not None:
        return [name.lower() for name in _policy.get_available_detection_providers()]

    return []


# ---------------------------------------------------------------------------
# POLICY PROVIDER NAME
# ---------------------------------------------------------------------------

def _get_policy_provider_name(provider_name: str) -> str:
    """Resolve a provider name to its canonical policy name."""

    if provider_name.lower() in _LANGUAGE_MODEL_NAMES:
        return _LANGUAGE_MODEL_NAMES[provider_name.lower()]

    if _USE_POLICY and _policy is not None:
        config = _policy.get()
        providers = config.get("providers", {})

        if not isinstance(providers, dict):
            return provider_name

        for name in providers:
            if name.lower() == provider_name.lower():
                return str(name)

    return provider_name


# ---------------------------------------------------------------------------
# PROVIDER TIMEOUT
# ---------------------------------------------------------------------------

def get_provider_timeout(provider_name: str) -> float:
    """Get provider timeout (seconds) from policy or default."""

    if _USE_POLICY and _policy is not None:
        policy_name = _get_policy_provider_name(provider_name)
        return _policy.get_timeout(policy_name, default=10.0)

    return 10.0


# ---------------------------------------------------------------------------
# PROVIDER RETRY
# ---------------------------------------------------------------------------

def get_provider_retry(provider_name: str) -> int:
    """Get provider retry count from policy or default."""

    if _USE_POLICY and _policy is not None:
        policy_name = _get_policy_provider_name(provider_name)
        value = _policy.get_retry(policy_name, default=0)
        if isinstance(value, int) and value >= 0:
            return value
        return 0

    return 0


def get_provider_retry_delay(provider_name: str) -> float:
    """Get provider retry delay (seconds) from policy or default."""

    if _USE_POLICY and _policy is not None:
        policy_name = _get_policy_provider_name(provider_name)
        value = _policy.get_retry_delay(policy_name, default=0.0)
        if isinstance(value, (int, float)) and value >= 0:
            return float(value)
        return 0.0

    return 0.0


# ---------------------------------------------------------------------------
# ERROR PARSER
# ---------------------------------------------------------------------------

def _get_error_parser(provider_name: str) -> ErrorParser:
    """Create an error parser using the provider error definition."""

    provider_name = provider_name.lower()

    if provider_name == "detectlanguage":
        return ErrorParser(
            provider=provider_name,
            config=DETECTLANGUAGE,
        )

    if provider_name == "deepl":
        return ErrorParser(
            provider=provider_name,
            config=DEEPL,
        )

    return ErrorParser(provider=provider_name)


def _make_model_error(service: str, error: ModelError) -> NormalizedError:
    """Return the error of a language model in the common form."""
    temporary = isinstance(error, ModelServiceError) and error.temporary

    if isinstance(error, ModelLimitError):
        code = QUOTA_EXCEEDED
    elif temporary:
        code = SERVICE_UNAVAILABLE
    elif isinstance(error, ModelServiceError):
        code = UNKNOWN_ERROR
    else:
        code = INVALID_RESPONSE

    return NormalizedError(
        code=code,
        provider=service,
        message=str(error),
        temporary=temporary,
        retryable=temporary,
    )


# ---------------------------------------------------------------------------
# PROVIDER FACTORY
# ---------------------------------------------------------------------------

def _create_provider(provider_name: str) -> LanguageDetectionProvider:
    """Create a language detection provider adapter."""

    if provider_name == "detectlanguage":
        return DetectLanguageAdapter()

    if provider_name == "deepl":
        return DeepLDetectionAdapter()

    if provider_name in _LANGUAGE_MODEL_NAMES:
        name = _LANGUAGE_MODEL_NAMES[provider_name]
        return LanguageModelDetector(
            name, _policy.get_provider(name) if _policy is not None else {}
        )

    raise ValueError(
        f"Unsupported language detection provider: {provider_name}"
    )


# ---------------------------------------------------------------------------
# LANGUAGES OF THE SERVICES
# ---------------------------------------------------------------------------

def can_detect(service: str, language: str) -> bool:
    """Return False if the service tells its languages and this is not one.

    The script makes no difference, because the services do not always tell it.
    """
    codes = get_languages(service)

    if not codes:
        return True

    try:
        identity = _language_parser.normalize(language)
    except ValueError:
        return True

    return bool(_language_parser.match_code(identity, codes)) or any(
        _is_same_language(code, identity) for code in codes
    )


def _is_same_language(code: str, identity: str) -> bool:
    try:
        return _language_parser.normalize(code) == identity
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# LANGUAGE DETECTION
# ---------------------------------------------------------------------------

def detect_language(
    text: str,
    source_lang: str | None = None,
    total_timeout: float = 30.0,
    target_lang: str | None = None,
) -> list[LanguageDetectionResult]:
    """Detect the language of a text with the first service that succeeds.

    The order of the services, the timeouts and the retries come from the
    policy.

    Args:
        text: The text.
        source_lang: Language that the text probably is. DeepL needs it.
        total_timeout: Seconds for all the services together.
        target_lang: Language that you want to compare with the text. A
            service that does not have it is not asked.

    Raises:
        ValueError: The text is empty or is not a string.
        RuntimeError: No service is on or has target_lang, or all of them
            failed.

    Example:
        for result in detect_language("Hyvää huomenta"):
            print(result)
    """

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Text must be a non-empty string.")

    order = get_provider_priority()

    # Distinguish "no providers configured" from "all providers
    # failed". The generic error at the end is misleading when the
    # policy has no detection providers enabled at all.
    if not order:
        raise RuntimeError(
            "No language detection providers are enabled. "
            "Set `detection_enabled: true` on at least one provider "
            "or language model in shl-policy-config.json."
        )

    if target_lang:
        # A useless question would still use the limits of the service.
        order = [service for service in order if can_detect(service, target_lang)]

        if not order:
            raise RuntimeError(
                f"No language detection provider that is on has the language '{target_lang}'."
            )

    logger.info(
        "Language detection provider order: %s",
        order,
    )

    start_time = time.time()

    for service in order:
        if time.time() - start_time >= total_timeout:
            break

        provider_timeout = get_provider_timeout(service)
        retry_count = get_provider_retry(service)
        retry_delay = get_provider_retry_delay(service)

        parser = _get_error_parser(service)

        # Create the adapter once per provider — construction failures
        # are not retryable.
        try:
            adapter = _create_provider(service)
        except Exception as exception:
            logger.warning(
                "Could not instantiate language detection provider "
                "'%s': %s",
                service,
                exception,
            )
            continue

        for attempt in range(retry_count + 1):
            remaining = total_timeout - (time.time() - start_time)
            if remaining <= 0:
                break

            timeout = min(provider_timeout, remaining)

            try:
                logger.debug(
                    "Language detection using provider '%s' "
                    "(attempt %d/%d, timeout=%s).",
                    service,
                    attempt + 1,
                    retry_count + 1,
                    timeout,
                )

                results = adapter.detect(
                    text,
                    source_lang=source_lang,
                    timeout=timeout,
                )

                if results:
                    return results

                # Empty result = the provider answered but found no
                # language. This is not a transient failure, so do
                # not retry — move on to the next provider.
                logger.debug(
                    "Provider '%s' returned no detections; "
                    "trying next provider.",
                    service,
                )
                break

            except Exception as exception:
                # Broad on purpose: a provider failure of any kind
                # must not crash the router. Known transport and
                # HTTP errors are normalized by the parser.
                http_status = getattr(exception, "status_code", None)
                if not isinstance(http_status, int):
                    http_status = getattr(exception, "code", None)
                if not isinstance(http_status, int):
                    http_status = None

                if isinstance(exception, ModelError):
                    normalized_error: NormalizedError | None = _make_model_error(
                        service, exception
                    )
                else:
                    normalized_error = parser.parse(
                        exception=exception,
                        http_status=http_status,
                    )

                if normalized_error is None:
                    logger.warning(
                        "Language detection provider '%s' failed "
                        "(attempt %d/%d): unparsed exception %s",
                        service,
                        attempt + 1,
                        retry_count + 1,
                        type(exception).__name__,
                    )
                    break

                logger.warning(
                    "Language detection provider '%s' failed "
                    "(attempt %d/%d): %s",
                    service,
                    attempt + 1,
                    retry_count + 1,
                    normalized_error,
                )

                if (
                    normalized_error.retryable
                    and attempt < retry_count
                ):
                    if retry_delay > 0:
                        time.sleep(retry_delay)

                    logger.info(
                        "Retrying language detection provider '%s' "
                        "(retry %d/%d).",
                        service,
                        attempt + 1,
                        retry_count,
                    )
                    continue

                break

    raise RuntimeError(
        "All language detection providers failed or timed out."
    )
