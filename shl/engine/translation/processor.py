"""
File: shl/engine/translation/processor.py
Author: Tuomas Lähteenmäki
Version: 0.2.12
License: MIT
Description:
    Provider-independent preprocessing and postprocessing for SHL
    translation requests.

    Coordinates:
        - placeholder protection
        - HTML detection
        - HTML text processing
        - translation execution
        - HTML integrity validation

    Provider selection and provider-specific policy decisions belong
    to the Router.

    This module does not depend on TemplateLocalizer.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from re import Pattern

from .exceptions import NoTranslationError, TranslationError, UnchangedTranslationError
from .glossary import find_words
from .html import (
    HTMLDetector,
    HTMLTextProcessor,
    TranslationIntegrityValidator,
)
from .metadata import TranslationRequest
from .placeholder import (
    TOKEN_PATTERN,
    PlaceholderIntegrityError,
    PlaceholderProtector,
)

logger = logging.getLogger(__name__)

_DEFAULT_PLACEHOLDER_PATTERN = r"\{[^{}]*\}"


@dataclass(frozen=True)
class ProcessingResult:
    """
    Result of processing a TranslationRequest.

    Attributes:
        text:
            Final translated text after all restoration and validation.
        had_html:
            Whether HTML-like markup was detected in the original text.
        placeholder_count:
            Number of placeholders protected during processing.
        placeholder_lost:
            True when text is the original, because the service lost a
            placeholder.
    """

    text: str
    had_html: bool
    placeholder_count: int
    placeholder_lost: bool = False


class TranslationProcessor:
    """
    Process a TranslationRequest around an externally supplied translator.

    The translator is normally supplied by the Router after the Router
    has selected a provider.

    Expected translator interface:

        translator(request: TranslationRequest) -> str

    The processor does not select providers and does not know which
    provider is being used.
    """

    # Default placeholder pattern. Protects both {name} and {} style
    # placeholders so translation providers cannot mangle them.
    _DEFAULT_PLACEHOLDER_PATTERN = r"\{[^{}]*\}"

    # A label before a colon, such as "Saved: {}", with a protected token.
    _LABEL_RE = re.compile(
        rf"(\s*)(.*\w)(\s*[:：]\s*(?:{TOKEN_PATTERN}\W*)*)"
    )

    def __init__(
        self,
        translator: Callable[[TranslationRequest], str],
        *,
        placeholder_pattern: str | Pattern[str] | None = None,
        placeholder_matcher: (
            Callable[[str], list[tuple[int, int]]] | None
        ) = None,
    ) -> None:
        if not callable(translator):
            raise TypeError(
                "text_processor must be callable."
            )

        if (
            placeholder_pattern is not None
            and placeholder_matcher is not None
        ):
            raise ValueError(
                "Specify either placeholder_pattern "
                "or placeholder_matcher, not both."
            )

        self._translator = translator

        # If the caller did not provide a pattern or matcher, fall back
        # to the default pattern. This keeps placeholders such as
        # {name} and {} intact through translation.
        if (
            placeholder_pattern is None
            and placeholder_matcher is None
        ):
            placeholder_pattern = self._DEFAULT_PLACEHOLDER_PATTERN

        self._placeholder_pattern = placeholder_pattern
        self._placeholder_matcher = placeholder_matcher

        self._placeholder_protector: (
            PlaceholderProtector | None
        ) = None

        if (
            placeholder_pattern is not None
            or placeholder_matcher is not None
        ):
            self._placeholder_protector = PlaceholderProtector(
                pattern=placeholder_pattern,
                matcher=placeholder_matcher,
            )

    def process(
        self,
        request: TranslationRequest,
        *,
        process_html: bool | None = None,
    ) -> ProcessingResult:
        """
        Process and translate a TranslationRequest.

        The request itself is never modified.

        HTML handling can be controlled explicitly through process_html.
        When process_html is None, HTML is detected automatically.

        Placeholder protection is applied before translation and restored
        afterwards.

        HTML integrity is validated whenever HTML processing is enabled.
        """
        self._validate_request(request)

        text = request.text

        if not text:
            return ProcessingResult(
                text=text,
                had_html=False,
                placeholder_count=0,
            )

        had_html = HTMLDetector.contains_html(text)
        self._placeholder_lost = False

        if process_html is None:
            process_html = request.html_format or had_html

        if process_html and had_html:
            translated, placeholder_count = self._process_html(
                request
            )
        else:
            translated, placeholder_count = self._keep_words(
                request,
                self._process_plain,
            )

        return ProcessingResult(
            text=translated,
            had_html=had_html,
            placeholder_count=placeholder_count,
            placeholder_lost=self._placeholder_lost,
        )

    def _protect_words(
        self,
        request: TranslationRequest,
    ) -> tuple[str, PlaceholderProtector]:
        """Return the text with its placeholders and kept words protected."""

        def find(text: str) -> list[tuple[int, int]]:
            finder = self._create_placeholder_protector()
            spans = finder._get_spans(text) if finder is not None else []

            return spans + [
                (start, end)
                for start, end in find_words(text, request.keep_words)
                if all(end <= first or start >= last for first, last in spans)
            ]

        protector = PlaceholderProtector(matcher=find)
        return protector.protect(request.text), protector

    def _keep_words(
        self,
        request: TranslationRequest,
        translate: Callable[[TranslationRequest], tuple[str, int]],
    ) -> tuple[str, int]:
        """
        Translate a text so that its kept words are not translated.

        The text is first translated as it is, because a service that knows
        the word can also inflect it. Only if a word is lost, the text is
        translated again with the words protected. If that fails too, the
        next service is tried.
        """
        kept = Counter(
            request.text[start:end]
            for start, end in find_words(request.text, request.keep_words)
        )

        if not kept:
            return translate(request)

        text, protector = self._protect_words(request)

        if not self._has_words(text):
            return request.text, protector.protected_count()

        translated, count = translate(request)

        if all(translated.count(word) >= kept[word] for word in kept):
            return translated, count

        try:
            return (
                protector.restore(
                    self._translate(self._copy_request_with_text(request, text))
                ),
                protector.protected_count(),
            )
        except PlaceholderIntegrityError as error:
            raise NoTranslationError(
                f"A word of the glossary was lost: {', '.join(kept)}"
            ) from error

    def _create_placeholder_protector(
        self,
    ) -> PlaceholderProtector | None:
        """
        Create a fresh placeholder protector for one translation scope.

        HTML text nodes must not share validation state because each node
        is translated independently.
        """
        if (
            self._placeholder_pattern is None
            and self._placeholder_matcher is None
        ):
            return None

        return PlaceholderProtector(
            pattern=self._placeholder_pattern,
            matcher=self._placeholder_matcher,
        )

    def _process_plain(
        self,
        request: TranslationRequest,
    ) -> tuple[str, int]:
        """
        Translate a normal TranslationRequest.

        If placeholder protection fails (the provider loses a token),
        retry without protection. If the retry also loses any original
        placeholder, fall back to the original text so that the caller
        can choose another provider.
        """
        protector = self._create_placeholder_protector()

        translation_request = self._prepare_request(
            request,
            protector,
        )

        translated = self._translate(
            translation_request
        )

        if protector is not None:
            try:
                protector.validate(translated)
                translated = protector.restore(
                    translated
                )
            except PlaceholderIntegrityError:
                logger.warning(
                    "Placeholder lost in translation for %r; "
                    "retrying without protection.",
                    request.text,
                )

                # Retry without placeholder protection.
                retry_text = self._translate(request)

                if retry_text and self._placeholders_preserved(
                    request.text,
                    retry_text,
                ):
                    return retry_text, 0

                # Fallback to the original text.
                self._placeholder_lost = True
                return request.text, 0

        return (
            translated,
            (
                protector.protected_count()
                if protector is not None
                else 0
            ),
        )

    def _process_html(
        self,
        request: TranslationRequest,
    ) -> tuple[str, int]:
        """
        Translate textual content inside HTML while preserving markup.

        Each textual HTML node receives its own placeholder protection
        scope. This prevents placeholders from one node from being
        incorrectly validated against another node's translation.
        """

        placeholder_count = 0

        def translate_text_node(
            node_text: str,
        ) -> str:
            nonlocal placeholder_count

            translated, count = self._keep_words(
                self._copy_request_with_text(request, node_text),
                translate_node_request,
            )
            placeholder_count += count

            # Services drop the spaces around a text, which would join
            # words on both sides of a tag.
            text = node_text.strip()

            if not text:
                return node_text

            start = node_text.index(text)

            return (
                node_text[:start]
                + translated.strip()
                + node_text[start + len(text):]
            )

        def translate_node_request(
            node_request: TranslationRequest,
        ) -> tuple[str, int]:
            protector = self._create_placeholder_protector()

            prepared_request = self._prepare_request(
                node_request,
                protector,
            )

            if not self._has_words(prepared_request.text):
                translated = prepared_request.text
            else:
                translated = self._translate(
                    prepared_request
                )

            if protector is not None:
                try:
                    protector.validate(translated)
                    return (
                        protector.restore(translated),
                        protector.protected_count(),
                    )
                except PlaceholderIntegrityError:
                    logger.warning(
                        "Placeholder lost in HTML translation for %r; "
                        "falling back to the original node text.",
                        node_request.text,
                    )
                    return node_request.text, 0

            return translated, 0

        processor = HTMLTextProcessor(
            translate_text_node
        )

        translated_html = processor.process(
            request.text
        )

        TranslationIntegrityValidator.validate_html(
            request.text,
            translated_html,
        )

        return translated_html, placeholder_count

    def _find_placeholders(self, text: str) -> list[str]:
        """Return the placeholders in a text, using the configured syntax."""
        if self._placeholder_matcher is not None:
            return [
                text[start:end]
                for start, end in self._placeholder_matcher(text)
            ]

        if self._placeholder_pattern is None:
            return []

        return [
            match.group(0)
            for match in re.finditer(self._placeholder_pattern, text)
        ]

    def _placeholders_preserved(
        self,
        original: str,
        translated: str,
    ) -> bool:
        """
        Return True when the translated text has exactly the same
        placeholders as the original: none lost, added or duplicated.
        Their order may differ.
        """
        return Counter(self._find_placeholders(original)) == Counter(
            self._find_placeholders(translated)
        )

    @staticmethod
    def _has_words(text: str) -> bool:
        """
        Return True when text has letters outside the protected tokens.

        Punctuation, numbers and placeholders are not sent to a service on
        their own, because it can only return them unchanged.
        """
        return any(
            character.isalpha()
            for character in re.sub(TOKEN_PATTERN, "", text)
        )

    def _prepare_request(
        self,
        request: TranslationRequest,
        protector: PlaceholderProtector | None,
    ) -> TranslationRequest:
        """
        Create the request sent to the translator.

        The original TranslationRequest remains unchanged.
        """
        text = request.text

        if protector is not None:
            text = protector.protect(text)

        return self._copy_request_with_text(
            request,
            text,
        )

    def _translate(
        self,
        request: TranslationRequest,
    ) -> str:
        """
        Execute the externally supplied translation callable.
        """
        try:
            translated = self._translator(request)
        except UnchangedTranslationError:
            label = self._translate_label(request)

            if label is None:
                raise

            return label

        if not isinstance(translated, str):
            raise TypeError(
                "translator must return a string."
            )

        if translated.strip() == request.text.strip():
            return self._translate_label(request) or translated

        return translated

    def _translate_label(
        self,
        request: TranslationRequest,
    ) -> str | None:
        """
        Translate the label of a text such as "Saved: {}" on its own.

        A service may return such a text unchanged, although it knows the
        word. Return None when there is no label or it does not change
        either, as with a name.
        """
        match = self._LABEL_RE.fullmatch(request.text)

        if match is None:
            return None

        start, label, end = match.groups()

        try:
            translated = self._translator(
                self._copy_request_with_text(request, label)
            )
        except TranslationError:
            return None

        # A service may add a full stop to a single word.
        translated = translated.strip().rstrip(".:：")

        if not translated or translated == label:
            return None

        return f"{start}{translated}{end}"

    @staticmethod
    def _copy_request_with_text(
        request: TranslationRequest,
        text: str,
    ) -> TranslationRequest:
        """
        Create a TranslationRequest with only the text replaced.

        All request metadata is preserved.
        """
        return replace(
            request,
            text=text,
            metadata=dict(request.metadata),
        )

    @staticmethod
    def _validate_request(
        request: TranslationRequest,
    ) -> None:
        """
        Validate the incoming TranslationRequest.
        """
        if not isinstance(
            request,
            TranslationRequest,
        ):
            raise TypeError(
                "request must be a TranslationRequest."
            )

        if not isinstance(request.text, str):
            raise TypeError(
                "request.text must be a string."
            )

        if not isinstance(request.source_lang, str):
            raise TypeError(
                "request.source_lang must be a string."
            )

        if not isinstance(request.target_lang, str):
            raise TypeError(
                "request.target_lang must be a string."
            )

        if not isinstance(request.html_format, bool):
            raise TypeError(
                "request.html_format must be a boolean."
            )

        if not isinstance(request.metadata, dict):
            raise TypeError(
                "request.metadata must be a dictionary."
            )


def process_translation(
    request: TranslationRequest,
    translator: Callable[[TranslationRequest], str],
    *,
    process_html: bool | None = None,
    placeholder_pattern: str | Pattern[str] | None = None,
    placeholder_matcher: (
        Callable[[str], list[tuple[int, int]]] | None
    ) = None,
) -> str:
    """
    Convenience wrapper around TranslationProcessor.

    Returns only the final translated text.
    """
    processor = TranslationProcessor(
        translator,
        placeholder_pattern=placeholder_pattern,
        placeholder_matcher=placeholder_matcher,
    )

    return processor.process(
        request,
        process_html=process_html,
    ).text


__all__ = [
    "ProcessingResult",
    "TranslationProcessor",
    "process_translation",
]
