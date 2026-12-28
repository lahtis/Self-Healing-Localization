"""
File: shl/config/policy_manager.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description: SHL policy manager. Loads policy configuration from
~/.config/shl and exposes typed accessors
for providers, timeouts, retries, and memory backends.
"""

import json
import logging
import os
import threading
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any

from shl.config.provider_capabilities import (
    PROVIDER_ALLOW,
    PROVIDER_CAPABILITIES,
    PROVIDER_DENY,
)

if TYPE_CHECKING:
    # Python 3.10 has no typing.Self.
    from typing_extensions import Self

__all__ = ["ConfigManager"]

DEFAULT_POLICY_PATH = Path.home() / ".config" / "shl" / "shl-policy-config.json"
DEFAULT_ENV_PATH = Path.home() / ".config" / "shl" / ".env"

logger = logging.getLogger(__name__)


class ConfigManager:
    """SHL policy configuration manager.

    Dependency-free and thread-safe. Loads the policy JSON from
    ~/.config/shl by default, watches it
    for changes, and exposes typed getters for providers, timeouts,
    retries, and memory backends.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        check_interval: float = 1.0,
        env_path: str | Path | None = DEFAULT_ENV_PATH,
    ):
        self.path = Path(path) if path else DEFAULT_POLICY_PATH
        self.check_interval = check_interval
        self.env_path = Path(env_path) if env_path else None

        self._lock = threading.RLock()
        self._config: dict[str, Any] = {}

        self._last_mtime: float = 0.0
        self._last_env_mtime: float = 0.0

        self._stop_event = threading.Event()
        self._watcher: threading.Thread | None = None

        self._callbacks: list[Callable[[dict[str, Any]], None]] = []

        # Debug: show where the policy is loaded from.
        logger.debug("Config path: %s", self.path)
        logger.debug("CWD: %s", Path.cwd())
        logger.debug("File exists: %s", self.path.exists())

        if self.env_path:
            self._load_env()

        self.reload(force=True)
        self.start_watcher()

    def _load_env(self) -> bool:
        if not self.env_path or not self.env_path.exists():
            return False

        try:
            with open(self.env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()

                    if (
                        not line
                        or line.startswith("#")
                        or "=" not in line
                    ):
                        continue

                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()

                    if not key:
                        continue

                    if (
                        len(value) >= 2
                        and value[0] == value[-1]
                        and value[0] in ('"', "'")
                    ):
                        value = value[1:-1]

                    os.environ[key] = value

            self._last_env_mtime = self.env_path.stat().st_mtime
            logger.debug("Loaded .env from %s", self.env_path)
            return True

        except Exception as exc:
            logger.warning("Failed to load .env: %s", exc)
            return False

    def _check_env_reload(self) -> bool:
        if not self.env_path or not self.env_path.exists():
            return False

        try:
            mtime = self.env_path.stat().st_mtime

            if mtime <= self._last_env_mtime:
                return False

            return self._load_env()

        except OSError as exc:
            logger.warning(".env check failed: %s", exc)
            return False

    def get_env(
        self,
        key: str,
        default: str | None = None,
    ) -> str | None:
        return os.environ.get(key, default)

    def reload(self, force: bool = False) -> bool:
        try:
            if not self.path.exists():
                self._create_default_config()

            mtime = self.path.stat().st_mtime

            if not force and mtime <= self._last_mtime:
                return False

            with open(self.path, "r", encoding="utf-8") as f:
                new_config = json.load(f)

            if not isinstance(new_config, dict):
                raise ValueError(
                    "Configuration root must be a JSON object."
                )

            new_config = deepcopy(new_config)

            with self._lock:
                self._config = new_config
                self._last_mtime = mtime
                callback_config = deepcopy(self._config)

            for callback in list(self._callbacks):
                try:
                    callback(callback_config)
                except Exception as exc:
                    logger.warning("Callback error: %s", exc)

            logger.debug("Reloaded from %s", self.path)
            return True

        except Exception as exc:
            logger.warning(
                "Reload failed -> keeping previous config. Error: %s",
                exc,
            )
            return False

    def _create_default_config(self) -> None:
        provider_defaults = {
            "MyMemory": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 10,
                "requires_env": ["MYMEMORY_EMAIL"],
                "priority": 1,
                "detection_priority": 1,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "LibreTranslate": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 8,
                "requires_env": ["LIBRETRANSLATE_API_KEY"],
                "priority": 2,
                "detection_priority": 2,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "LibreTranslateCommunity": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 15,
                "requires_env": [],
                "priority": 9,
                "detection_priority": 7,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "DeepL": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": ["DEEPL_API_KEY"],
                "priority": 3,
                "detection_priority": 8,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Google": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": ["GOOGLE_API_KEY"],
                "priority": 4,
                "detection_priority": 3,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "MicrosoftTranslator": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": ["MICROSOFT_TRANSLATOR_KEY"],
                "priority": 5,
                "detection_priority": 4,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Papago": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": [
                    "NAVER_CLIENT_ID",
                    "NAVER_CLIENT_SECRET",
                ],
                "priority": 6,
                "detection_priority": 5,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Yandex": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": ["YANDEX_API_KEY"],
                "priority": 7,
                "detection_priority": 6,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Local": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 5,
                "requires_env": [],
                "priority": 8,
                "detection_priority": None,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "DetectLanguage": {
                "enabled": False,
                "detection_enabled": False,
                "timeout": 10,
                "requires_env": ["DETECTLANGUAGE_API_KEY"],
                "priority": None,
                "detection_priority": 7,
                "retry": 2,
                "retry_delay": 2.0,
            },
        }

        providers = {}

        for name, defaults in provider_defaults.items():
            allow_config = PROVIDER_ALLOW.get(name, {})
            deny_config = PROVIDER_DENY.get(name, {})

            allow = [
                capability
                for capability, enabled in allow_config.items()
                if enabled is True
            ]

            deny = [
                capability
                for capability, enabled in deny_config.items()
                if enabled is True
            ]

            providers[name] = {
                **defaults,
                "allow": allow,
                "deny": deny,
            }

        default_config = {
            "providers": providers,
            "memory": {
                "private_mymemory": {
                    "enabled": False,
                    "requires_env": "MYMEMORY_DEV_API_KEY",
                    "space_name": "SHL Private Memory",
                    "space_uuid": "",
                    "timeout": "30",
                    "retry": 2,
                    "retry_delay": 2.0,
                },
                "public_mymemory": {
                    "enabled": False,
                    "space_name": "SHL Public Memory",
                    "space_uuid": "",
                    "timeout": "30",
                    "retry": 2,
                    "retry_delay": 2.0,
                },
            },
        }

        self.path.parent.mkdir(parents=True, exist_ok=True)

        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(
                default_config,
                f,
                indent=4,
                ensure_ascii=False,
            )

        logger.debug("Created default config at %s", self.path)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return deepcopy(self._config)

    def get_value(
        self,
        key: str,
        default: Any = None,
    ) -> Any:
        with self._lock:
            return deepcopy(self._config.get(key, default))

    def get_provider(self, name: str) -> dict[str, Any]:
        with self._lock:
            providers = self._config.get("providers", {})
            provider = providers.get(name)

            if not isinstance(provider, dict):
                return {}

            return deepcopy(provider)

    def get_provider_setting(
        self,
        name: str,
        key: str,
        default: Any = None,
    ) -> Any:
        with self._lock:
            providers = self._config.get("providers", {})
            provider = providers.get(name)

            if not isinstance(provider, dict):
                return default

            return deepcopy(provider.get(key, default))

    def is_enabled(self, provider_name: str) -> bool:
        return bool(
            self.get_provider_setting(
                provider_name,
                "enabled",
                default=False,
            )
        )

    def is_available(self, provider_name: str) -> bool:
        if not self.is_enabled(provider_name):
            return False

        requires = self.get_provider_setting(
            provider_name,
            "requires_env",
            default=[],
        )

        if not isinstance(requires, list):
            return True

        return all(self.get_env(key) for key in requires)

    def get_timeout(
        self,
        provider_name: str,
        default: float = 10.0,
    ) -> float:
        """Return the provider timeout in seconds."""
        return float(
            self.get_provider_setting(
                provider_name,
                "timeout",
                default=default,
            )
        )

    def get_retry(
        self,
        provider_name: str,
        default: int = 0,
    ) -> int:
        """Return the provider retry count."""
        value = self.get_provider_setting(
            provider_name,
            "retry",
            default=default,
        )

        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return default

    def get_retry_delay(
        self,
        provider_name: str,
        default: float = 0.0,
    ) -> float:
        """Return the provider retry delay in seconds.

        Defaults to 0.0 rather than 1.0 so a missing `retry_delay`
        does not introduce an implicit wait.
        """
        value = self.get_provider_setting(
            provider_name,
            "retry_delay",
            default=default,
        )

        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return default

    def get_enabled_providers(self) -> list[str]:
        """Return the names of all enabled providers."""
        with self._lock:
            providers = self._config.get("providers", {})

            return [
                name
                for name, config in providers.items()
                if isinstance(config, dict)
                and config.get("enabled", False) is True
            ]

    def get_available_providers(self) -> list[str]:
        """Return enabled providers with satisfied env requirements,
        ordered by translation priority."""
        with self._lock:
            providers_config = self._config.get("providers", {})
            providers = []

            for name, config in providers_config.items():
                if not isinstance(config, dict):
                    continue

                if not config.get("enabled", False):
                    continue

                requires = config.get("requires_env", [])

                if (
                    isinstance(requires, list)
                    and requires
                    and not all(self.get_env(key) for key in requires)
                ):
                    continue

                priority = config.get("priority", 999)

                if priority is None:
                    continue

                providers.append((priority, name))

            providers.sort(key=lambda item: item[0])

            return [name for _, name in providers]

    def get_fallback_providers(
        self,
        current_provider: str | None = None,
    ) -> list[str]:
        """Return enabled providers excluding the current one."""
        with self._lock:
            providers = self._config.get("providers", {})

            return [
                name
                for name, config in providers.items()
                if isinstance(config, dict)
                and config.get("enabled", False) is True
                and name != current_provider
            ]

    def on_reload(
        self,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Register a callback invoked after each successful reload."""
        if not callable(callback):
            raise TypeError("callback must be callable")

        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def remove_reload_callback(
        self,
        callback: Callable[[dict[str, Any]], None],
    ) -> None:
        """Remove a previously registered reload callback."""
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)

    def start_watcher(self) -> None:
        """Start the background thread that watches for file changes."""
        with self._lock:
            if self._watcher and self._watcher.is_alive():
                return

            self._stop_event.clear()

            self._watcher = threading.Thread(
                target=self._watch,
                daemon=True,
                name="SHLConfigWatcher",
            )
            self._watcher.start()

        logger.debug(
            "Watcher started (interval: %ss)",
            self.check_interval,
        )

    def _watch(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._check_env_reload()
                self.reload()
            except Exception as exc:
                logger.warning("Watcher error: %s", exc)

            self._stop_event.wait(timeout=self.check_interval)

    def stop_watcher(self) -> None:
        """Stop the background watcher thread."""
        self._stop_event.set()

        watcher = self._watcher

        if watcher and watcher.is_alive():
            watcher.join(timeout=2.0)

            if watcher.is_alive():
                logger.warning("Watcher thread did not stop in time.")
            else:
                logger.debug("Watcher stopped.")

        self._watcher = None

    def close(self) -> None:
        """Stop the watcher and release resources."""
        self.stop_watcher()

    def __enter__(self) -> "Self":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def get_available_detection_providers(self) -> list[str]:
        """Return providers enabled for language detection, ordered by
        detection priority.

        A provider is included only when all of the following hold:
          - `detection_enabled` is True
          - The provider capability map marks language_detection True
          - All `requires_env` environment variables are set
          - `detection_priority` is not None
        """
        with self._lock:
            providers_config = self._config.get("providers", {})
            providers = []

            for name, config in providers_config.items():
                if not isinstance(config, dict):
                    continue

                if not config.get("detection_enabled", False):
                    continue

                capabilities = PROVIDER_CAPABILITIES.get(name, {})

                if not capabilities.get("language_detection", False):
                    continue

                requires = config.get("requires_env", [])

                if (
                    isinstance(requires, list)
                    and requires
                    and not all(self.get_env(key) for key in requires)
                ):
                    continue

                detection_priority = config.get(
                    "detection_priority",
                    999,
                )

                if detection_priority is None:
                    continue

                providers.append((detection_priority, name))

            providers.sort(key=lambda item: item[0])

            return [name for _, name in providers]


    def validate_config(self) -> list[str]:
        """Return warnings about the current configuration.

        Empty list means the config looks usable. Callers can log
        these at startup to give the user a head start, before any
        runtime error appears.
        """
        warnings: list[str] = []
        providers = self.get().get("providers", {})

        enabled_translation = [
            name for name, cfg in providers.items()
            if isinstance(cfg, dict) and cfg.get("enabled", False)
        ]

        enabled_detection = [
            name for name, cfg in providers.items()
            if isinstance(cfg, dict) and cfg.get("detection_enabled", False)
        ]

        if not enabled_translation:
            warnings.append(
                "No translation providers are enabled. "
                "Set `enabled: true` on at least one provider in "
                f"{self.path.name}."
            )

        if not enabled_detection:
            warnings.append(
                "No language detection providers are enabled. "
                "Set `detection_enabled: true` on at least one provider "
                "if you want automatic language detection."
            )

        return warnings

    def get_memory_settings(
        self,
        backend: str,
    ) -> dict[str, Any]:
        """Return configuration settings for a memory backend."""
        memory_config = self._config.get("memory", {})
        settings = memory_config.get(backend, {})

        if not isinstance(settings, dict):
            return {}

        return settings.copy()

    def set_memory_setting(
        self,
        backend: str,
        key: str,
        value: Any,
    ) -> bool:
        """Set and persist a memory backend configuration value.

        Writes atomically via a temporary file. Returns True on
        success, False if the write failed (previous config is kept).
        """
        with self._lock:
            config = deepcopy(self._config)

            memory_config = config.setdefault("memory", {})
            settings = memory_config.setdefault(backend, {})

            if not isinstance(settings, dict):
                settings = {}
                memory_config[backend] = settings

            settings[key] = value

            # Declared before the try block so the except handler can
            # safely check whether a partial temp file was created.
            temp_path: Path | None = None

            try:
                temp_path = self.path.with_suffix(
                    self.path.suffix + ".tmp"
                )

                with open(
                    temp_path,
                    "w",
                    encoding="utf-8",
                ) as f:
                    json.dump(
                        config,
                        f,
                        indent=4,
                        ensure_ascii=False,
                    )
                    f.write("\n")

                temp_path.replace(self.path)

                self._config = config
                self._last_mtime = self.path.stat().st_mtime

                return True

            except Exception as exc:
                logger.warning(
                    "Failed to save configuration: %s", exc
                )

                try:
                    if temp_path is not None and temp_path.exists():
                        temp_path.unlink()
                except OSError:
                    pass

                return False
