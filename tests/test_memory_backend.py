"""Test of the spaces of a real MyMemory.dev account.

The test creates a space in the account of MYMEMORY_DEV_API_KEY and deletes it
again, so it runs only with ``pytest --live-write``.
"""

import uuid

import pytest

from shl.engine.translation.memory.private_mymemory import PrivateMyMemoryBackend
from shl.utils.env_loader import get_env_value


@pytest.mark.live_write
def test_space_is_created_and_deleted():
    if not get_env_value("MYMEMORY_DEV_API_KEY"):
        pytest.skip("MYMEMORY_DEV_API_KEY is not configured")

    backend = PrivateMyMemoryBackend()
    # A new name, so that a space of the user is never touched.
    name = f"SHL Test Space {uuid.uuid4()}"
    space_uuid = backend.create_space(name)["space"]["uuid"]

    try:
        assert name in [space.get("name") for space in backend.list_spaces()]
    finally:
        backend.delete_space(space_uuid)

    assert name not in [space.get("name") for space in backend.list_spaces()]
