"""
File: ollama.py — Audits with a language model on this computer.
Author: Tuomas Lähteenmäki
License: MIT
"""

import json
from typing import Any

from shl.config import get_config_value
from shl.utils.safe_http_common import SafeHTTPError, read_limited_response
from shl.utils.safe_local_http import (
    is_allowed_local_url,
    safe_local_http_post,
    safe_local_urlopen,
)

from .models import AuditModel
from .scoring import AuditError, AuditServiceError
from .settings import AuditSettings, AuditSettingsError

# Enough for one text. A model that does not stop is cut here.
MAX_ANSWER_TOKENS = 200

# How much the model can see at once: the question and the answer. If this is
# not told, Ollama can leave out the start of a long question without an error.
CONTEXT_TOKENS = 16384


class OllamaAuditor:
    """Asks a model in Ollama. The address is in shl-config.json."""

    def __init__(self, settings: AuditSettings) -> None:
        self.settings = settings
        address = get_config_value("providers.ollama.url")

        if not address or not is_allowed_local_url(address):
            raise AuditSettingsError(
                "providers.ollama.url in ~/.config/shl/shl-config.json must be an "
                "address on this computer or in the internal network"
            )

        self.url = f"{address.rstrip('/')}/api"

    def list_models(self) -> list[AuditModel]:
        """Return the models that have been downloaded to Ollama."""
        try:
            with safe_local_urlopen(f"{self.url}/tags", self.settings.timeout) as reply:
                found = json.loads(read_limited_response(reply))["models"]
            # Ollama tells when a model was downloaded, not how old it is.
            return [AuditModel(model["name"]) for model in found]
        except SafeHTTPError as error:
            raise AuditServiceError(f"Ollama: {error}") from error
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise AuditServiceError("Ollama did not give its models") from error

    def ask(
        self,
        instructions: str,
        data: str,
        schema: dict[str, Any],
        count: int,
    ) -> object:
        """Return the answer of the model to a question about count texts."""
        question: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": data},
            ],
            "format": schema,
            "stream": False,
            "think": False,
            # The same text must get the same scores.
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_predict": MAX_ANSWER_TOKENS * (count + 1),
                "num_ctx": CONTEXT_TOKENS,
            },
        }

        try:
            answer = safe_local_http_post(
                f"{self.url}/chat", question, self.settings.timeout
            )
        except SafeHTTPError as error:
            message = f"Ollama: {error.response_body or error}"

            if error.kind in ("timeout", "transport"):
                raise AuditServiceError(message, temporary=True) from error

            if error.kind in ("http_status", "security"):
                # From 500 on the fault is in the server and may pass.
                temporary = (error.status_code or 0) >= 500
                raise AuditServiceError(message, temporary) from error

            raise AuditError(message) from error

        reply = answer.get("message")
        return reply.get("content") if isinstance(reply, dict) else None
