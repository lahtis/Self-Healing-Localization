"""
File: shl/audit/__init__.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    The audit of translations.

    It now remembers which service made each translation. The rest of the
    plan is in docs/en/development/roadmap.md.

    This package does not import the translation services. They only tell it
    what they have translated.
"""

from .origins import get_translation_service, save_translation_service

__all__ = ["get_translation_service", "save_translation_service"]
