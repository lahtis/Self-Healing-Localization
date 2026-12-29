"""
File: shl/engine/translation/provider_cache.py
Author: Tuomas Lähteenmäki
Version: 0.3.2
License: MIT
Description:
    Provider language support and cache.

    Checks the language support of service providers and saves it to
    the cache. LibreTranslate Community endpoints are loaded from the
    shared endpoint resolver, which honours the user override file.

    All outbound HTTP goes through safe_urlopen for SSRF prevention,
    redirect validation, and response size limits.

    The local provider's languages are read from the existing
    local_languages_cache.json so that get_provider_code() can
    resolve local language codes the same way it resolves the others.

    This module is imported during SHL startup and may use the network,
    because a list that is missing or too old is fetched then. See
    shl/utils/language_lists.py.

    A single unreachable or misbehaving provider must not break the
    whole cache. Each provider fetch is isolated and returns a safe
    empty result on failure.
"""

import json
import logging
import os
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, TypeGuard
from urllib.request import Request

from shl.config import get_config_value
from shl.utils.env_loader import get_env_value
from shl.utils.language_lists import ListSource, refresh
from shl.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    SafeHTTPError,
    read_limited_response,
)

from .providers.libretranslate import get_base_url, urlopen
from .providers.libretranslate_community.endpoints import (
    load_endpoints,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# PATHS
# ---------------------------------------------------------------------------

SHL_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = SHL_DIR.parent
CACHE_FILE = Path.home() / ".cache" / "shl" / "languages_cache.json"
LOCAL_CACHE_FILE = Path.home() / ".cache" / "shl" / "local_languages_cache.json"
PM_FILE = SHL_DIR / "data" / "papago_mymemory.json"


# ---------------------------------------------------------------------------
# LOCAL PROVIDER
# ---------------------------------------------------------------------------

def fetch_local() -> list[str]:
    """Read the local provider's supported languages.

    Reads the existing local_languages_cache.json (written by
    local_languages_cache.py) so the local provider's language list
    is available in the shared languages_cache.json without
    duplicating the fetch logic or creating a circular import.

    Returns an empty list when the cache is missing or malformed.
    """

    if not LOCAL_CACHE_FILE.exists():
        logger.debug(
            "Local languages cache not found: %s",
            LOCAL_CACHE_FILE,
        )
        return []

    try:
        with LOCAL_CACHE_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to read local languages cache '%s': %s",
            LOCAL_CACHE_FILE,
            exc,
        )
        return []

    if not isinstance(data, dict):
        logger.warning(
            "Invalid local languages cache format: %s",
            LOCAL_CACHE_FILE,
        )
        return []

    languages = data.get("languages")

    if not isinstance(languages, list):
        logger.warning(
            "Local languages cache missing 'languages' list: %s",
            LOCAL_CACHE_FILE,
        )
        return []

    codes = [
        code.strip().lower()
        for code in languages
        if isinstance(code, str) and code.strip()
    ]

    logger.debug(
        "Local provider: %d languages from cache",
        len(codes),
    )

    return sorted(set(codes))


# ---------------------------------------------------------------------------
# CACHE & FETCHERS
# ---------------------------------------------------------------------------

def load_cache() -> dict:
    """Load the saved lists and fetch the ones that are missing or old.

    Calls load_endpoints() first so the user's editable endpoint
    template exists even when the language cache is already present.
    This avoids fetching the languages just to expose the endpoint
    configuration.
    """

    load_endpoints()

    cache = _read_cache()
    changed = _add_saved_lists(cache["providers"])

    if refresh(cache, _sources()) or changed:
        try:
            _write_cache(cache)
        except OSError:
            # Already logged. The lists are used without saving them.
            pass

    return cache


