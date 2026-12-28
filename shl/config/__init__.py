"""
Self-Healing Localization Layer (SHL)
A lightweight, dependency-free Python library that eliminates missing translations forever.
"""

from .config import get_config_value, get_ttl
from .policy_manager import ConfigManager

__all__ = ["ConfigManager", "get_config_value", "get_ttl"]

