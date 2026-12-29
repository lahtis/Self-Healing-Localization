"""
File: shl/utils/language_lists.py
License: MIT
Description:
    Decides when the language lists of the services are fetched.

    A list is fetched when it is missing or older than MAX_AGE_SECONDS.
    If a service does not answer, its old list stays in use and the
    service is asked again after RETRY_SECONDS, so that a service that is
    down does not slow down every start.

    The saved file has the lists in "providers", the time of each list in
    "updated" and the time of the last failure in "failed".
"""

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, NamedTuple

from shl.utils.safe_http_common import SafeHTTPError

logger = logging.getLogger(__name__)

MAX_AGE_SECONDS = 7 * 24 * 3600
RETRY_SECONDS = 3600


class ListSource(NamedTuple):
    """Where the language list of a service comes from."""

    fetch: Callable[[], Any]

    # False when the service has no key or address, so it is not asked.
    is_configured: Callable[[], bool]


def is_older(timestamp: object, seconds: int) -> bool:
    """Return True if the time is missing, invalid or too long ago."""
    if not isinstance(timestamp, str):
        return True

    try:
        when = datetime.fromisoformat(timestamp)
    except ValueError:
        return True

    if when.tzinfo is None:
        return True

    age = (datetime.now(timezone.utc) - when).total_seconds()

    # A time in the future comes from a clock that was wrong.
    return not 0 <= age <= seconds


def refresh(cache: dict[str, Any], sources: dict[str, ListSource]) -> bool:
    """Fetch the lists that are missing or too old into the cache.

    Returns True if the cache changed and must be saved.
    """
    providers = cache["providers"]
    changed = False

    if not isinstance(cache.get("updated"), dict):
        # An older version saved one time for all lists.
        cache["updated"] = {
            name: cache.get("last_updated")
            for name, languages in providers.items()
            if languages
        }
        changed = True

    if not isinstance(cache.get("failed"), dict):
        cache["failed"] = {}

    updated = cache["updated"]
    failed = cache["failed"]

    for name, source in sources.items():
        if name not in providers:
            providers[name] = []
            changed = True

        if providers[name] and not is_older(updated.get(name), MAX_AGE_SECONDS):
            continue

        if not is_older(failed.get(name), RETRY_SECONDS):
            continue

        if not source.is_configured():
            continue

        try:
            languages = source.fetch()
        except (OSError, ValueError, SafeHTTPError) as error:
            logger.debug("Language list of %s: %s", name, error)
            languages = None

        now = datetime.now(timezone.utc).isoformat()
        changed = True

        if languages:
            providers[name] = languages
            updated[name] = now
            failed.pop(name, None)
            logger.info("Language list of %s: %d languages", name, len(languages))
        else:
            failed[name] = now
            logger.warning(
                "The language list of %s could not be fetched; %s",
                name,
                "the saved list is used" if providers[name] else "there is no list",
            )

    if changed:
        cache["last_updated"] = datetime.now(timezone.utc).isoformat()

    return changed
