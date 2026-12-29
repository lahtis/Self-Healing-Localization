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
    """Tells more about a text. A service ignores what it does not support.

    Attributes:
        text: The text to translate.
        source_lang: Language of the text.
        target_lang: Language of the translation.
        context_type: What the text is, such as "button" or "menu".
        domain: Where the text is used, such as "desktop_ui" or "web".
        formality: "formal" or "informal".
        honorific: Polite style of Papago.
        glossary: Terms and their translations.
        glossary_id: Glossary saved in DeepL.
        keep_words: Words that are not translated, in addition to those in
            the glossary of SHL.
        style: Free description of the style. No service uses it yet.
        style_id: Style rules saved in DeepL.
        html_format: The text is HTML. SHL also notices this by itself.
        placeholder_pattern: Regular expression for placeholders of your own.
        key, screen, component: Key and place of the text. DeepL, Microsoft
            and Local get these as the context of the text.
        source_id, metadata: Your own information. It is not sent to the
            services.

    Example:
        request = TranslationRequest(
            text="How are you?",
            source_lang="en",
            target_lang="de",
            formality="formal",
        )
        result = translate_text_with_metadata(
            request.text,
            target_lang=request.target_lang,
            source_lang=request.source_lang,
            request=request,
        )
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
    keep_words: tuple[str, ...] = ()                 # e.g., ("Slack", "Signal")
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
        settings: list[Any] = [self.glossary_id, self.glossary]

        if self.keep_words:
            settings.append(sorted(set(self.keep_words)))
        elif not self.glossary:
            return self.glossary_id or ""

        return json.dumps(
            settings,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )

@dataclass
class TranslationResult:
    """The translation and where it came from.

    Attributes:
        translated_text: The translation.
        source: The service, such as "deepl".
        confidence: How certain the service is, if it tells.
        raw_response: The answer of the service, if it is kept.
        request_metadata: The request.
    """
    translated_text: str
    source: str                             # e.g., "mymemory", "libretranslate", "deepl", "google"
    confidence: float | None = None
    raw_response: dict[str, Any] | None = None
    request_metadata: TranslationRequest | None = None  # Retained execution footprint