def _read_cache() -> dict[str, Any]:
    """Read the saved lists, or a backup of them if the file is broken."""

    if CACHE_FILE.exists():
        try:
            with CACHE_FILE.open("r", encoding="utf-8") as file:
                data = json.load(file)

            if _is_valid(data):
                return data

            logger.warning(
                "Cache file %s has unexpected structure.",
                CACHE_FILE,
            )

        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "Cache file %s is corrupted: %s",
                CACHE_FILE,
                exc,
            )

        # Backup with timestamp, then try to restore from it
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = CACHE_FILE.with_suffix(f".json.{timestamp}.bak")

        try:
            shutil.copy2(CACHE_FILE, backup)
            logger.info("Corrupted cache backed up to %s", backup)
        except OSError:
            pass

        # Try to restore from the most recent valid backup
        for candidate in sorted(
            CACHE_FILE.parent.glob("languages_cache.json.*.bak"),
            reverse=True,
        ):
            try:
                with candidate.open("r", encoding="utf-8") as file:
                    data = json.load(file)
                if _is_valid(data):
                    logger.warning(
                        "Restored cache from backup %s",
                        candidate,
                    )
                    return data
            except (json.JSONDecodeError, OSError):
                continue

    return {"providers": {}}


def _is_valid(data: object) -> TypeGuard[dict[str, Any]]:
    """Return True if the data has the lists of the providers."""
    return isinstance(data, dict) and isinstance(data.get("providers"), dict)


def _has_key(name: str) -> Callable[[], bool]:
    """Return a function that tells if an API key is set."""
    return lambda: bool(get_env_value(name))


def _has_libretranslate_address() -> bool:
    try:
        return bool(get_base_url())
    except ValueError:
        return False


def _sources() -> dict[str, ListSource]:
    """Return the services that are asked for their languages."""
    return {
        "microsoft_translator": ListSource(
            fetch_microsoft_translator, lambda: True
        ),
        "libretranslate": ListSource(
            fetch_libretranslate, _has_libretranslate_address
        ),
        "libretranslate_community": ListSource(
            fetch_community, lambda: bool(load_endpoints())
        ),
        "deepl": ListSource(fetch_deepl, _has_key("DEEPL_API_KEY")),
        "yandex": ListSource(
            fetch_yandex_translator, _has_key("YANDEX_API_KEY")
        ),
        "google": ListSource(fetch_google, _has_key("GOOGLE_API_KEY")),
    }


def _add_saved_lists(providers: dict[str, Any]) -> bool:
    """Add the lists that are in files on this computer.

    Papago and MyMemory come with SHL, and local_languages_cache.py takes
    care of the age of the local list. Returns True if a list changed.
    """
    static = load_papago_mymemory()
    lists = {
        "papago": sorted(code.lower() for code in static.get("papago", [])),
        "mymemory_iso_639_1": sorted(
            code.lower() for code in static.get("mymemory_iso_639_1", [])
        ),
        "local": fetch_local(),
    }
    changed = False

    for name, languages in lists.items():
        # An empty list does not replace the saved one.
        if name not in providers or (languages and languages != providers[name]):
            providers[name] = languages
            changed = True

    return changed


def fetch_json(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    data: dict | None = None,
) -> dict | list | None:
    """Fetch JSON data using the specified HTTP method.

    Uses safe_urlopen so every fetch goes through the safe HTTP layer.

    Returns:
        The parsed JSON payload (dict or list) on success.
        None if the response body is not valid JSON or is a scalar.

    Raises:
        SafeHTTPError on security or transport failures.
        OSError on low-level socket failures.

    Community LibreTranslate instances sometimes return HTML error
    pages (Cloudflare, rate limit, 404) instead of JSON. Treating
    those as "no data" is friendlier than crashing the entire cache
    generation.
    """

    request_headers = (
        dict(headers)
        if headers
        else {"User-Agent": "SHL-Client"}
    )

    request_data = None

    if data is not None:
        request_data = json.dumps(data).encode("utf-8")

        request_headers.setdefault(
            "Content-Type",
            "application/json",
        )

    request = Request(
        url,
        data=request_data,
        headers=request_headers,
        method=method.upper(),
    )

    with urlopen(request, timeout=10) as response:
        raw = read_limited_response(response, MAX_RESPONSE_BYTES)

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.debug(
            "Response from %s is not valid JSON: %s",
            url,
            exc,
        )
        return None

    if not isinstance(parsed, (dict, list)):
        logger.debug(
            "Response from %s is not a JSON object or array (got %s).",
            url,
            type(parsed).__name__,
        )
        return None

    return parsed


