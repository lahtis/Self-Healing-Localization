"""
File: shl/engine/translation/providers/mymemory.py
Author: Tuomas Lähteenmäki
Version: 0.3.1
License: MIT
Description: Robust translation provider adapter for the MyMemory
API. Handles optional email-based quota enhancement, optional private
translation memory access, registry validation, and security checks
for suspicious output. Max allowed query: 500 chars.

All outbound HTTP goes through safe_urlopen for SSRF prevention,
redirect validation, and response size limits.
"""

import json
import logging
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request

from shl._version import __version__ as SHL_VERSION
from shl.utils.env_loader import get_env_value, mask_api_key
from shl.utils.safe_http import safe_urlopen as urlopen
from shl.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    SafeHTTPError,
    read_limited_response,
)

from ...errors.parser import ErrorParser
from ...errors.providers import MYMEMORY
from ..exceptions import (
    InvalidRequestError,
    LanguageNotSupportedError,
    NoTranslationError,
    ProviderAccessError,
    RateLimitExceededError,
    ServiceUnavailableError,
    TranslationError,
    UnchangedTranslationError,
)
from ..metadata import TranslationRequest
from .base import TranslationProvider
from .mymemory_registry import MyMemoryRegistry

logger = logging.getLogger(__name__)


MYMEMORY_TIMEOUT = 10

# The match (0-1) that MyMemory gives to its machine translations. A lower
# match is a stored translation of another text, such as "Save" for
# "Save changes". Measured in docs/en/development/service_languages.md.
MIN_MATCH = 0.85
MYMEMORY_DEFAULT_URL = "https://api.mymemory.translated.net/get"


# Shared registry instance, so runtime pair blacklist survives adapter
# recreation.
_registry = MyMemoryRegistry()


