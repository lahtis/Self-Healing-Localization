"""
File: shared_glossary.py — Reads a glossary that is shared in MyMemory.dev.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    The SHL Policy Editor shares a glossary in a public space of MyMemory.dev.
    The glossary is in many notes, and each of them is a small glossary file.
    Anybody who knows the UUID of the space can read it with a key of their own.
"""

import json
from typing import Any

from shl.config.policy_manager import ConfigManager

from .glossary_file import FORMAT, LISTS, VERSION, GlossaryFileError
from .memory.private_mymemory import PrivateMyMemoryBackend

# The settings of the public space in shl-policy-config.json.
SPACE = "public_mymemory"


def fetch_shared_glossary(space_uuid: str) -> dict[str, Any]:
    """Return a shared glossary in the form of a glossary file.

    It is from somebody else: give it to compare_glossary(), which checks it.

    Raises:
        GlossaryFileError: The space has no glossary, or it needs another
            version of SHL.
        MyMemoryError: The key is missing, or the service did not answer.
    """
    with ConfigManager() as policy:
        settings = policy.get_memory_settings(SPACE)

    backend = PrivateMyMemoryBackend(
        api_key_env=settings.get("requires_env", "MYMEMORY_DEV_API_KEY"),
        timeout=int(settings.get("timeout", 30)),
    )
    parts = [
        part
        for note in backend.list_memories(space_uuid)
        if (part := _read_note(note.get("content"))) is not None
    ]

    if not parts:
        raise GlossaryFileError(f"The space {space_uuid} has no shared glossary")

    if any(part.get("version") != VERSION for part in parts):
        raise GlossaryFileError(
            f"The glossary of the space {space_uuid} needs another version of SHL"
        )

    return parts[0] | {
        name: [
            row
            for part in parts
            if isinstance(rows := part.get(name), list)
            for row in rows
        ]
        for name in LISTS
    }


def _read_note(content: object) -> dict[str, Any] | None:
    """Return the glossary of a note, or None if the note is something else."""
    if not isinstance(content, str):
        return None

    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        return None

    return data if isinstance(data, dict) and data.get("format") == FORMAT else None
