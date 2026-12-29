"""
File: shl/engine/translation/memory/memory_manager.py
Author: Tuomas Lähteenmäki
Version: 0.2.17
License: MIT
Description:
    Provider-independent translation memory management for SHL.
"""

import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from shl.config.policy_manager import ConfigManager
from shl.language_parser import LanguageParser

from ..html import same_html_tags
from ..placeholder import same_placeholders
from .private_mymemory import (
    MyMemoryAlreadyExistsError,
    MyMemoryError,
    MyMemoryNotFoundError,
    PrivateMyMemoryBackend,
)

logger = logging.getLogger(__name__)

# Largest number of results MyMemory.dev returns for one search. Its
# default is 10, which can leave out an exact match when many similar
# texts or languages are stored.
MAX_SEARCH_RESULTS = 100


@dataclass(frozen=True)
class StoredTranslation:
    """A translation found in the translation memory."""

    source_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    style_id: str = ""
    glossary: str = ""
    context: str = ""
    uuid: str | None = None
    similarity: float | None = None


class MemoryManager:
    """The optional translation memory in MyMemory.dev.

    Args:
        config_manager: Settings that are used instead of
            shl-policy-config.json.
    """

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
    ) -> None:
        self.config_manager = (
            config_manager
            or ConfigManager()
        )

        self.language_parser = LanguageParser()

        self._private_mymemory: PrivateMyMemoryBackend | None = None

        self._private_mymemory_disabled = False

        self._lock = threading.Lock()

    def _get_private_mymemory(
        self,
    ) -> PrivateMyMemoryBackend | None:
        """Return the configured private MyMemory backend."""
        if self._private_mymemory_disabled:
            return None

        settings = self.config_manager.get_memory_settings(
            "private_mymemory"
        )

        if not settings.get("enabled", False):
            return None

        # The space is created only once, and no thread gets the backend
        # before its space is known.
        with self._lock:
            if self._private_mymemory is None:
                self._private_mymemory = self._create_private_mymemory(settings)

            return self._private_mymemory

    def _create_private_mymemory(
        self,
        settings: dict[str, Any],
    ) -> PrivateMyMemoryBackend:
        """Create the backend and find or create its space."""
        configured_uuid = settings.get("space_uuid")

        backend = PrivateMyMemoryBackend(
            api_key_env=settings.get("requires_env", "MYMEMORY_DEV_API_KEY"),
            space_uuid=configured_uuid,
            timeout=int(settings.get("timeout", 30)),
        )

        try:
            resolved_uuid = backend.ensure_space(
                name=settings.get("space_name", "SHL Private Memory"),
            )
        except MyMemoryError:
            if configured_uuid:
                # The space is known, so the next request can use it.
                self._private_mymemory = backend
            raise

        if resolved_uuid != configured_uuid:
            self.config_manager.set_memory_setting(
                "private_mymemory",
                "space_uuid",
                resolved_uuid,
            )

        return backend

    def search_translation(
        self,
        source_text: str,
        source_lang: str,
        target_lang: str,
        style_id: str | None = None,
        glossary: str = "",
        context: str = "",
        placeholder_pattern: str | None = None,
    ) -> str | None:
        """
        Search the private translation memory for an exact source
        text and matching language pair.

        MyMemory.dev performs the semantic search. SHL then validates
        the returned memory entries against the canonical language
        pair and stored source text before accepting a translation.
        A translation whose placeholders or HTML tags differ from the
        source text is skipped, so that the text is translated again.

        Returns:
            The stored translation if a suitable memory entry exists.
            None if no suitable entry is found or memory is disabled.
        """
        try:
            backend = self._get_private_mymemory()

            if backend is None:
                return None

            for entry in self._matching_memories(
                backend,
                source_text,
                source_lang,
                target_lang,
                style_id,
                glossary,
                context,
            ):
                if not same_placeholders(
                    source_text,
                    entry.translated_text,
                    placeholder_pattern,
                ):
                    logger.warning(
                        "Ignoring a stored translation with wrong "
                        "placeholders for %r.",
                        source_text,
                    )
                    continue

                if not same_html_tags(source_text, entry.translated_text):
                    logger.warning(
                        "Ignoring a stored translation with wrong "
                        "HTML tags for %r.",
                        source_text,
                    )
                    continue

                logger.debug(
                    "Translation memory hit: %s -> %s (style=%s)",
                    source_lang,
                    target_lang,
                    style_id or "",
                )

                return entry.translated_text

            logger.debug(
                "No translation memory hit for %s -> %s (style=%s).",
                source_lang,
                target_lang,
                style_id or "",
            )

            return None

        except MyMemoryError as error:
            error_text = str(error)

            if "Space limit reached" in error_text:
                self._private_mymemory_disabled = True

                logger.warning(
                    "MyMemory.dev memory disabled for this session: "
                    "space limit reached."
                )

                return None

            logger.warning(
                "MyMemory.dev translation memory search failed: %s",
                error,
            )

            return None

        except (TypeError, ValueError) as error:
            logger.warning(
                "Translation memory search validation failed: %s",
                error,
            )

            return None

    def find_translations(
        self,
        query: str,
        source_lang: str | None = None,
        target_lang: str | None = None,
        limit: int = 20,
    ) -> list[StoredTranslation]:
        """
        Find stored translations by words or by meaning.

        Unlike search_translation(), the text does not have to match
        exactly. The query may be in any language. Other notes in the
        same space are left out.

        Args:
            query: Text to look for
            source_lang: Only translations from this language
            target_lang: Only translations into this language
            limit: Largest number of translations to return

        Returns:
            Matching translations, best match first. An empty list if
            nothing was found or the memory is disabled.

        Raises:
            ValueError: If the query is empty, the limit is below 1 or a
                language is unknown.
            MyMemoryError: If the service rejects the search.
        """
        if not isinstance(query, str) or not query.strip():
            raise ValueError("A search query is required.")

        if limit < 1:
            raise ValueError("The limit must be at least 1.")

        source = self.language_parser.get_text_id(source_lang) if source_lang else None
        target = self.language_parser.get_text_id(target_lang) if target_lang else None

        backend = self._get_private_mymemory()

        if backend is None:
            return []

        found = [
            entry
            for entry in self._search_entries(backend, query)
            if (source is None or self._language_id(entry.source_lang) == source)
            and (target is None or self._language_id(entry.target_lang) == target)
        ]

        return found[:limit]

    def _language_id(self, language: str) -> str | None:
        """Return the identity of a stored language, None if unknown."""
        try:
            return self.language_parser.get_text_id(language)
        except (TypeError, ValueError):
            logger.debug("Memory entry has an unknown language: %s", language)
            return None

    def _search_entries(
        self,
        backend: PrivateMyMemoryBackend,
        query: str,
    ) -> Iterator[StoredTranslation]:
        """Search the SHL space and yield the results that SHL has stored."""
        results = backend.search(
            query=query,
            space_uuid=backend.space_uuid,
            limit=MAX_SEARCH_RESULTS,
        )

        for result in results:
            memory = self._parse_memory_content(
                self._extract_memory_content(result) or ""
            )

            if memory is None:
                continue

            details = result if isinstance(result, dict) else {}

            yield StoredTranslation(
                source_text=memory["source"],
                translated_text=memory["translation"],
                source_lang=memory["source_language"],
                target_lang=memory["target_language"],
                style_id=memory.get("style", ""),
                glossary=memory.get("glossary", ""),
                context=memory.get("context", ""),
                uuid=details.get("uuid"),
                similarity=details.get("similarity"),
            )

    def _matching_memories(
        self,
        backend: PrivateMyMemoryBackend,
        source_text: str,
        source_lang: str,
        target_lang: str,
        style_id: str | None,
        glossary: str,
        context: str,
    ) -> Iterator[StoredTranslation]:
        """Yield every exact match.

        The search is semantic, so each result is checked: source text,
        language pair, style, glossary and context must all be the same.
        """
        source = self.language_parser.get_text_id(source_lang)
        target = self.language_parser.get_text_id(target_lang)
        text = source_text.replace("\r\n", "\n").strip()

        for entry in self._search_entries(backend, source_text):
            if (
                entry.source_text == text
                and entry.style_id == (style_id or "").strip()
                and entry.glossary == glossary.strip()
                and entry.context == context.strip()
                and self._language_id(entry.source_lang) == source
                and self._language_id(entry.target_lang) == target
            ):
                yield entry

    def delete_translation(
        self,
        source_text: str,
        source_lang: str,
        target_lang: str,
        style_id: str | None = None,
        glossary: str = "",
        context: str = "",
    ) -> int:
        """
        Delete the stored translations of a text, for example a wrong one.

        Only entries that search_translation() would accept are deleted:
        the source text, language pair, style, glossary and context must
        match.
        On a free MyMemory.dev plan the deletion is permanent.

        Returns:
            Number of deleted entries. 0 if none matched or the memory
            is disabled.

        Raises:
            MyMemoryError: If the service rejects a search or deletion.
        """
        backend = self._get_private_mymemory()

        if backend is None:
            return 0

        # Collect first, so that nothing is deleted if the search fails.
        uuids = {
            entry.uuid
            for entry in self._matching_memories(
                backend,
                source_text,
                source_lang,
                target_lang,
                style_id,
                glossary,
                context,
            )
            if entry.uuid
        }
        deleted = 0

        for uuid in uuids:
            try:
                backend.delete_memory(uuid)
                deleted += 1
            except MyMemoryNotFoundError:
                logger.debug("Memory entry was already deleted.")

        return deleted

    @staticmethod
    def _extract_memory_content(
        result: Any,
    ) -> str | None:
        """
        Extract memory content from a MyMemory.dev search result.
        """
        if isinstance(result, str):
            return result

        if not isinstance(result, dict):
            return None

        content = result.get("content")

        if isinstance(content, str):
            return content

        memory = result.get("memory")

        if isinstance(memory, dict):
            content = memory.get("content")

            if isinstance(content, str):
                return content

        return None

    @staticmethod
    def _parse_memory_content(
        content: str,
    ) -> dict[str, str] | None:
        """
        Parse SHL translation memory content.

        Expected format:

            Source language: ...
            Target language: ...
            Source: ...
            Translation: ...
            Style: ...
            Glossary: ... (only when a glossary or a context was used)
            Context: ... (only when a context was used)

        A value can have several lines: it continues until the next
        field in this order begins.
        """
        fields = (
            ("source_language", "Source language:"),
            ("target_language", "Target language:"),
            ("source", "Source:"),
            ("translation", "Translation:"),
            ("style", "Style:"),
            ("glossary", "Glossary:"),
            ("context", "Context:"),
        )

        collected: dict[str, list[str]] = {}
        current: list[str] | None = None

        for line in content.replace("\r\n", "\n").split("\n"):
            if len(collected) < len(fields):
                key, prefix = fields[len(collected)]

                if line.startswith(prefix):
                    current = collected[key] = [line[len(prefix):]]
                    continue

            if current is not None:
                current.append(line)

        values = {
            key: "\n".join(lines).strip()
            for key, lines in collected.items()
        }

        required = (
            "source_language",
            "target_language",
            "source",
            "translation",
        )

        if not all(values.get(key) for key in required):
            return None

        return values

    def store_translation(
        self,
        source_text: str,
        translated_text: str,
        source_lang: str,
        target_lang: str,
        style_id: str | None = None,
        glossary: str = "",
        context: str = "",
    ) -> dict[str, Any] | None:
        """Store a successful translation in the enabled memory backend."""
        try:
            backend = self._get_private_mymemory()

            if backend is None:
                return None

            content = (
                f"Source language: {source_lang}\n"
                f"Target language: {target_lang}\n"
                f"Source: {source_text}\n"
                f"Translation: {translated_text}\n"
                f"Style: {style_id or ''}"
            )

            if glossary or context:
                content += f"\nGlossary: {glossary}"

            if context:
                content += f"\nContext: {context}"

            return backend.add_memory(
                content=content,
                memory_type="note",
            )

        except MyMemoryAlreadyExistsError:
            # The translation was already stored.
            # This is normal when the same text is translated again.
            logger.debug(
                "Translation already exists in MyMemory.dev, skipping"
            )

            return None

        except MyMemoryError as error:
            error_text = str(error)

            if "Space limit reached" in error_text:
                self._private_mymemory_disabled = True

                logger.warning(
                    "MyMemory.dev memory disabled for this session: "
                    "space limit reached."
                )

                return None

            logger.warning(
                "MyMemory.dev Translation memory storage failed: %s",
                error,
            )

            return None