def fetch_community() -> list[str]:
    """Fetch the languages of all LibreTranslate Community endpoints.

    The addresses come from ~/.config/shl/libretranslate_endpoints.json.
    They are not stored with the languages.
    """
    codes: set[str] = set()

    for endpoint in load_endpoints():
        try:
            codes.update(fetch_libretranslate_community(endpoint))
        except (OSError, SafeHTTPError) as exc:
            logger.warning(
                "LibreTranslate Community language fetch failed "
                "for endpoint %s: %s",
                endpoint,
                exc,
            )

    return sorted(codes)


def _write_cache(cache: dict[str, Any]) -> None:
    """Write the lists atomically."""

    CACHE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    tmp_path = CACHE_FILE.with_suffix(".json.tmp")

    try:
        with tmp_path.open("w", encoding="utf-8") as file:
            json.dump(
                cache,
                file,
                indent=4,
                ensure_ascii=False,
            )
            file.flush()
            os.fsync(file.fileno())

        os.replace(tmp_path, CACHE_FILE)

    except OSError as error:
        logger.error(
            "Failed to write provider cache %s: %s",
            CACHE_FILE,
            error,
        )
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


# ---------------------------------------------------------------------------
# DEEPL
# ---------------------------------------------------------------------------

def fetch_deepl() -> list:
    """Fetch supported language codes from DeepL."""

    api_key = get_env_value("DEEPL_API_KEY")

    if not api_key:
        logger.info("DeepL: API key not found")
        return []

    api_key = api_key.strip()

    if api_key.endswith(":fx"):
        base_url = "https://api-free.deepl.com"
    else:
        base_url = "https://api.deepl.com"

    try:
        request = Request(
            f"{base_url}/v3/languages?resource=translate_text",
            headers={
                "Authorization": f"DeepL-Auth-Key {api_key}",
                "User-Agent": "SHL-Client",
                "Accept": "application/json",
            },
            method="GET",
        )

        with urlopen(request, timeout=10) as response:
            raw = read_limited_response(
                response,
                MAX_RESPONSE_BYTES,
            )

        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error(
                "DeepL language fetch failed: response is not JSON"
            )
            return []

        if not isinstance(data, list):
            logger.error(
                "DeepL language fetch failed: unexpected response shape"
            )
            return []

        languages = sorted(
            lang["lang"].lower()
            for lang in data
            if isinstance(lang, dict) and lang.get("lang")
        )

        logger.info(
            "DeepL: received %d languages",
            len(languages),
        )

        return languages

    except (OSError, SafeHTTPError) as exc:
        logger.error(
            "DeepL language fetch failed: %s",
            exc,
        )
        return []


# ---------------------------------------------------------------------------
# GOOGLE
# ---------------------------------------------------------------------------

def fetch_google() -> list:
    """Fetch supported Google languages. Needs an API key."""

    api_key = get_env_value("GOOGLE_API_KEY")

    if not api_key:
        return []

    response = fetch_json(
        "https://translation.googleapis.com/language/translate/v2/languages",
        headers={
            "User-Agent": "SHL-Client",
            "X-Goog-Api-Key": api_key.strip(),
        },
    )

    data = response.get("data") if isinstance(response, dict) else None
    languages = data.get("languages") if isinstance(data, dict) else None

    return sorted(
        language["language"]
        for language in languages or []
        if isinstance(language, dict) and language.get("language")
    )


# ---------------------------------------------------------------------------
# MICROSOFT
# ---------------------------------------------------------------------------

