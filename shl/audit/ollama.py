"""
File: ollama.py — Audits with a language model on this computer.
Author: Tuomas Lähteenmäki
License: MIT
"""

from collections.abc import Sequence
from typing import Any

from shl.config import get_config_value
from shl.utils.safe_http_common import SafeHTTPError
from shl.utils.safe_local_http import is_allowed_local_url, safe_local_http_post

from .scoring import (
    INSTRUCTIONS,
    AuditError,
    AuditRequest,
    AuditScore,
    AuditServiceError,
    make_question,
    make_schema,
    read_answer,
)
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

        self.url = f"{address.rstrip('/')}/api/chat"

    def score(self, requests: Sequence[AuditRequest]) -> list[AuditScore | AuditError]:
        """Return the scores of a group of translations."""
        question: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": INSTRUCTIONS},
                {"role": "user", "content": make_question(requests)},
            ],
            "format": make_schema(len(requests)),
            "stream": False,
            "think": False,
            # The same text must get the same scores.
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_predict": MAX_ANSWER_TOKENS * (len(requests) + 1),
                "num_ctx": CONTEXT_TOKENS,
            },
        }

        try:
            answer = safe_local_http_post(self.url, question, self.settings.timeout)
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
        content = reply.get("content") if isinstance(reply, dict) else None
        return read_answer(content, len(requests))
