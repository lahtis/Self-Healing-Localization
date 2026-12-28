"""Test of the rate limit error of MyMemory.dev. No network is used."""

import pytest

from shl.engine.translation.memory.private_mymemory import (
    MyMemoryRateLimitError,
    PrivateMyMemoryBackend,
)


def test_status_429_is_a_rate_limit_error():
    backend = PrivateMyMemoryBackend(api_key="test-key")

    with pytest.raises(
        MyMemoryRateLimitError, match="Too many requests, retry after 60s"
    ):
        backend._raise_http_error(
            status_code=429,
            response_body=(
                b'{"error": "rate_limited", '
                b'"message": "Too many requests, retry after 60s"}'
            ),
        )
