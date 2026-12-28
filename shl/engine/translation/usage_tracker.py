"""
file: usage_tracker.py — Translation character usage and quota manager.
Author: Tuomas Lähteenmäki
License: MIT
Description: Tracks character usage per provider, enforces maximum quotas,
             and provides statistics for local localization budgets.
"""

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SHL_DIR = Path(__file__).resolve().parents[2]
USAGE_CACHE_FILE = SHL_DIR / "usage_stats.json"


class UsageTracker:
    """
    Manages translation character limits, live decrementing quotas,
    and provider-specific usage statistics.
    """

    def __init__(self, config: dict[str, Any] | None = None):
        # Defaults: tracking enabled, default budget per provider (e.g. 100,000 characters)
        self.config = config or {}
        self.enabled = self.config.get("enabled", True)
        self.default_max_chars = self.config.get("max_chars", 100000)
        
        # Provider-specific maximums can be defined separately
        self.provider_max_chars = self.config.get("provider_max_chars", {})

        # Load existing statistics from disk
        self.stats = self._load_stats()

    def _load_stats(self) -> dict[str, Any]:
        """Load saved usage statistics from the file."""
        if USAGE_CACHE_FILE.exists():
            try:
                with USAGE_CACHE_FILE.open("r", encoding="utf-8") as f:
                    stats = json.load(f)

                if isinstance(stats, dict):
                    return stats

                logger.warning("Usage stats cache is invalid, resetting stats.")
            except (json.JSONDecodeError, OSError):
                logger.warning("Could not read usage stats cache, resetting stats.")
        
        return {"providers": {}}

    def _save_stats(self) -> None:
        """Save statistics to disk."""
        if not self.enabled:
            return
        try:
            USAGE_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with USAGE_CACHE_FILE.open("w", encoding="utf-8") as f:
                json.dump(self.stats, f, indent=4, ensure_ascii=False)
        except OSError as e:
            logger.error(f"Failed to save usage stats: {e}")

    def track_and_consume(self, provider_name: str, text: str) -> int:
        """
        Count the characters in the text, check the budget, deduct them from
        what remains and update the statistics. Return the characters used.
        """
        if not self.enabled:
            return len(text)

        char_count = len(text)
        if char_count == 0:
            return 0

        providers_stats = self.stats.setdefault("providers", {})
        prov_stat = providers_stats.setdefault(provider_name, {
            "used_chars": 0,
            "requests_count": 0
        })

        # Determine the maximum for this provider
        max_chars = self.provider_max_chars.get(provider_name, self.default_max_chars)
        current_used = prov_stat["used_chars"]
        remaining = max_chars - current_used

        # Check whether the budget is sufficient
        if char_count > remaining:
            raise ValueError(
                f"Translation quota exceeded for provider '{provider_name}'. "
                f"Attempted to use {char_count} chars, but only {max_chars - current_used} remaining "
                f"(Max quota: {max_chars}, Total used: {current_used})."
            )

        # Update statistics
        prov_stat["used_chars"] += char_count
        prov_stat["requests_count"] += 1

        self._save_stats()
        logger.debug(f"Tracked {char_count} chars for provider '{provider_name}'. Remaining quota: {max_chars - prov_stat['used_chars']}")

        return char_count

    def get_provider_stats(self, provider_name: str) -> dict[str, Any]:
        """Return statistics for one provider (used, maximum, remaining)."""
        providers_stats = self.stats.get("providers", {})
        prov_stat = providers_stats.get(provider_name, {"used_chars": 0, "requests_count": 0})
        
        max_chars = self.provider_max_chars.get(provider_name, self.default_max_chars)
        used = prov_stat["used_chars"]
        remaining = max(0, max_chars - used)

        return {
            "provider": provider_name,
            "enabled": self.enabled,
            "max_chars": max_chars,
            "used_chars": used,
            "remaining_chars": remaining,
            "requests_count": prov_stat["requests_count"],
            "quota_exhausted": remaining == 0
        }

    def get_all_stats(self) -> dict[str, Any]:
        """Return statistics for all providers at once."""
        providers_stats = self.stats.get("providers", {})
        all_res = {}
        
        # Collect data for all known or configured providers
        all_providers = set(list(providers_stats.keys()) + list(self.provider_max_chars.keys()))
        for prov in all_providers:
            all_res[prov] = self.get_provider_stats(prov)

        return {
            "enabled": self.enabled,
            "providers": all_res
        }

    def reset_quota(self, provider_name: str | None = None) -> None:
        """Reset the counter for one provider or for all of them."""
        if provider_name:
            if provider_name in self.stats.get("providers", {}):
                self.stats["providers"][provider_name] = {"used_chars": 0, "requests_count": 0}
        else:
            self.stats["providers"] = {}
        self._save_stats()