class MyMemoryAdapter(TranslationProvider):
    """MyMemory translation adapter.

    Supports:
    - source and target language selection
    - optional email for increased quota
    - optional API key for private translation memory
    - Bearer authentication for API key access
    - runtime language-pair registry
    - security checks for suspicious output
    """

    def __init__(
        self,
        email: str | None = None,
        api_key: str | None = None,
        cache_ttl: float | None = None,
        registry: MyMemoryRegistry | None = None,
    ):
        """Initialize the MyMemory adapter.

        Email and API key are both optional. If omitted, they are
        read from the SHL environment configuration.

        Registry is optional. If omitted, the shared module-level
        registry is used.
        """
        self.email = email or get_env_value("MYMEMORY_EMAIL", "")
        self.api_key = api_key or get_env_value("MYMEMORY_API_KEY", "")

        if self.email:
            self.email = self.email.strip()

        if self.api_key:
            self.api_key = self.api_key.strip()

        # Use the supplied registry or the shared module-level one.
        self.registry = registry or _registry

        if cache_ttl is not None:
            self.registry.cache_ttl = cache_ttl

        self.error_parser = ErrorParser(
            provider=self.name,
            config=MYMEMORY,
        )

        logger.debug(
            "MyMemoryAdapter initialized "
            "(email_configured=%s, api_key=%s)",
            bool(self.email),
            mask_api_key(self.api_key),
        )

    @property
    def name(self) -> str:
        return "mymemory"

    @property
    def supported_features(self) -> list[str]:
        return []

    def translate(self, request: TranslationRequest) -> str:
        """Translate text using the MyMemory API."""

        source = (request.source_lang or "").lower().strip()
        target = request.target_lang.lower().strip()

        # Fast-fail using the registry.
        if not self.registry.is_pair_supported(source, target):
            raise LanguageNotSupportedError(
                f"MyMemory: language pair '{source}|{target}' is not "
                "supported or is temporarily blocked."
            )

        payload = self.build_request(request)

        try:
            return self._call_api(payload)

        except LanguageNotSupportedError:
            self.registry.mark_pair_unsupported(source, target)
            raise

    def build_request(
        self,
        request: TranslationRequest,
    ) -> dict[str, Any]:
        """Build the MyMemory API request."""

        source = (request.source_lang or "").lower().strip()
        target = request.target_lang.lower().strip()

        # Explicit annotation is required because the payload mixes
        # str values with optional fields.
        payload: dict[str, Any] = {
            "q": request.text,
            "langpair": f"{source}|{target}",
        }

        # Optional email. MyMemory can use this to provide a higher
        # request quota.
        if self.email:
            payload["de"] = self.email

        # Optional API key. The key is used for private translation
        # memory access and is sent through the Authorization header.
        if self.api_key:
            payload["key"] = self.api_key

        return payload

    def _call_api(self, payload: dict[str, Any]) -> str:
        """Call the MyMemory API with the built GET request.

        The optional email is sent as the ``de`` query parameter.
        The optional API key is sent using Bearer authentication and
        is never included in the URL.
        """
        try:
            query_params = {
                "q": payload["q"],
                "langpair": payload["langpair"],
            }

            if payload.get("de"):
                query_params["de"] = payload["de"]

            url = (
                f"{MYMEMORY_DEFAULT_URL}?"
                f"{urlencode(query_params)}"
            )

            headers = {
                "User-Agent": f"SHL-Client/{SHL_VERSION}",
                "Accept": "application/json",
            }

            # Use Bearer authentication for private translation
            # memory access.
            if payload.get("key"):
                headers["Authorization"] = (
                    f"Bearer {payload['key']}"
                )

            # Never log the complete URL because it may contain
            # user-provided text and the optional email address.
            logger.debug(
                "MyMemory request: langpair=%s, "
                "email_configured=%s, api_key_configured=%s",
                payload["langpair"],
                bool(payload.get("de")),
                bool(payload.get("key")),
            )

            request = Request(
                url,
                headers=headers,
                method="GET",
            )

            with urlopen(
                request,
                timeout=MYMEMORY_TIMEOUT,
            ) as response:
                raw = read_limited_response(
                    response,
                    MAX_RESPONSE_BYTES,
                )
                response_data = json.loads(raw.decode("utf-8"))

            if not isinstance(response_data, dict):
                raise TranslationError(
                    "MyMemory returned an invalid response payload."
                )

            response_status = response_data.get("responseStatus")
            response_details = response_data.get("responseData", {})

            if not isinstance(response_details, dict):
                raise TranslationError(
                    "MyMemory returned an invalid responseData "
                    "payload."
                )

            quota_reached = response_data.get(
                "quotaReached",
                False,
            )
            response_warning = response_details.get("warning", "")

            # --- QUOTA / RATE LIMIT ---

            if (
                quota_reached
                or "quota" in str(response_warning).lower()
            ):
                raise RateLimitExceededError(
                    f"MyMemory: quota reached: {response_warning}"
                )

            # --- STATUS HANDLING ---

            if response_status != 200:
                normalized = self.error_parser.parse(
                    response_data,
                    http_status=response_status,
                )

                if normalized is not None:
                    raise self._map_normalized_error(normalized)

                raise TranslationError(
                    f"MyMemory: unexpected status {response_status}"
                )

            translated = response_details.get("translatedText")

            try:
                match_quality = float(
                    response_details.get("match", 0)
                )
            except (TypeError, ValueError):
                match_quality = 0.0

            # --- SECURITY CHECKS ---

            # 1. Empty or unchanged output.
            if (
                not isinstance(translated, str)
                or not translated.strip()
            ):
                raise NoTranslationError(
                    "MyMemory returned empty text."
                )

            if translated.strip() == payload["q"].strip():
                raise UnchangedTranslationError(
                    "MyMemory returned unchanged text."
                )

            # 2. A translation of another text.
            if match_quality < MIN_MATCH:
                raise NoTranslationError(
                    "MyMemory returned the translation of another text "
                    f"(match {match_quality})."
                )

            # 3. Suspiciously short output.
            if len(translated) < 3 and len(payload["q"]) > 20:
                raise TranslationError(
                    "MyMemory returned suspiciously short output."
                )

            logger.debug(
                "MyMemory translation successful "
                "(match=%s, private_memory=%s)",
                match_quality,
                bool(payload.get("key")),
            )
            return translated

        # safe_urlopen converts urllib's HTTPError and URLError into
        # SafeHTTPError before they leave the safe layer. The HTTP
        # status and response body are preserved on the error object.
        except SafeHTTPError as error:
            if error.status_code is None:
                # Transport-level failure, no HTTP status.
                normalized = self.error_parser.parse(
                    {},
                    exception=error,
                )
                raise self._map_normalized_error(normalized) from error

            normalized = self.error_parser.parse(
                error.response_body,
                http_status=error.status_code,
            )

            if normalized is None:
                raise TranslationError(
                    f"MyMemory HTTP {error.status_code}"
                ) from error

            raise self._map_normalized_error(normalized) from error

        except TimeoutError as error:
            normalized = self.error_parser.parse(
                {},
                exception=error,
            )
            raise self._map_normalized_error(normalized) from error

        except OSError as error:
            normalized = self.error_parser.parse(
                {},
                exception=error,
            )
            raise self._map_normalized_error(normalized) from error

        except (
            RateLimitExceededError,
            ServiceUnavailableError,
            LanguageNotSupportedError,
            ProviderAccessError,
            InvalidRequestError,
            TranslationError,
        ):
            raise

        except json.JSONDecodeError as error:
            raise TranslationError(
                "MyMemory returned invalid JSON"
            ) from error

        except Exception as error:
            raise TranslationError(
                f"MyMemory unexpected error: "
                f"{type(error).__name__}: {error}"
            ) from error

    @staticmethod
    def _map_normalized_error(error) -> Exception:
        """Map a normalized SHL error to existing adapter exceptions.

        Unlike most adapters, this returns an exception instead of
        raising it. The caller decides when to raise.
        """
        if error.code == "RATE_LIMIT_EXCEEDED":
            return RateLimitExceededError(
                error.message or "MyMemory rate limit exceeded."
            )

        if error.code == "QUOTA_EXCEEDED":
            return RateLimitExceededError(
                error.message or "MyMemory quota exceeded."
            )

        if error.code in {
            "TIMEOUT",
            "SERVICE_UNAVAILABLE",
        }:
            return ServiceUnavailableError(
                error.message or "MyMemory service unavailable."
            )

        if error.code in {
            "AUTH_FAILED",
            "AUTH_EXPIRED",
            "AUTH_BLOCKED",
            "ACCESS_DENIED",
        }:
            return ProviderAccessError(
                error.message or "MyMemory access denied."
            )

        if error.code in {
            "LANG_UNSUPPORTED",
            "LANG_PAIR_UNSUPPORTED",
        }:
            return LanguageNotSupportedError(
                error.message or "MyMemory language is not supported."
            )

        if error.code in {
            "INVALID_REQUEST",
            "TEXT_TOO_LONG",
            "REQUEST_TOO_LONG",
            "METHOD_NOT_ALLOWED",
        }:
            return InvalidRequestError(
                error.message or "MyMemory request is invalid."
            )

        return TranslationError(
            error.message or "MyMemory translation failed."
        )
