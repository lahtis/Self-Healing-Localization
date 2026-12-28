"""Application-specific configuration for SHL 2.0."""
import json
from typing import Any, ClassVar

from shl.gui.paths import Paths
from shl.utils.defaults import DEFAULT_LANGUAGE


class AppConfig:
    """Application-specific settings (language, theme, etc.)."""

    DEFAULT_DATA: ClassVar[dict[str, Any]] = {
        "language": DEFAULT_LANGUAGE,
        "base_lang": DEFAULT_LANGUAGE,
    }

    def __init__(self, app_name: str):
        self.app_name = app_name
        self.path = Paths.app_config_file(app_name)
        Paths.ensure_app_dirs(app_name)
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            self._save(self.DEFAULT_DATA.copy())
            return self.DEFAULT_DATA.copy()
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = self.DEFAULT_DATA.copy()
            merged.update(data)
            return merged
        except (OSError, json.JSONDecodeError):
            return self.DEFAULT_DATA.copy()

    def _save(self, data: dict[str, Any]) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            tmp.replace(self.path)
            return True
        except OSError:
            return False

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def save(self) -> bool:
        return self._save(self.data)

    @property
    def language(self) -> str:
        return str(self.get("language", DEFAULT_LANGUAGE))

    @language.setter
    def language(self, value: str) -> None:
        self.set("language", value)

    @property
    def base_lang(self) -> str:
        return str(self.get("base_lang", DEFAULT_LANGUAGE))
