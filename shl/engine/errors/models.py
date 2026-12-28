"""
File: shl/engine/errors/models.py
Author: Tuomas Lähteenmäki
Version: 0.2.10
License: MIT
Description:
    Data models for normalized SHL translation service errors.

    Defines immutable data structures used to represent normalized
    provider errors after they have been processed by the generic
    error parser.

    The models are provider-independent and contain both the SHL
    normalized error information and relevant provider-specific
    diagnostic details.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NormalizedError:
    code: str
    provider: str
    message: str | None = None
    temporary: bool = False
    retryable: bool = False
    http_status: int | None = None
    provider_code: str | None = None
    details: Any | None = None
