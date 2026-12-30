"""
File: local_engine.py — Engines on this computer with the interface of OpenAI.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    llama.cpp, LM Studio, vLLM and others answer to the same questions, so one
    class is enough for them. An engine is only data: its settings are in
    default_language_models.json and default_audit.json, and its usual address
    in default_config.json and config_schema.json.

    The answer must follow a JSON schema. If the engine cannot do that, the
    answer is not accepted.
"""

import json
import re
import urllib.request
from typing import Any

from shl.config import get_config_value
from shl.utils.env_loader import get_env_value
from shl.utils.safe_http_common import (
    SHL_USER_AGENT,
    SafeHTTPError,
    read_limited_response,
)
from shl.utils.safe_local_http import (
    is_allowed_local_url,
    safe_local_http_post,
    safe_local_urlopen,
)

from .cloud import TEMPORARY_STATUSES, make_strict_schema, read_message
from .models import LanguageModel
from .settings import (
    ModelError,
    ModelServiceError,
    ModelSettings,
    ModelSettingsError,
    make_key_message,
)

# The question does not fit in the context of the model, or is wrong in another
# way. A smaller group may succeed.
QUESTION_REFUSED = (400, 413, 422)


def get_address_setting(service: str) -> str:
    """Return the setting of the address, such as providers.llama_cpp.url."""
    name = re.sub(r"\W+", "_", service.lower())
    return f"providers.{name}.url"


class LocalEngineService:
    """Asks a model in a local engine. The address is in shl-config.json."""

    def __init__(self, settings: ModelSettings) -> None:
        self.settings = settings
        self.name = settings.service
        self.address_setting = get_address_setting(self.name)
        address = get_config_value(self.address_setting)

        if not address or not is_allowed_local_url(address):
            raise ModelSettingsError(
                f"{self.address_setting} in ~/.config/shl/shl-config.json must be an "
                "address on this computer, with a port that SHL accepts"
            )

        # The documents of the engines give the address also with /v1.
        self.url = f"{address.rstrip('/').removesuffix('/v1')}/v1"
        self._headers = {"User-Agent": SHL_USER_AGENT}
        self._key = ""

        # Most engines need a key only if the user has set one for them.
        if settings.requires_env:
            self._key = (get_env_value(settings.requires_env[0]) or "").strip()

            if not self._key:
                raise ModelSettingsError(
                    make_key_message(self.name, settings.requires_env[:1])
                )

            self._headers["Authorization"] = f"Bearer {self._key}"

    def list_models(self) -> list[LanguageModel]:
        """Return the models that the engine offers."""
        request = urllib.request.Request(f"{self.url}/models", headers=self._headers)

        try:
            with safe_local_urlopen(request, self.settings.timeout) as reply:
                found = json.loads(read_limited_response(reply))["data"]
            # The time is not that of the model but of starting the engine.
            return [LanguageModel(model["id"]) for model in found]
        except SafeHTTPError as error:
            raise self._make_error(error) from error
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ModelServiceError(f"{self.name} did not give its models") from error

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        max_tokens: int,
    ) -> object:
        """Return the answer of the model, which has at most max_tokens."""
        question: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": data},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "answer",
                    "strict": True,
                    "schema": make_strict_schema(schema),
                },
            },
            "max_tokens": max_tokens,
            "stream": False,
            # The same question must get the same answer.
            "temperature": 0,
            "seed": 0,
            # For the models that think before the answer. Others ignore it.
            "chat_template_kwargs": {"enable_thinking": False},
        }

        try:
            reply = safe_local_http_post(
                f"{self.url}/chat/completions",
                question,
                self.settings.timeout,
                self._headers,
            )
        except SafeHTTPError as error:
            raise self._make_error(error) from error

        try:
            choice = reply["choices"][0]

            if choice.get("finish_reason") == "length":
                raise ModelError("the model did not finish its answer")

            return choice["message"]["content"]
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise ModelError(f"the answer of {self.name} has a wrong form") from error

    def _make_error(self, error: SafeHTTPError) -> ModelError:
        status = error.status_code or 0

        if status in (401, 403):
            return ModelServiceError(
                f"{self.name} did not accept the key in {self.settings.requires_env[0]}"
                if self._key
                else f"{self.name} needs a key. Write its name to "
                f"{self.settings.section}.{self.name}.requires_env and the key to "
                "~/.config/shl/.env"
            )

        reason = read_message(error.response_body) or str(error)
        message = f"{self.name}: {reason.rstrip('.')}"

        if self._key:
            message = message.replace(self._key, "***")

        if status in QUESTION_REFUSED:
            return ModelError(message)

        if status == 404 or error.kind == "transport":
            message += f". Check that it is running, and {self.address_setting}"

        # An answer that is not JSON comes from another program.
        return ModelServiceError(
            message,
            temporary=error.kind in ("timeout", "transport")
            or status in TEMPORARY_STATUSES
            or status >= 500,
        )
