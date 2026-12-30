"""
File: ollama.py — The language models of Ollama and llama.cpp on this computer.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from abc import ABC, abstractmethod
from typing import Any

from shl.config import get_config_value
from shl.utils.safe_http_common import SafeHTTPError, read_limited_response
from shl.utils.safe_local_http import (
    is_allowed_local_url,
    safe_local_http_post,
    safe_local_urlopen,
)

from .models import LanguageModel
from .settings import (
    ModelError,
    ModelServiceError,
    ModelSettings,
    ModelSettingsError,
)

# How much the model can see at once: the question and the answer. If this is
# not told, Ollama can leave out the start of a long question without an error.
CONTEXT_TOKENS = 16384


class LocalService(ABC):
    """What the services on this computer have in common.

    The address is in shl-config.json.
    """

    name: str
    setting: str

    def __init__(self, settings: ModelSettings) -> None:
        self.settings = settings
        address = get_config_value(self.setting)

        if not address or not is_allowed_local_url(address):
            raise ModelSettingsError(
                f"{self.setting} in ~/.config/shl/shl-config.json must be an "
                "address on this computer or in the internal network"
            )

        self.address = address.rstrip("/")

    @abstractmethod
    def list_models(self) -> list[LanguageModel]:
        """Return the models that can be used."""

    @abstractmethod
    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        max_tokens: int,
    ) -> object:
        """Return the answer of the model, which has at most max_tokens."""

    def _list(self, path: str, group: str, key: str) -> list[LanguageModel]:
        """Return the models of a list, which has their names in key."""
        try:
            with safe_local_urlopen(
                f"{self.address}{path}", self.settings.timeout
            ) as reply:
                found = json.loads(read_limited_response(reply))[group]
            # The services do not tell how old a model is.
            return [LanguageModel(model[key]) for model in found]
        except SafeHTTPError as error:
            raise ModelServiceError(f"{self.name}: {error}") from error
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ModelServiceError(f"{self.name} did not give its models") from error

    def _post(self, path: str, question: dict[str, Any]) -> dict[str, Any]:
        try:
            return safe_local_http_post(
                f"{self.address}{path}", question, self.settings.timeout
            )
        except SafeHTTPError as error:
            raise self._make_error(error) from error

    def _make_error(self, error: SafeHTTPError) -> ModelError:
        message = f"{self.name}: {error.response_body or error}"

        if error.kind in ("timeout", "transport"):
            return ModelServiceError(message, temporary=True)

        if error.kind in ("http_status", "security"):
            # From 500 on the fault is in the server and may pass.
            temporary = (error.status_code or 0) >= 500
            return ModelServiceError(message, temporary)

        return ModelError(message)


class OllamaService(LocalService):
    """Asks a model in Ollama."""

    name = "Ollama"
    setting = "providers.ollama.url"

    def list_models(self) -> list[LanguageModel]:
        """Return the models that have been downloaded to Ollama."""
        return self._list("/api/tags", "models", "name")

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        max_tokens: int,
    ) -> object:
        question: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": data},
            ],
            "format": schema,
            "stream": False,
            "think": False,
            # The same question must get the same answer.
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_predict": max_tokens,
                # A long answer needs more than the usual.
                "num_ctx": max(CONTEXT_TOKENS, 3 * max_tokens),
            },
        }
        reply = self._post("/api/chat", question).get("message")
        return reply.get("content") if isinstance(reply, dict) else None


class LlamaCppService(LocalService):
    """Asks a model in llama-server, the server of llama.cpp.

    The user decides the size of the context when the server is started.
    """

    name = "llama.cpp"
    setting = "providers.llama_cpp.url"

    def list_models(self) -> list[LanguageModel]:
        """Return the model of the server, or all of them in the router mode."""
        return self._list("/v1/models", "data", "id")

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        max_tokens: int,
    ) -> object:
        question: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": data},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
            "stream": False,
            # The model answers without thinking first.
            "chat_template_kwargs": {"enable_thinking": False},
            # The same question must get the same answer.
            "temperature": 0,
            "seed": 0,
            "max_tokens": max_tokens,
        }
        reply = self._post("/v1/chat/completions", question)

        try:
            choice = reply["choices"][0]
            text = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ModelError("the answer of the service has a wrong form") from error

        if choice.get("finish_reason") == "length":
            raise ModelError("the model did not finish its answer")

        return text

    def _make_error(self, error: SafeHTTPError) -> ModelError:
        # A smaller group of texts may still fit in the context.
        if "exceed_context_size_error" in (error.response_body or ""):
            return ModelError("the question does not fit in the context of llama.cpp")

        return super()._make_error(error)