def fetch_microsoft_translator() -> dict:
    """Fetch supported languages from Microsoft Translator."""

    data = fetch_json(
        "https://api.cognitive.microsofttranslator.com/languages"
        "?api-version=3.0"
    )

    if not isinstance(data, dict):
        return {}

    translation = data.get("translation", {})

    if not isinstance(translation, dict):
        return {}

    return {
        code.lower(): info["name"]
        for code, info in translation.items()
        if isinstance(info, dict) and info.get("name")
    }


# ---------------------------------------------------------------------------
# LIBRETRANSLATE
# ---------------------------------------------------------------------------

def fetch_libretranslate() -> dict:
    """Fetch supported languages from LibreTranslate."""

    try:
        base_url = get_base_url()
    except ValueError as error:
        logger.debug("No LibreTranslate languages: %s", error)
        return {}

    languages = fetch_json(f"{base_url}/languages")

    if not isinstance(languages, list):
        return {}

    return {
        lang["code"].lower(): lang["name"]
        for lang in languages
        if isinstance(lang, dict)
        and lang.get("code")
        and lang.get("name")
    }


# ---------------------------------------------------------------------------
# LIBRETRANSLATE COMMUNITY
# ---------------------------------------------------------------------------

def fetch_libretranslate_community(
    endpoint: str,
) -> dict:
    """Fetch supported languages from one LibreTranslate Community
    endpoint.

    Returns an empty dict when the endpoint is unreachable or does
    not return a JSON language list.
    """

    url = f"{endpoint.rstrip('/')}/languages"

    data = fetch_json(url)

    if not isinstance(data, list):
        logger.debug(
            "LibreTranslate Community endpoint %s did not return a "
            "language list (got %s).",
            endpoint,
            type(data).__name__,
        )
        return {}

    languages: dict[str, str] = {}

    for lang in data:
        if not isinstance(lang, dict):
            continue

        code = lang.get("code")
        name = lang.get("name")

        if not isinstance(code, str):
            continue

        if not isinstance(name, str):
            continue

        code = code.strip().lower()

        if not code:
            continue

        languages[code] = name

    logger.debug(
        "LibreTranslate Community endpoint %s: received %d languages",
        endpoint,
        len(languages),
    )

    return languages


# ---------------------------------------------------------------------------
# YANDEX
# ---------------------------------------------------------------------------

def fetch_yandex_translator() -> dict:
    """Fetch supported Yandex languages. Needs an API key."""

    api_key = get_env_value("YANDEX_API_KEY")
    folder_id = get_config_value("providers.yandex.folder_id")

    if not api_key:
        return {}

    data = {}

    if folder_id:
        data["folderId"] = folder_id

    try:
        response = fetch_json(
            "https://translate.api.cloud.yandex.net/translate/v2/languages",
            method="POST",
            headers={
                "Authorization": f"Api-Key {api_key}",
            },
            data=data,
        )

        if isinstance(response, dict):
            languages = response.get("languages", [])

            if languages:
                return {
                    lang["code"].lower(): lang.get(
                        "name",
                        lang["code"],
                    )
                    for lang in languages
                    if isinstance(lang, dict) and lang.get("code")
                }

    except (OSError, SafeHTTPError):
        pass

    return {}


# ---------------------------------------------------------------------------
# PAPAGO / MYMEMORY
# ---------------------------------------------------------------------------

def load_papago_mymemory(
    path: Path = PM_FILE,
) -> dict:
    """Load Papago and MyMemory language data from the JSON file."""

    if not path.exists():
        return {
            "papago": [],
            "mymemory_iso_639_1": [],
        }

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, dict):
            return data

        logger.warning(
            "%s does not contain a JSON object; using empty defaults.",
            path,
        )

    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Unable to read %s: %s",
            path,
            exc,
        )

    return {
        "papago": [],
        "mymemory_iso_639_1": [],
    }
