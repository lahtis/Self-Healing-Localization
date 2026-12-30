"""The background threads of SHL are stopped before Python ends."""

import gc
import os
import subprocess
import sys
import weakref
from pathlib import Path

from shl.config.policy_manager import ConfigManager

ROOT = Path(__file__).parent.parent

PROGRAM = """
import atexit
import threading


def count():
    names = [thread.name for thread in threading.enumerate()]
    return names.count("SHLConfigWatcher")


# The first one to be registered is the last one to be run.
atexit.register(lambda: print(count()))

from shl.config.policy_manager import ConfigManager

manager = ConfigManager("policy.json", env_path=None)
print(count())
"""


def test_watchers_are_stopped_when_the_program_ends(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", PROGRAM],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path), "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    running, at_the_end = map(int, result.stdout.split())
    assert running > 1
    assert at_the_end == 0


def test_closed_manager_is_not_kept_in_memory(tmp_path):
    manager = ConfigManager(tmp_path / "policy.json", env_path=None)
    manager.close()
    reference = weakref.ref(manager)
    del manager
    gc.collect()
    assert reference() is None
