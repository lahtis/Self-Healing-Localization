"""
File: metadata.py — metadata for translation requests.
Author: Tuomas Lähteenmäki
Version: 0.3.1
License: MIT
Description: Data transfer objects (DTO) for standardizing localized text payloads,
             context preservation markers, and external provider results.
"""

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TranslationRequest:
    """
    Translation request schema with multi-level metadata execution context.

    Three tiers of attributes:
    1. Core Pipeline: text, source_lang, target_lang (All adapters)
    2. Context Controls: context_type, domain, formality, glossary, html_format (Advanced adapters)
    3. Engine Internal: key, screen, component, source_id, metadata (SHL tracking layer)
    """

    # Tier 1: Core Pipeline (All providers)
    text: str
    source_lang: str
    target_lang: str

    # Tier 2: Context Controls (DeepL, Google Cloud, Papago and LLM-backed routers)
    context_type: str | None = None                  # e.g., "button", "label", "menu", "tooltip"
    domain: str | None = None                        # e.g., "desktop_ui", "web", "mobile"
    formality: str | None = None                     # e.g., "formal", "informal"
    honorific: bool | None = None                    # Papago-specific: True = polite/honorific style
    glossary: dict[str, Any] | None = None           # e.g., {"Save": "Tallenna"}
    glossary_id: str | None = None                   # DeepL glossary ID
    style: str | None = None                         # Generic: "menu", "error", "formal"
    style_id: str | None = None                      # DeepL style_rules UUID
    html_format: bool = False                           # Explicit markup protection handling
    placeholder_pattern: str | None = None           # Regex for application-specific placeholders
   

    # Tier 3: Engine Internal Tracking
    key: str | None = None                           # e.g., "settings.save"
    screen: str | None = None                        # e.g., "settings", "main", "login"
    component: str | None = None                     # e.g., "save_button"
    source_id: str | None = None                     # e.g., "shl://settings/save_button"
    metadata: dict[str, Any] = field(default_factory=dict)  # Flexible extension dict

    @property
    def glossary_signature(self) -> str:
        """Identify the glossary settings, or "" when there are none.

        Stored translations are reused only for the same signature.
        """
        if not self.glossary:
            return self.glossary_id or ""

        return json.dumps(
            [self.glossary_id, self.glossary],
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )

@dataclass
class TranslationResult:
    """Standardized output container enclosing evaluated strings and transaction analytics."""
    translated_text: str
    source: str                             # e.g., "mymemory", "libretranslate", "deepl", "google"
    confidence: float | None = None
    raw_response: dict[str, Any] | None = None
    request_metadata: TranslationRequest | None = None  # Retained execution footprint
