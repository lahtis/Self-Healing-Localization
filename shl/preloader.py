"""SHL's own preload hook.

Registers with any application that reads the `shl.preloaders`
entry point group. Receives the `manager` object as a parameter
and does not import the application.
"""

from shl.engine import LocalizationEngine
from shl.engine.translation import translate_text


def preload(manager):
    """Register SHL's features into the preloader manager."""
    print("[shl] preloading")
    manager.register("shl.translate", translate_text)
    manager.register("shl.engine", LocalizationEngine)
