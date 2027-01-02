"""
File: groups.py — Translates several texts at once when a program is preloaded.
Author: Tuomas Lähteenmäki
License: MIT
Description:
    A language model translates many texts as fast as one, and a free plan may
    allow only a few requests in a minute. The other services get one text at
    a time.
"""

import logging
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING

from shl.audit import get_translation_service

from .exceptions import TranslationError
from .language_models.services import SERVICES
from .metadata import TranslationRequest, context_request
from .router import translate_next_group

if TYPE_CHECKING:
    from shl.engine.preload import ServiceWatch

logger = logging.getLogger(__name__)

_LANGUAGE_MODELS = {name.lower() for name in SERVICES}


class GroupTranslator:
    """Translates texts one by one, but asks for the next ones beforehand.

    Args:
        requests: The texts by their keys, in the order in which they are
            translated. The languages must be the same.
    """

    def __init__(self, requests: dict[str, TranslationRequest]) -> None:
        self._waiting = dict(requests)
        self._ready: dict[str, str] = {}

        # The service that made the previous translation.
        self._service: str | None = None

        # True after a group has failed, until a language model answers again.
        self._paused = False

    def translate(
        self, key: str, translate_one: Callable[[], str | None]
    ) -> str | None:
        """Return the translation of a key.

        translate_one is called if the text was not translated in a group.
        """
        request = self._waiting.pop(key, None)

        if request is not None and not self._paused:
            self._translate_group(key, request)

        if key in self._ready:
            return self._ready.pop(key)

        translated = translate_one()

        if request is not None and translated:
            self._service = get_translation_service(
                request.text, translated, request.target_lang, request.source_lang
            )
            self._paused = self._paused and self._service not in _LANGUAGE_MODELS

        return translated

    def _translate_group(self, key: str, request: TranslationRequest) -> None:
        try:
            answers = translate_next_group(
                [request, *self._waiting.values()], self._service
            )
        except TranslationError as error:
            logger.warning("The next text is translated alone: %s", error)
            self._paused = True
            return

        # A text without an answer is not sent in a group again.
        for name, answer in zip([key, *self._waiting], answers, strict=False):
            self._waiting.pop(name, None)

            if answer:
                self._ready[name] = answer


def translate_in_group(
    services: "ServiceWatch",
    groups: GroupTranslator,
    key: str,
    translate_text: Callable[..., str | None],
    source_lang: str,
    target_lang: str,
    context: str | None,
    text: str,
) -> str | None:
    """Translate a text when a program is preloaded, in a group if it is there.

    Raises:
        LanguageNotSupportedError: No service has the languages.
    """
    return services.translate(
        partial(
            groups.translate,
            key,
            partial(
                translate_text,
                text=text,
                target_lang=target_lang,
                source_lang=source_lang,
                request=context_request(text, source_lang, target_lang, context),
                raise_on_language_not_supported=True,
                raise_on_no_answer=True,
            ),
        )
    )
