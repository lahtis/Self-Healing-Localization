"""
File: shl/config/policy_manager.py
Author: Tuomas Lähteenmäki
Version: 0.3.0
License: MIT
Description: SHL policy manager. Loads policy configuration from
~/.config/shl and exposes typed accessors
for providers, timeouts, retries, and memory backends.
"""

import atexit
import json
import logging
import os
import threading
import weakref
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any

from shl.config.config_check import similar_name
from shl.config.provider_capabilities import (
    PROVIDER_ALLOW,
    PROVIDER_DENY,
)
from shl.json_file import write_json

if TYPE_CHECKING:
    # Python 3.10 has no typing.Self.
    from typing_extensions import Self

__all__ = ["ConfigManager"]

DEFAULT_POLICY_PATH = Path.home() / ".config" / "shl" / "shl-policy-config.json"
DEFAULT_AUDIT_PATH = Path(__file__).resolve().parents[1] / "data" / "default_audit.json"
DEFAULT_MODELS_PATH = DEFAULT_AUDIT_PATH.with_name("default_language_models.json")
DEFAULT_DETECTION_PATH = DEFAULT_AUDIT_PATH.with_name("default_language_detection.json")
DEFAULT_ENV_PATH = Path.home() / ".config" / "shl" / ".env"

logger = logging.getLogger(__name__)


def read_model_defaults() -> dict[str, Any]:
    """Return the default settings of the language models, by the service."""
    defaults: dict[str, Any] = json.loads(
        DEFAULT_MODELS_PATH.read_text(encoding="utf-8")
    )
    return defaults


def read_detection_defaults() -> dict[str, Any]:
    """Return the default settings of the services that detect a language."""
    defaults: dict[str, Any] = json.loads(
        DEFAULT_DETECTION_PATH.read_text(encoding="utf-8")
    )
    return defaults


def _stop_at_exit(reference: "weakref.ref[ConfigManager]") -> None:
    """Stop the watcher before Python ends.

    Python can crash if the thread writes to the log at that time.
    """
    manager = reference()

    if manager is not None:
        manager.stop_watcher()


class ConfigManager:
    """Reads shl-policy-config.json and notices when it changes.

    It can be used from several threads.

    Args:
        path: Another policy file. By default the one in ~/.config/shl.
        check_interval: Seconds between the checks for changes.
        env_path: File of the keys. By default ~/.config/shl/.env.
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
        self._model_defaults = read_model_defaults()
        self._detection_defaults = read_detection_defaults()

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
        atexit.register(_stop_at_exit, weakref.ref(self))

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
        """Return an environment variable."""
        return os.environ.get(key, default)

    def reload(self, force: bool = False) -> bool:
        """Read the file again if it has changed. Return True if it was read.

        With force it is read in any case. If the file cannot be read, the
        previous settings stay in use.
        """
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

            self._check_names(
                callback_config.get("language_models"),
                self._model_defaults,
                "language model service",
            )
            self._check_names(
                callback_config.get("language_detection"),
                self._detection_defaults,
                "language detection service",
            )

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

    def _check_names(
        self, services: object, defaults: dict[str, Any], kind: str
    ) -> None:
        """Tell about a service that is on but that SHL does not have."""
        if not isinstance(services, dict):
            return

        known = sorted(defaults)

        for name, given in services.items():
            if (
                name in defaults
                or not isinstance(given, dict)
                or given.get("enabled") is not True
            ):
                continue

            meant = similar_name(name, known)
            hint = f"Did you mean '{meant}'?" if meant else f"It has: {', '.join(known)}"
            logger.warning("%s: SHL has no %s '%s'. %s", self.path, kind, name, hint)

    def _create_default_config(self) -> None:
        provider_defaults = {
            "MyMemory": {
                "enabled": False,
                "timeout": 10,
                "requires_env": ["MYMEMORY_EMAIL"],
                "priority": 1,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "LibreTranslate": {
                "enabled": False,
                "timeout": 8,
                "requires_env": ["LIBRETRANSLATE_API_KEY"],
                "priority": 2,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "LibreTranslateCommunity": {
                "enabled": False,
                "timeout": 15,
                "requires_env": [],
                "priority": 9,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "DeepL": {
                "enabled": False,
                "timeout": 5,
                "requires_env": ["DEEPL_API_KEY"],
                "priority": 3,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Google": {
                "enabled": False,
                "timeout": 5,
                "requires_env": ["GOOGLE_API_KEY"],
                "priority": 4,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "MicrosoftTranslator": {
                "enabled": False,
                "timeout": 5,
                "requires_env": ["MICROSOFT_TRANSLATOR_KEY"],
                "priority": 5,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Papago": {
                "enabled": False,
                "timeout": 5,
                "requires_env": [
                    "NAVER_CLIENT_ID",
                    "NAVER_CLIENT_SECRET",
                ],
                "priority": 6,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Yandex": {
                "enabled": False,
                "timeout": 5,
                "requires_env": ["YANDEX_API_KEY"],
                "priority": 7,
                "retry": 2,
                "retry_delay": 2.0,
            },
            "Local": {
                "enabled": False,
                "timeout": 5,
                "requires_env": [],
                "priority": 8,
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
            "language_models": read_model_defaults(),
            "language_detection": read_detection_defaults(),
            "audit": json.loads(DEFAULT_AUDIT_PATH.read_text(encoding="utf-8")),
        }

        write_json(self.path, default_config)

        logger.debug("Created default config at %s", self.path)

    def get(self) -> dict[str, Any]:
        """Return a copy of all the settings."""
        with self._lock:
            return deepcopy(self._config)

    def get_value(
        self,
        key: str,
        default: Any = None,
    ) -> Any:
        """Return one setting from the top level of the file."""
        with self._lock:
            return deepcopy(self._config.get(key, default))

    def _get_services(self) -> dict[str, Any]:
        """Return the settings of the translation services and language models.

        A setting of a language model that is not given has its default value.
        """
        services: Any = self._config.get("providers", {})
        models: Any = self._config.get("language_models", {})

        if not isinstance(services, dict):
            services = {}

        if not isinstance(models, dict):
            models = {}

        return {
            **services,
            **{
                name: {**self._model_defaults[name], **given}
                for name, given in models.items()
                if name in self._model_defaults and isinstance(given, dict)
            },
        }

    def get_provider(self, name: str) -> dict[str, Any]:
        """Return the settings of a service, or an empty dictionary."""
        with self._lock:
            provider = self._get_services().get(name)

            if not isinstance(provider, dict):
                return {}

            return deepcopy(provider)

    def get_provider_setting(
        self,
        name: str,
        key: str,
        default: Any = None,
    ) -> Any:
        """Return one setting of a service."""
        with self._lock:
            provider = self._get_services().get(name)

            if not isinstance(provider, dict):
                return default

            return deepcopy(provider.get(key, default))

    def is_enabled(self, provider_name: str) -> bool:
        """Return True when a service is on."""
        return bool(
            self.get_provider_setting(
                provider_name,
                "enabled",
                default=False,
            )
        )

    def is_available(self, provider_name: str) -> bool:
        """Return True when a service is on and has the keys that it requires."""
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
            providers_config = self._get_services()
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

    def _get_detection_services(self) -> dict[str, dict[str, Any]]:
        """Return the settings of the services that detect a language.

        They are in the "language_detection" section. A file from version 0.7.0
        or older has no such section, and its settings are in "providers".
        """
        given: Any = self._config.get("language_detection")

        if given is None:
            providers: Any = self._config.get("providers", {})
            given = {
                name: {
                    **values,
                    "enabled": values.get("detection_enabled", False),
                    "priority": values.get("detection_priority", 999),
                }
                for name, values in (
                    providers.items() if isinstance(providers, dict) else ()
                )
                if isinstance(values, dict)
            }

        if not isinstance(given, dict):
            return {}

        return {
            name: {**self._detection_defaults[name], **values}
            for name, values in given.items()
            if name in self._detection_defaults and isinstance(values, dict)
        }

    def get_detection_service(self, name: str) -> dict[str, Any]:
        """Return the settings of a detection service, or an empty dictionary.

        A setting that is not given has its default value.
        """
        with self._lock:
            return deepcopy(self._get_detection_services().get(name, {}))

    def get_available_detection_providers(self) -> list[str]:
        """Return the services that can detect a language, in order.

        They are on, and they have a priority and the keys that they require.
        """
        with self._lock:
            services = self._get_detection_services()

        found = [
            (values["priority"], name)
            for name, values in services.items()
            if values["enabled"] is True
            and isinstance(values["priority"], (int, float))
            and (
                not isinstance(values["requires_env"], list)
                or all(self.get_env(key) for key in values["requires_env"])
            )
        ]
        return [name for _, name in sorted(found, key=lambda item: item[0])]

    def validate_config(self) -> list[str]:
        """Return warnings about the current configuration.

        Empty list means the config looks usable. Callers can log
        these at startup to give the user a head start, before any
        runtime error appears.
        """
        warnings: list[str] = []
        with self._lock:
            providers = deepcopy(self._get_services())
            detection = self._get_detection_services()

        enabled_translation = [
            name for name, cfg in providers.items()
            if isinstance(cfg, dict) and cfg.get("enabled", False)
        ]

        enabled_detection = [
            name for name, cfg in detection.items() if cfg["enabled"] is True
        ]

        if not enabled_translation:
            warnings.append(
                "No translation providers are enabled. "
                "Set `enabled: true` on at least one provider or language model in "
                f"{self.path.name}."
            )

        if not enabled_detection:
            warnings.append(
                "No language detection providers are enabled. "
                "Set `enabled: true` on at least one service in "
                "`language_detection` if you want automatic language detection."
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

            try:
                write_json(self.path, config, end="\n")

                self._config = config
                self._last_mtime = self.path.stat().st_mtime

                return True

            except Exception as exc:
                logger.warning(
                    "Failed to save configuration: %s", exc
                )

                return False
