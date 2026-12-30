"""
File: libretranslate.py — Detects the language of a text with LibreTranslate.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Local, LibreTranslate and LibreTranslateCommunity are the same program at
    different addresses. The addresses and the keys are the ones that are used
    in translating.

    The score is from 0 to 100. The server says "en" with the score 0 when it
    does not know the language, and guesses a short word with a small score. An
    answer below min_score is left out, so that the next service is asked.
"""

import json
import logging
import time
from collections.abc import Callable
from typing import Any, NamedTuple
from urllib.request import Request

from shl._version import __version__ as SHL_VERSION
from shl.config import get_config_value
from shl.engine.translation.exceptions import InvalidRequestError
from shl.engine.translation.providers.libretranslate import get_base_url, urlopen
from shl.engine.translation.providers.libretranslate_community.endpoints import (
    load_endpoints,
)
from shl.utils.env_loader import get_env_value
from shl.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    SafeHTTPError,
    read_limited_response,
)
from shl.utils.safe_local_http import safe_local_urlopen

from .base import LanguageDetectionProvider, LanguageDetectionResult

logger = logging.getLogger(__name__)

# The beginning of a long text is enough, and a server can have a limit.
MAX_CHARACTERS = 1000
DEFAULT_TIMEOUT = 10.0


class Server(NamedTuple):
    """How a service is reached."""

    get_addresses: Callable[[], list[str]]
    key_name: str
    urlopen: Callable[..., Any]


def _get_local_address() -> list[str]:
    url = get_config_value("providers.local.url")
    return [str(url).rstrip("/")] if url else []


def _get_libretranslate_address() -> list[str]:
    try:
        return [get_base_url()]
    except ValueError:
        return []


# The texts of Local must stay on this computer, so it has its own urlopen.
SERVERS = {
    "Local": Server(
        _get_local_address, "LOCAL_TRANSLATOR_API_KEY", safe_local_urlopen
    ),
    "LibreTranslate": Server(
        _get_libretranslate_address, "LIBRETRANSLATE_API_KEY", urlopen
    ),
    "LibreTranslateCommunity": Server(
        load_endpoints, "LIBRETRANSLATE_COMMUNITY_API_KEY", urlopen
    ),
}


def fetch_languages(service: str) -> list[str]:
    """Ask the servers of a service for the languages that they have."""
    codes: set[str] = set()

    for address in SERVERS[service].get_addresses():
        try:
            answer = _ask(service, f"{address}/languages", None, DEFAULT_TIMEOUT)
        except (OSError, ValueError, SafeHTTPError) as error:
            logger.debug("The languages of %s: %s", address, error)
            continue

        codes.update(
            item["code"].lower()
            for item in answer
            if isinstance(item, dict) and isinstance(item.get("code"), str)
        )

    return sorted(codes)


class LibreTranslateDetector(LanguageDetectionProvider):
    """Detects a language with the servers of one service.

    Args:
        service: Name of the service in the policy file.
        min_score: An answer with a lower score is not used. From 0 to 100.
    """

    def __init__(self, service: str, min_score: float = 0) -> None:
        self.service = service
        self.min_score = min_score
        self.addresses = SERVERS[service].get_addresses()

        if not self.addresses:
            raise ValueError(f"{service} has no address")

    @property
    def name(self) -> str:
        """Return the unique provider name."""
        return self.service.lower()

    def detect(
        self,
        text: str,
        source_lang: str | None = None,
        timeout: float | None = None,
    ) -> list[LanguageDetectionResult]:
        """Return the probable languages of the text, the best first.

        The list is empty if the server does not know the language well enough.
        The next server is asked only if one does not answer.

        Args:
            text: The text.
            source_lang: Not used.
            timeout: Seconds for all the servers together.
        """
        if not isinstance(text, str) or not text.strip():
            raise InvalidRequestError("Text must be a non-empty string.")

        payload = self.build_request(text)
        end = time.monotonic() + (DEFAULT_TIMEOUT if timeout is None else timeout)
        failure: Exception | None = None

        for address in self.addresses:
            remaining = end - time.monotonic()

            if remaining <= 0:
                break

            try:
                return self._read(
                    _ask(self.service, f"{address}/detect", payload, remaining)
                )
            except (OSError, ValueError, SafeHTTPError) as error:
                logger.debug("%s could not detect: %s", address, error)
                failure = error

        raise failure or TimeoutError(f"{self.service} did not answer in time")

    def build_request(
        self,
        text: str,
        source_lang: str | None = None,
    ) -> dict[str, Any]:
        """Return the request without the key."""
        return {"q": text[:MAX_CHARACTERS]}

    def _read(self, answer: list[Any]) -> list[LanguageDetectionResult]:
        results = []

        for item in answer:
            language = item.get("language") if isinstance(item, dict) else None
            score = item.get("confidence") if isinstance(item, dict) else None

            if not isinstance(language, str) or not isinstance(score, (int, float)):
                raise ValueError(f"{self.service} gave an unknown answer")

            # The score 0 means that the language is not known.
            if score > 0 and score >= self.min_score:
                results.append(
                    LanguageDetectionResult(language.lower(), float(score), self.name)
                )

        return results


def _ask(
    service: str, url: str, payload: dict[str, Any] | None, timeout: float
) -> list[Any]:
    """Send a request to a server of the service. The answer must be a list."""
    server = SERVERS[service]
    data = None

    if payload is not None:
        key = (get_env_value(server.key_name) or "").strip()
        data = json.dumps(payload | ({"api_key": key} if key else {})).encode()

    request = Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": f"SHL-Client/{SHL_VERSION}",
            "Accept": "application/json",
        },
        method="GET" if data is None else "POST",
    )

    with server.urlopen(request, timeout=timeout) as response:
        answer = json.loads(read_limited_response(response, MAX_RESPONSE_BYTES))

    if not isinstance(answer, list):
        raise ValueError(f"{service} gave an unknown answer")

    return answer
