"""
File: cloud.py — Audits with ChatGPT, Gemini and Claude.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    The texts are sent to the service, and the user pays for the tokens. The
    addresses are the official ones, so they are not settings. A key is sent
    only in a header, and it is never shown.
"""

import json
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import quote

from shl.engine.translation.exceptions import RateLimitExceededError
from shl.engine.translation.usage_tracker import UsageTracker
from shl.utils.env_loader import get_env_value
from shl.utils.safe_http import safe_json_request
from shl.utils.safe_http_common import SafeHTTPError

from .models import AuditModel, make_time
from .scoring import AuditError, AuditServiceError
from .settings import AuditSettings, AuditSettingsError, make_key_message

# For one text, and for the thinking of the model before the answer. The
# thinking is a part of the answer in the limits of the services.
MAX_ANSWER_TOKENS = 200
MAX_THINKING_TOKENS = 25000

# Statuses that may pass. All from 500 on do too.
TEMPORARY_STATUSES = (408, 409, 429)

# How many models are asked at once. It is the largest that is allowed.
MAX_MODELS = 1000

# The services do not accept these in a schema, or not all of them do. SHL
# checks the numbers itself when it reads the answer.
_LIMITS = ("minimum", "maximum", "minItems", "maxItems")


def make_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Return the schema in the form that all the services accept."""
    strict = {name: value for name, value in schema.items() if name not in _LIMITS}

    if "properties" in strict:
        strict["additionalProperties"] = False
        strict["properties"] = {
            name: make_strict_schema(value)
            for name, value in strict["properties"].items()
        }

    if "items" in strict:
        strict["items"] = make_strict_schema(strict["items"])

    return strict


def _read_message(body: str | None) -> str:
    """Return the explanation of the service in its error, or ""."""
    try:
        message = json.loads(body or "")["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return ""

    letters = (letter if letter.isprintable() else " " for letter in str(message))
    return " ".join("".join(letters).split())[:300]


class CloudAuditor(ABC):
    """What the paid services have in common."""

    name: str

    def __init__(self, settings: AuditSettings) -> None:
        self.settings = settings
        self._usage = UsageTracker()

        if not settings.requires_env:
            raise AuditSettingsError(
                f"audit.{self.name}.requires_env must have the name of the API key"
            )

        self.key_variable = settings.requires_env[0]
        self._key = (get_env_value(self.key_variable) or "").strip()

        if not self._key:
            raise AuditSettingsError(make_key_message(self.name, [self.key_variable]))

    @abstractmethod
    def _headers(self) -> dict[str, str]:
        """Return the headers that have the key."""

    @abstractmethod
    def _make_question(
        self, instructions: str, data: str, schema: dict[str, Any], max_tokens: int
    ) -> tuple[str, dict[str, Any]]:
        """Return the address and the content of a question."""

    @abstractmethod
    def _count_tokens(self, reply: dict[str, Any]) -> int:
        """Return how many tokens the user pays for."""

    @abstractmethod
    def _read_text(self, reply: dict[str, Any]) -> str:
        """Return the text of the answer. Raise AuditError if it has none."""

    @abstractmethod
    def list_models(self) -> list[AuditModel]:
        """Return the models that can be used with the key."""

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        count: int,
    ) -> object:
        """Return the answer of the model to a question about count texts."""
        service = self.name.lower()

        try:
            self._usage.check(service)
        except RateLimitExceededError as error:
            raise AuditServiceError(str(error)) from error

        url, question = self._make_question(
            instructions,
            data,
            make_strict_schema(schema),
            MAX_THINKING_TOKENS + MAX_ANSWER_TOKENS * (count + 1),
        )
        reply = self._request(url, question)

        # Also a wrong answer costs.
        try:
            tokens = self._count_tokens(reply)
        except (KeyError, TypeError, AttributeError):
            tokens = 0

        self._usage.add(service, tokens)

        try:
            return self._read_text(reply)
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise AuditError("the answer of the service has a wrong form") from error

    def _request(
        self, url: str, question: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            return safe_json_request(
                url, self._headers(), question, self.settings.timeout
            )
        except SafeHTTPError as error:
            raise self._make_error(error) from error

    def _make_error(self, error: SafeHTTPError) -> AuditServiceError:
        status = error.status_code or 0

        if status == 401:
            return AuditServiceError(
                f"{self.name} did not accept the key in {self.key_variable}"
            )

        message = (_read_message(error.response_body) or str(error)).replace(
            self._key, "***"
        )

        if status == 404:
            message += f". See the models with: shl audit --models {self.name}"

        return AuditServiceError(
            f"{self.name}: {message}",
            temporary=error.kind in ("timeout", "transport")
            or status in TEMPORARY_STATUSES
            or status >= 500,
        )


class ChatGPTAuditor(CloudAuditor):
    """The Responses API of OpenAI."""

    name = "ChatGPT"
    url = "https://api.openai.com/v1"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}"}

    def _make_question(
        self, instructions: str, data: str, schema: dict[str, Any], max_tokens: int
    ) -> tuple[str, dict[str, Any]]:
        return f"{self.url}/responses", {
            "model": self.settings.model,
            "instructions": instructions,
            "input": data,
            "max_output_tokens": max_tokens,
            # The service does not keep the texts for later requests.
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "audit",
                    "strict": True,
                    "schema": schema,
                }
            },
        }

    def _count_tokens(self, reply: dict[str, Any]) -> int:
        return int(reply["usage"]["total_tokens"])

    def _read_text(self, reply: dict[str, Any]) -> str:
        if reply["status"] != "completed":
            raise AuditError("the model did not finish its answer")

        parts = [
            part
            for item in reply["output"]
            if item["type"] == "message"
            for part in item["content"]
        ]

        if any(part["type"] == "refusal" for part in parts):
            raise AuditError("the model refused to answer")

        return "".join(part["text"] for part in parts if part["type"] == "output_text")

    def list_models(self) -> list[AuditModel]:
        # The service does not tell which of them can answer with text.
        return [
            AuditModel(model["id"], make_time(model.get("created")))
            for model in self._request(f"{self.url}/models").get("data", [])
        ]


class GeminiAuditor(CloudAuditor):
    """The generateContent API of Google, which does not save the texts for later."""

    name = "Gemini"
    url = "https://generativelanguage.googleapis.com/v1beta/models"

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._key}

    def _make_question(
        self, instructions: str, data: str, schema: dict[str, Any], max_tokens: int
    ) -> tuple[str, dict[str, Any]]:
        model = quote(self.settings.model, safe="")
        return f"{self.url}/{model}:generateContent", {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": data}]}],
            "generationConfig": {
                "maxOutputTokens": max_tokens,
                "responseFormat": {
                    "text": {"mimeType": "APPLICATION_JSON", "schema": schema}
                },
            },
        }

    def _count_tokens(self, reply: dict[str, Any]) -> int:
        return int(reply["usageMetadata"]["totalTokenCount"])

    def _read_text(self, reply: dict[str, Any]) -> str:
        if not reply.get("candidates"):
            raise AuditError("the model refused to answer")

        candidate = reply["candidates"][0]

        if candidate.get("finishReason") != "STOP":
            raise AuditError("the model did not finish its answer")

        return "".join(
            part.get("text", "")
            for part in candidate["content"]["parts"]
            if not part.get("thought")
        )

    def list_models(self) -> list[AuditModel]:
        # The service does not tell when a model was published.
        return [
            AuditModel(model["name"].removeprefix("models/"))
            for model in self._request(f"{self.url}?pageSize={MAX_MODELS}").get(
                "models", []
            )
            if "generateContent" in model.get("supportedGenerationMethods", [])
        ]


class ClaudeAuditor(CloudAuditor):
    """The Messages API of Anthropic."""

    name = "Claude"
    url = "https://api.anthropic.com/v1"
    version = "2026-10-21"

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self._key, "anthropic-version": self.version}

    def _make_question(
        self, instructions: str, data: str, schema: dict[str, Any], max_tokens: int
    ) -> tuple[str, dict[str, Any]]:
        return f"{self.url}/messages", {
            "model": self.settings.model,
            "max_tokens": max_tokens,
            "system": instructions,
            "messages": [{"role": "user", "content": data}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}},
        }

    def _count_tokens(self, reply: dict[str, Any]) -> int:
        usage = reply["usage"]
        return int(usage["input_tokens"]) + int(usage["output_tokens"])

    def _read_text(self, reply: dict[str, Any]) -> str:
        if reply["stop_reason"] == "refusal":
            raise AuditError("the model refused to answer")

        if reply["stop_reason"] != "end_turn":
            raise AuditError("the model did not finish its answer")

        return "".join(
            block["text"] for block in reply["content"] if block["type"] == "text"
        )

    def list_models(self) -> list[AuditModel]:
        models = []

        for model in self._request(f"{self.url}/models?limit={MAX_MODELS}").get(
            "data", []
        ):
            capabilities = model.get("capabilities") or {}
            answers = capabilities.get("structured_outputs") or {}

            if answers.get("supported", True):
                models.append(AuditModel(model["id"], model.get("created_at") or ""))

        return models
