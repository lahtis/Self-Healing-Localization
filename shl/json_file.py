"""
File: shl/json_file.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    Writes the JSON files of SHL, which several programs may use at the
    same time.
"""

import contextlib
import json
import os
import threading
from pathlib import Path
from typing import Any


def write_json(
    path: str | os.PathLike[str],
    data: Any,
    indent: int = 4,
    end: str = "",
) -> None:
    """Replace a JSON file at once, and create its folder if needed.

    Others see either the old or the new file, never a part of it. The
    temporary file has its own name for every program and thread. Raises
    the error, and removes the temporary file, if the writing fails.
    """

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp"
    )

    try:
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(data, file, indent=indent, ensure_ascii=False)
            file.write(end)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temporary, path)

    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise
