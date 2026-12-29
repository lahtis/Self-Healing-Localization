"""When the language lists of the services are fetched."""

from datetime import datetime, timedelta, timezone

import pytest

from shl.utils.language_lists import (
    MAX_AGE_SECONDS,
    RETRY_SECONDS,
    ListSource,
    refresh,
)
from shl.utils.safe_http_common import SafeHTTPError

DAY = 24 * 3600


def _ago(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


class Service:
    """A service that answers with new languages, or raises an error."""

    def __init__(self, answer=("en", "fi", "sv"), configured=True):
        self.answer = answer
        self.configured = configured
        self.requests = 0

    def fetch(self):
        self.requests += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return list(self.answer)

    def refresh(self, cache):
        source = ListSource(self.fetch, lambda: self.configured)
        return refresh(cache, {"service": source})


def _cache(languages, updated=None, failed=None):
    return {
        "providers": {"service": languages},
        "updated": {"service": updated} if updated else {},
        "failed": {"service": failed} if failed else {},
    }


@pytest.mark.parametrize(
    "updated",
    [_ago(MAX_AGE_SECONDS + 60), _ago(-DAY), None, "last week"],
    ids=["old", "future", "missing", "invalid"],
)
def test_list_without_a_valid_age_is_fetched(updated):
    service = Service()
    cache = _cache(["en"], updated)

    assert service.refresh(cache)
    assert cache["providers"]["service"] == ["en", "fi", "sv"]

    # The new list is fresh.
    assert not service.refresh(cache)
    assert service.requests == 1


def test_fresh_list_is_not_fetched():
    service = Service()

    assert not service.refresh(_cache(["en"], _ago(MAX_AGE_SECONDS - 60)))
    assert service.requests == 0


@pytest.mark.parametrize(
    "cache", [{"providers": {}}, _cache([], _ago(60))], ids=["absent", "empty"]
)
def test_missing_list_is_fetched_at_once(cache):
    assert Service().refresh(cache)
    assert cache["providers"]["service"] == ["en", "fi", "sv"]


@pytest.mark.parametrize(
    "answer",
    [OSError("down"), SafeHTTPError("403"), ValueError("not JSON"), ()],
    ids=["network", "refused", "not-json", "empty"],
)
def test_failure_keeps_the_old_list_and_waits(answer):
    service = Service(answer)
    old = _ago(30 * DAY)
    cache = _cache(["en"], old)

    assert service.refresh(cache)
    assert cache["providers"]["service"] == ["en"]
    assert cache["updated"]["service"] == old

    # The next start does not ask again.
    assert not service.refresh(cache)
    assert service.requests == 1


def test_service_is_asked_again_after_the_wait():
    service = Service()
    cache = _cache(["en"], _ago(30 * DAY), _ago(RETRY_SECONDS + 60))

    assert service.refresh(cache)
    assert cache["providers"]["service"] == ["en", "fi", "sv"]
    assert cache["failed"] == {}


def test_service_without_a_key_is_not_asked():
    service = Service(configured=False)
    cache = _cache([])

    service.refresh(cache)
    assert service.requests == 0
    assert cache["failed"] == {}

    # When the key is added, the list is fetched without a wait.
    service.configured = True
    assert service.refresh(cache)
    assert service.requests == 1


@pytest.mark.parametrize("age, requests", [(DAY, 0), (30 * DAY, 1)])
def test_file_of_an_older_version_has_one_time_for_all_lists(age, requests):
    service = Service()
    cache = {"providers": {"service": ["en"]}, "last_updated": _ago(age)}

    assert service.refresh(cache)
    assert service.requests == requests
