"""
File: shl/engine/core.py
Author: Tuomas Lähteenmäki
Version: 0.3.3
License: MIT
Description:
    Central localization engine for the Self-Healing Localization Layer.

    Responsibilities:
    - Manages UI localization through Localizer.
    - Manages AI prompt templates through TemplateLocalizer.
    - Ensures languages exist across both systems.
    - Validates and normalizes language codes.
    - Manages GLFM language fallback chains.
    - Synchronizes localized keys and templates.
    - Provides optional machine translation through the translation layer.
    - Provides a preload() generator that yields PreloadEvent instances.

    Translation providers, provider failover, provider policies, retries,
    provider registries, and translation caching are handled by the
    translation subsystem rather than by this class.
"""

import logging
import threading
from datetime import date, datetime, time
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shl.config.settings import get_project_base_lang, load_settings, to_bool
from shl.date_format import FormatRule
from shl.engine.localizer import Localizer
from shl.engine.preload import (
    BASE_LANG_MISSING,
    KIND_GLFM,
    KIND_LANGUAGE,
    KIND_READY,
    KIND_SCAN,
    KIND_TRANSLATE,
    PROBLEM_LANGUAGE,
    PROBLEM_MESSAGES,
    PROBLEM_SOURCE_LANGUAGE,
    PreloadEvent,
    ServiceWatch,
)
from shl.engine.template_localizer import TemplateLocalizer
from shl.engine.translation import get_own_translation, translate_text
from shl.engine.translation.exceptions import LanguageNotSupportedError
from shl.engine.translation.groups import GroupTranslator, translate_in_group
from shl.engine.translation.metadata import TranslationRequest, context_request
from shl.extract.scanner import (
    merge_contexts,
    merge_keys,
    merge_plurals,
    scan_tree,
)
from shl.language_validator import LanguageValidator
from shl.plural_rules import OTHER, choose_form
from shl.plurals import (
    PluralText,
    add_contexts,
    find_plurals,
    get_rules,
    make_key,
    make_plural_text,
    plan_texts,
)
from shl.utils.defaults import DEFAULT_LANGUAGE
from shl.utils.env_loader import get_env_value, load_shl_env
from shl.utils.lang_utils import base_language, normalize_full_tag
from shl.utils.user_folder import (
    get_writable_folder,
    read_language,
    save_language,
)

if TYPE_CHECKING:
    from shl.config.policy_manager import ConfigManager

logger = logging.getLogger(__name__)


# Shared ConfigManager for the process. Creating one per engine instance
# would start a watcher thread each time. The shared instance is created
# lazily on first use and reused.
_shared_policy: "ConfigManager | None" = None


def _get_shared_policy():
    """Return the process-wide ConfigManager, or None if unavailable."""
    global _shared_policy
    if _shared_policy is None:
        try:
            from shl.config.policy_manager import ConfigManager

            _shared_policy = ConfigManager()
        except Exception as error:
            logger.debug(
                "Policy validation skipped (ConfigManager unavailable): %s",
                error,
            )
            return None
    return _shared_policy


class LocalizationEngine:
    """Returns the texts of the user interface in the language of the user.

    A missing text is translated and saved, when machine translation is on.

    Args:
        lang_code: Language of the user. By default the saved setting, and
            then the language of the system.
        base_lang: Language of the texts in the code, which can be any
            language. It can also be in config.conf of the project. Nothing
            is translated without it.
        ui_folder: Folder of the language files.
        template_folder: Folder of the prompt templates.
        config: Settings as a dictionary: language, base_lang,
            m_translation_enabled and fallback_to_base. They replace the
            saved settings.
        glfm_path: Another GLFM database file. By default the one that GLFM
            has saved for the user, or the one that comes with SHL.
        app_name: Name of the program. When it is given and the folders of
            the program cannot be written, the files are saved in
            ~/.config/<app_name>. The language given to translate_to() is
            also remembered there.

    Attributes:
        ui_localizer: The Localizer that handles the language files.
    """

    def __init__(
        self,
        lang_code: str | None = None,
        base_lang: str | None = None,
        ui_folder: str = "locales",
        template_folder: str = "prompts",
        config: dict[str, Any] | None = None,
        glfm_path: str | None = None,
        app_name: str | None = None,
    ) -> None:
        load_shl_env()

        # Warn early about configuration gaps before the first
        # translation or detection call fails with a less specific
        # message.
        policy = _get_shared_policy()
        if policy is not None:
            for warning in policy.validate_config():
                logger.warning(warning)

        self.config = self._build_config(config)

        self.ui_folder = ui_folder
        self.template_folder = template_folder

        # Only the program knows the language of its texts. The setting of the
        # user is the same for all programs, so it does not tell it.
        self._base_lang_given = bool(
            (config or {}).get("base_lang")
            or base_lang
            or get_project_base_lang()
        )
        self._base_lang_reported = False

        # A value given in the code comes before the saved settings.
        self.base_lang = base_language(
            (config or {}).get("base_lang")
            or base_lang
            or self.config["base_lang"]
            or DEFAULT_LANGUAGE
        )

        self.app_name = app_name
        chosen_language = None

        if app_name is not None:
            chosen_language = (
                (config or {}).get("language") or read_language(app_name)
            )
            self.ui_folder = get_writable_folder(
                ui_folder, app_name, "locales", self.base_lang
            )
            self.template_folder = get_writable_folder(
                template_folder, app_name, "prompts", self.base_lang
            )

        selected_language = (
            lang_code or chosen_language or self.config.get("language")
        )

        if not selected_language:
            selected_language = self._detect_language()

        self.lang_code = normalize_full_tag(selected_language)

        self.fallback_to_base = bool(
            self.config.get("fallback_to_base", True)
        )

        self.m_translation_enabled = bool(
            self.config.get("m_translation_enabled", False)
        )

        # A bootstrap may introduce dozens of missing UI strings at once.
        # When the translation layer has conclusively rejected a language
        # pair, remember it for this engine instance instead of routing
        # every remaining key through the same unavailable providers.
        self._unavailable_translation_pairs: set[tuple[str, str]] = set()

        # (language, key) pairs whose translation failed. They are not
        # written to the locale file, so without this every ui_text()
        # call would contact the providers again. A new engine retries.
        self._failed_translations: set[tuple[str, str]] = set()

        # The language may change while another thread translates. A text
        # must then not be saved in the file of the new language.
        self._lock = threading.RLock()

        self.validator = LanguageValidator(glfm_path)

        # Candidates for the substitute language, nearest first.
        self.glfm_fallback: list[str] = []

        # Language that stands in for the whole UI. None means not
        # decided yet, "" means that no substitute is used.
        self._substitute: str | None = None

        self._validate_language()
        self._build_fallback_chain()

        self.ui_localizer = Localizer(
            lang_code=self.lang_code,
            base_lang=self.base_lang,
            folder=self.ui_folder,
        )

        self._template_localizer: TemplateLocalizer | None = None

        logger.info(
            "LocalizationEngine initialized: lang=%s, base=%s",
            self.lang_code,
            self.base_lang,
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def _build_config(
        self,
        config: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Build the configuration.

        The saved settings replace the defaults, and the values given in
        the code replace both.
        """

        defaults: dict[str, Any] = {
            "language": None,
            "base_lang": None,
            "m_translation_enabled": False,
            "fallback_to_base": True,
            "strict_mode": False,
            "default_language": None,
        }

        settings = load_settings()

        for key, default in defaults.items():
            if key not in settings:
                continue

            value = settings[key]

            if isinstance(default, bool):
                value = to_bool(key, value, default)
            elif not isinstance(value, str):
                logger.warning("Setting %s must be text", key)
                continue

            defaults[key] = value

        if config:
            defaults.update(config)

        return defaults

    # ------------------------------------------------------------------
    # Language detection and validation
    # ------------------------------------------------------------------

    def _detect_language(self) -> str:
        """Detect the language of the system when none is saved."""

        language = get_env_value("SHL_LANGUAGE")

        if not language:
            language = get_env_value("LANG")

        if not language:
            language = self.config.get("default_language")

        return normalize_full_tag(language or DEFAULT_LANGUAGE)

    def _validate_language(self) -> None:
        """Validate the active language against GLFM when available."""

        if not self.validator.is_loaded:
            return

        if self.validator.is_valid(self.lang_code):
            return

        logger.warning(
            "Language '%s' not found in GLFM; using base language '%s'",
            self.lang_code,
            self.base_lang,
        )

        self.lang_code = self.base_lang

    def _build_fallback_chain(self) -> None:
        """Build the GLFM localization fallback chain.

        The language's own GLFM fallback comes first, then its nearest
        languages.
        """

        self.glfm_fallback = []
        self._substitute = None

        if not self.validator.is_loaded:
            return

        try:
            languages = [
                self.validator.get_fallback(self.lang_code),
                *self.validator.get_nearest_languages(
                    self.lang_code,
                    self.base_lang,
                ),
            ]
        except Exception as error:
            logger.warning(
                "Unable to build GLFM fallback for '%s': %s",
                self.lang_code,
                error,
            )
            return

        for language in filter(None, languages):
            normalized = normalize_full_tag(language)

            if normalized == self.lang_code:
                continue

            if normalized not in self.glfm_fallback:
                self.glfm_fallback.append(normalized)

        logger.debug(
            "GLFM fallback chain for '%s': %s",
            self.lang_code,
            self.glfm_fallback,
        )

    # ------------------------------------------------------------------
    # Language management
    # ------------------------------------------------------------------

    def ensure_language(self, lang_code: str) -> None:
        """Create the files of a language if they do not exist."""

        normalized = normalize_full_tag(lang_code)

        Localizer(
            lang_code=normalized,
            base_lang=self.base_lang,
            folder=self.ui_folder,
        )

        TemplateLocalizer(
            lang_code=normalized,
            base_lang=self.base_lang,
            folder=self.template_folder,
        )

    def set_language(self, lang_code: str) -> None:
        """Change the active language."""

        normalized = normalize_full_tag(lang_code)

        with self._lock:
            if normalized == self.lang_code:
                return

            self.lang_code = normalized

            self._validate_language()
            self._build_fallback_chain()

            self.ui_localizer = Localizer(
                lang_code=self.lang_code,
                base_lang=self.base_lang,
                folder=self.ui_folder,
            )

            self._template_localizer = None

            logger.info(
                "Localization language changed to '%s'",
                self.lang_code,
            )

    def get_direction(self) -> str | None:
        """Return the writing direction of the active language.

        It is "ltr" or "rtl", or None if GLFM does not know it.
        """

        return self.validator.get_direction(self.lang_code)

    def get_alphabet(self) -> dict[str, list[str]]:
        """Return the letters, other_letters and index_letters of the active language.

        It is empty if GLFM does not know them.
        """

        return self.validator.get_alphabet(self.lang_code)

    def get_quotation_marks(self) -> dict[str, str]:
        """Return start, end, inner_start and inner_end of the active language."""

        return self.validator.get_quotation_marks(self.lang_code)

    def get_date_formats(self) -> dict[str, str]:
        """Return the date patterns of CLDR for the active language.

        They are full, long, medium and short, such as "d.M.y".
        """

        return self.validator.get_date_formats(self.lang_code)

    def get_time_formats(self) -> dict[str, str]:
        """Return the time patterns of CLDR for the active language."""

        return self.validator.get_time_formats(self.lang_code)

    def get_date_rule(self, length: str = "short") -> FormatRule | None:
        """Return the rule for writing a date in the active language.

        It is for a program that writes the date itself. It has the pattern of
        CLDR, and is_borrowed tells if it is the one of the main language of the
        region. None means that no rule is known.
        """

        return self.validator.get_date_rule(self.lang_code, length)

    def get_time_rule(self, length: str = "short") -> FormatRule | None:
        """Return the rule for writing a time, like get_date_rule()."""

        return self.validator.get_time_rule(self.lang_code, length)

    def format_date(self, value: date, length: str = "short") -> str | None:
        """Write a date as it is written in the active language.

        If GLFM does not know the form, it is that of the main language of the
        region. None means that it is not known either, or that it needs the name
        of a month or a weekday, which GLFM does not have.
        """

        return self.validator.format_date(value, self.lang_code, length)

    def format_time(
        self, value: time | datetime, length: str = "short"
    ) -> str | None:
        """Write a time as it is written in the active language.

        If GLFM does not know the form, it is that of the main language of the
        region. None means that it is not known either, or that it needs a word,
        such as AM and PM of the 12-hour clock.
        """

        return self.validator.format_time(value, self.lang_code, length)

    def get_plural_form(
        self, number: int | str | Decimal, kind: str = "cardinal"
    ) -> str | None:
        """Choose the plural form that goes with a number in the active language.

        It is "zero", "one", "two", "few", "many" or "other", or None if GLFM
        does not know the rules. Give a number with decimals as text, such as
        "1.5". With the kind "ordinal" the number tells the order.
        """

        return self.validator.get_plural_form(number, self.lang_code, kind)

    # ------------------------------------------------------------------
    # Key validation
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_key(key: Any) -> str:
        """Validate and normalize a localization key."""

        if not isinstance(key, str):
            raise TypeError("Localization key must be a string")

        key = key.strip()

        if not key:
            raise ValueError("Localization key cannot be empty")

        return key

    # ------------------------------------------------------------------
    # Localization fallback
    # ------------------------------------------------------------------

    def _substitute_language(self) -> str:
        """Return the language that stands in for the whole UI, or "".

        A substitute is used only when the active language has no texts
        at all and cannot be translated. It is the first GLFM fallback
        language that has texts. The choice is made once and kept, so
        that the UI never mixes texts from several related languages.
        """

        if self._substitute is not None:
            return self._substitute

        if self._can_translate() and (
            (self.base_lang, self.lang_code)
            not in self._unavailable_translation_pairs
        ):
            # Translation may still work, so do not decide yet.
            return ""

        self._substitute = ""

        if self.fallback_to_base and not self.ui_localizer.has_texts():
            self._substitute = next(
                filter(self.ui_localizer.has_texts, self.glfm_fallback),
                "",
            )

        if self._substitute:
            logger.info(
                "No UI texts for '%s'; showing the UI in '%s'",
                self.lang_code,
                self._substitute,
            )

        return self._substitute

    def _get_with_fallback(
        self,
        localizer: Any,
        key: str,
    ) -> str | None:
        """Resolve a localized value through the fallback chain.

        Order:
            active language
            substitute language, if one stands in for the whole UI
            base language

        Empty texts in a fallback language are skipped.

        This is localization fallback, not translation-provider fallback.
        """

        value: str | None = localizer.get_text(key, fallback=False)

        if value is not None:
            return value

        if not self.fallback_to_base:
            return None

        languages = [self._substitute_language(), self.base_lang]

        for language in filter(None, languages):
            value = localizer.get_text(
                key,
                lang_code=language,
                fallback=False,
            )

            if value:
                return value

        return None

    def _is_base_language(self) -> bool:
        """Return True when the active language is the base language.

        Compares canonical codes, so "en" and "eng" are the same.
        """

        return self.ui_localizer.lang_code == self.ui_localizer.base_lang

    def _can_translate(self) -> bool:
        """Return True when missing UI texts should be translated."""

        return (
            self.m_translation_enabled
            and not self._source_language_missing()
            and not self._is_base_language()
        )

    def _source_language_missing(self) -> bool:
        """Return True if the texts should be translated, but not from what.

        The texts are then not saved either: in the file of a language they
        would later pass for translations. The error is logged once.
        """

        if self._base_lang_given or not self.m_translation_enabled:
            return False

        if not self._base_lang_reported:
            self._base_lang_reported = True
            logger.error("Nothing is translated. %s", BASE_LANG_MISSING)

        return True

    # ------------------------------------------------------------------
    # UI localization
    # ------------------------------------------------------------------

    def ensure_ui_key(
        self,
        key: str,
        default: str = "",
        *,
        context: str | None = None,
    ) -> str:
        """Return the localized value of a key, creating it if missing.

        Follows the same rules as ui_text(): with machine translation
        enabled, a key that cannot be translated is not created.
        """

        return self.ui_text(key, default, context=context)

    def ui_text(
        self,
        key: str,
        default_value: str = "",
        *,
        context: str | None = None,
    ) -> str:
        """Return localized UI text.

        A text in the active language always has priority. When it is
        missing and machine translation is enabled, the text is
        translated and saved.

        A failed translation is never saved: the text of the substitute
        or base language, or default_value, is returned instead, the key
        stays missing, and the next engine instance tries it again.

        When machine translation is disabled, or the active language is
        the base language, a missing key is created with default_value.
        It is not created while a substitute language is shown, because
        the active language would then no longer be empty.

        context is an optional sentence for the translation services, such as
        "A button that closes the window." It tells which meaning a short text
        has. It is not translated or shown.
        """

        validated_key = self._validate_key(key)

        value = self.ui_localizer.get_text(
            validated_key,
            fallback=False,
        )

        if value is not None:
            return value

        # Another program or the user may have added the text.
        self.ui_localizer.read_changes()

        with self._lock:
            localizer = self.ui_localizer
            language = self.lang_code
            can_translate = self._can_translate()

        value = localizer.get_text(validated_key, fallback=False)

        if value is not None:
            return value

        if can_translate:
            translated = self._translate_ui_key(
                validated_key,
                default_value,
                language,
                context,
            )

            if translated:
                self._save_ui_text(localizer, validated_key, translated)
                return (
                    localizer.get_text(validated_key, fallback=False)
                    or translated
                )

        with self._lock:
            value = self._get_with_fallback(
                self.ui_localizer,
                validated_key,
            )

            if value is not None:
                return value

            if (
                not can_translate
                and not self._source_language_missing()
                and not self._substitute_language()
            ):
                self._save_ui_text(localizer, validated_key, default_value)

        return default_value

    def ui_plural(
        self,
        key: str,
        count: int | str | Decimal,
        *,
        other: str,
        zero: str | None = None,
        one: str | None = None,
        two: str | None = None,
        few: str | None = None,
        many: str | None = None,
        context: str | None = None,
    ) -> str:
        """Return the localized UI text in the plural form that count needs.

        Give the forms that the language of the code has, with {count} in the
        place of the number. English has two: one="{count} file" and
        other="{count} files".

        Each form of the active language is a text of its own in the language
        file, such as "files.few". A missing form is translated with a number
        that has the form. If it cannot be translated, the form "other" of the
        active language is used, and then the other languages as in ui_text().

        Give a number with decimals as text, such as "1.5". {count} is not
        filled in here, so that the program can write the number as it wants.
        """

        validated_key = self._validate_key(key)
        # Raises an error if it is not a number, also without any rules.
        choose_form({}, count)

        forms = {
            "zero": zero,
            "one": one,
            "two": two,
            "few": few,
            "many": many,
            OTHER: other,
        }
        texts = {form: text for form, text in forms.items() if text}

        if OTHER not in texts:
            raise ValueError("The text of the form 'other' cannot be empty")

        def find_text(language: str) -> tuple[str, str]:
            form = self.validator.get_plural_form(count, language) or OTHER
            return form, make_key(validated_key, form)

        base_form = find_text(self.base_lang)[0]
        base_form = base_form if base_form in texts else OTHER
        base_text = texts[base_form]

        with self._lock:
            localizer = self.ui_localizer
            language = self.lang_code
            can_translate = self._can_translate()
            is_base = self._is_base_language()

        if is_base:
            return self.ui_text(
                make_key(validated_key, base_form), base_text, context=context
            )

        form, name = find_text(language)
        value = localizer.get_text(name, fallback=False)

        if value is not None and value not in texts.values():
            return value

        plural = make_plural_text(
            texts,
            form,
            get_rules(self.validator, self.base_lang),
            get_rules(self.validator, language),
        )

        if value is None:
            # Another program or the user may have added the text.
            localizer.read_changes()
            value = localizer.get_text(name, fallback=False)

        if value is None and can_translate:
            value = self._translate_ui_key(
                name, plural.original, language, context, plural
            )

            if value:
                self._save_ui_text(localizer, name, value)
                return localizer.get_text(name, fallback=False) or value

        if value is not None:
            # A text in the language of the code has the forms of that language.
            return base_text if value == plural.original else value

        value = localizer.get_text(make_key(validated_key, OTHER), fallback=False)

        if value and value not in texts.values():
            return value

        with self._lock:
            substitute = self._substitute_language()

            if self.fallback_to_base:
                for fallback in filter(None, (substitute, self.base_lang)):
                    for fallback_key in (
                        find_text(fallback)[1],
                        make_key(validated_key, OTHER),
                    ):
                        value = localizer.get_text(
                            fallback_key, lang_code=fallback, fallback=False
                        )

                        if value:
                            return value

            if (
                not can_translate
                and not self._source_language_missing()
                and not substitute
            ):
                self._save_ui_text(localizer, name, plural.original)

        return base_text

    def _save_ui_text(
        self,
        localizer: Localizer,
        key: str,
        value: str,
        replaced: str | None = None,
    ) -> bool:
        """Save a missing text, unless the language has changed after
        localizer was taken into use. Return False if it has changed.

        A text that another program or the user has saved is kept, unless
        it is the one to be replaced.
        """

        with self._lock:
            if localizer is not self.ui_localizer:
                return False

            localizer.read_changes()

            if key not in localizer or (
                replaced is not None
                and localizer.get_text(key, fallback=False) == replaced
            ):
                localizer.set_text(key, value)

            return True

    def _translate_ui_key(
        self,
        key: str,
        default_value: str,
        language: str,
        context: str | None = None,
        plural: PluralText | None = None,
    ) -> str | None:
        """Translate the source text of a key to language, or return None.

        A plural form is translated with a number instead of {count}.

        Each failing key is tried once per engine instance, and an
        unsupported language pair only once in total.
        """

        source_text = default_value or self.ui_localizer.get_text(
            key,
            lang_code=self.base_lang,
        )

        if not source_text:
            return None

        # The glossary works also for a language that no service has.
        translated = (
            get_own_translation(source_text, language, self.base_lang)
            if plural is None or plural.is_exact
            else None
        )

        if translated is not None:
            return translated

        language_pair = (self.base_lang, language)
        attempt = (language, key)

        if (
            language_pair in self._unavailable_translation_pairs
            or attempt in self._failed_translations
        ):
            return None

        def translate(text: str) -> str | None:
            return translate_text(
                text=text,
                target_lang=language,
                source_lang=self.base_lang,
                request=context_request(text, self.base_lang, language, context),
                raise_on_language_not_supported=True,
            )

        try:
            if plural is None:
                translated = translate(source_text)
            else:
                translated = plural.translate(translate, self.base_lang, language)

        except LanguageNotSupportedError as error:
            self._unavailable_translation_pairs.add(language_pair)

            logger.warning(
                "Machine translation is unavailable for '%s' -> '%s'; "
                "missing texts are shown in a fallback language: %s",
                self.base_lang,
                language,
                error,
            )

        except Exception as error:
            logger.warning(
                "Machine translation failed for key '%s': %s",
                key,
                error,
            )

        if not translated:
            self._failed_translations.add(attempt)
            return None

        return translated

    # ------------------------------------------------------------------
    # Prompt templates
    # ------------------------------------------------------------------

    @property
    def template_localizer(self) -> TemplateLocalizer:
        """The TemplateLocalizer that handles the prompt templates.

        It is made when it is needed the first time, because it creates the
        folder of the templates, and many programs have no templates.
        """

        with self._lock:
            if self._template_localizer is None:
                self._template_localizer = TemplateLocalizer(
                    lang_code=self.lang_code,
                    base_lang=self.base_lang,
                    folder=self.template_folder,
                )

            return self._template_localizer

    def _has_templates(self) -> bool:
        """Return True if the program has a folder of prompt templates."""

        return Path(self.template_folder).is_dir()

    def ensure_template_key(
        self,
        key: str,
        default: str = "",
    ) -> str:
        """Return a prompt template, and create it if it is missing."""

        validated_key = self._validate_key(key)

        with self._lock:
            value = self.template_localizer.get_template(validated_key)

            if value is not None:
                return value

            return self.template_localizer.ensure_key(validated_key, default)

    def template(
        self,
        key: str,
        default: str = "",
        **kwargs: Any,
    ) -> str:
        """Return a prompt template with the values filled in."""

        validated_key = self._validate_key(key)

        value = self.ensure_template_key(validated_key, default)

        if not kwargs:
            return value

        try:
            return value.format(**kwargs)

        except (KeyError, ValueError) as error:
            logger.warning(
                "Template formatting failed for key '%s': %s",
                validated_key,
                error,
            )
            return value

    # ------------------------------------------------------------------
    # Synchronization
    # ------------------------------------------------------------------

    def _plan_texts(
        self,
        texts: dict[str, str],
        plurals: dict[str, dict[str, str]],
        language: str,
    ) -> tuple[dict[str, str], dict[str, PluralText]]:
        """Return the texts with the plural forms that a language needs."""

        return plan_texts(
            texts,
            plurals,
            get_rules(self.validator, self.base_lang),
            get_rules(self.validator, language),
        )

    def _sync_from_lang(
        self,
        source_lang: str,
    ) -> None:
        """Synchronize missing UI and template keys from one language.

        With machine translation enabled, UI texts are translated from
        the base language instead of copied. Failed keys, and keys found
        only in another fallback language, stay missing; ui_text() still
        finds them through the fallback chain.
        """

        source_ui = Localizer(
            lang_code=source_lang,
            base_lang=self.base_lang,
            folder=self.ui_folder,
        )

        with self._lock:
            localizer = self.ui_localizer
            language = self.lang_code
            can_translate = self._can_translate()

        if self._source_language_missing():
            return

        if not can_translate or source_lang == self.base_lang:
            source_texts = dict(source_ui.texts)
            plural_texts: dict[str, PluralText] = {}

            if can_translate:
                source_texts, plural_texts = self._plan_texts(
                    source_texts, find_plurals(source_texts), language
                )

            for key, value in source_texts.items():
                if key in localizer:
                    continue

                if can_translate:
                    value = self._translate_ui_key(
                        key, value, language, plural=plural_texts.get(key)
                    )

                    if not value:
                        continue

                if not self._save_ui_text(localizer, key, value):
                    return

        if not self._has_templates():
            return

        source_templates = TemplateLocalizer(
            lang_code=source_lang,
            base_lang=self.base_lang,
            folder=self.template_folder,
        )

        with self._lock:
            if language != self.lang_code:
                return

            templates = self.template_localizer

        for key, value in source_templates.templates.items():
            with self._lock:
                if templates is not self.template_localizer:
                    return

                if key not in templates:
                    templates.set_template(key, value)

    def sync(self) -> None:
        """Synchronize missing keys from the base language.

        Texts of the GLFM fallback languages are only shown, never
        copied: a saved copy would pass for a real translation.

        With machine translation enabled this calls the providers once
        for every missing UI key, including keys that failed earlier.
        """

        self._failed_translations.clear()
        self._substitute = None

        if self.base_lang != self.lang_code:
            self._sync_from_lang(self.base_lang)

    # ------------------------------------------------------------------
    # Preload
    # ------------------------------------------------------------------

    def translate_to(self, language: str, source_path: Path):
        """Translate the program into a language that the user has asked for.

        A generator of PreloadEvent objects like preload(). Machine
        translation is turned on, and also the texts that are still in the
        language of the code are translated. With app_name the language is
        remembered for the next start of the program, unless there was a
        problem.

        The program must have given its base_lang to the engine, because the
        texts in the code can be in any language. ValueError is raised if it
        has not, or if the language is unknown.
        """

        if not self._base_lang_given:
            raise ValueError(BASE_LANG_MISSING)

        if not self.validator.is_valid(language, strict=True):
            raise ValueError(f"Unknown language: {language}")

        return self._translate_to(language, source_path)

    def _translate_to(self, language: str, source_path: Path):
        self.set_language(language)
        self.m_translation_enabled = True
        problem = ""

        for event in self.preload(
            source_path=source_path, translate_unchanged=True
        ):
            problem = event.problem
            yield event

        if self.app_name is not None and not problem:
            save_language(self.app_name, self.lang_code)

    def preload(
        self,
        include_translation: bool = True,
        source_path: Path | None = None,
        translate_unchanged: bool = False,
        include_base_file: bool = False,
    ):
        """Translate the texts beforehand. A generator of PreloadEvent objects.

        The phases are "scan" (the keys are read from the code), "glfm" (the
        database is read), "language" (the language file is read), "translate"
        (the missing texts are translated) and "ready".

        A text that cannot be translated does not stop it. The text is written
        to the log and counted as missing. ui_text() does not try it again, so
        that the interface does not wait. The next start of the program does.
        If no service answers, the rest of the texts are not tried, and the
        last event tells the problem.

        With translate_unchanged also the texts that are still in the language
        of the code are translated. They are in the file if the program has
        been used in this language without machine translation.

        With include_base_file also the texts that are only in the file of
        base_lang are translated, such as those whose key is made in the code.
        """

        # ------------------------------------------------------------------
        # 1. Scan source code
        # ------------------------------------------------------------------
        yield PreloadEvent(
            kind=KIND_SCAN,
            done=0,
            total=1,
            message="Scanning source files...",
        )

        keys: dict[str, str] = {}
        contexts: dict[str, str] = {}
        plurals: dict[str, dict[str, str]] = {}

        if source_path is not None:
            try:
                results = list(scan_tree(source_path))
                keys = merge_keys(results)
                contexts = merge_contexts(results)
                plurals = merge_plurals(results)
            except Exception as error:
                logger.warning("Scan failed: %s", error)

        yield PreloadEvent(
            kind=KIND_SCAN,
            done=1,
            total=1,
            message=f"Found {len(keys)} translation keys",
        )

        # ------------------------------------------------------------------
        # 2. Load GLFM
        # ------------------------------------------------------------------
        yield PreloadEvent(
            kind=KIND_GLFM,
            done=0,
            total=1,
            message="Loading GLFM...",
        )

        try:
            self.reload_glfm()
        except Exception as error:
            logger.warning("GLFM reload failed: %s", error)

        yield PreloadEvent(
            kind=KIND_GLFM,
            done=1,
            total=1,
            message="GLFM loaded",
        )

        # ------------------------------------------------------------------
        # 3. Load locale file
        # ------------------------------------------------------------------
        yield PreloadEvent(
            kind=KIND_LANGUAGE,
            done=0,
            total=1,
            message=f"Loading locale: {self.lang_code}",
        )

        with self._lock:
            localizer = self.ui_localizer
            language = self.lang_code
            is_base = self._is_base_language()

        # Ensure the base locale file (en.json) is populated with the
        # scanned keys. Without this, a fresh project has an empty
        # en.json, and preload() has no source text to translate.
        base_localizer = localizer if is_base else Localizer(
            lang_code=self.base_lang,
            base_lang=self.base_lang,
            folder=self.ui_folder,
        )

        source_missing = self._source_language_missing()

        if include_base_file:
            only_in_file = {
                key: text
                for key, text in base_localizer.items()
                if text and key not in keys
            }
            keys.update(only_in_file)
            plurals = {**find_plurals(only_in_file), **plurals}

        if keys and not source_missing:
            for key, default in keys.items():
                if not base_localizer.get_text(key):
                    base_localizer.set_text(key, default or key)
            # Persist the populated base locale so UI reads it back.
            base_localizer.save()
            # Drop the base texts cached before this save.
            localizer._invalidate_cache()

        plural_texts: dict[str, PluralText] = {}

        if not is_base:
            keys, plural_texts = self._plan_texts(keys, plurals, language)
            add_contexts(contexts, plurals, plural_texts)

        existing = set(localizer.keys())
        missing = [key for key in keys if key not in existing]

        # Texts that are in the file in the language of the code.
        unchanged: dict[str, str] = {}

        if translate_unchanged and not is_base:
            for key, text in localizer.items():
                source_texts = (keys.get(key), base_localizer.get_text(key))
                if text in source_texts or not text and any(source_texts):
                    unchanged[key] = text

            missing += unchanged
            existing -= unchanged.keys()

        yield PreloadEvent(
            kind=KIND_LANGUAGE,
            done=1,
            total=1,
            message=(
                f"Loaded {len(existing)} keys, "
                f"{len(missing)} missing"
            ),
            translated=len(existing),
            missing=len(missing),
        )

        # ------------------------------------------------------------------
        # 4. Translate missing keys
        # ------------------------------------------------------------------
        problem = ""
        translated_count = 0

        if include_translation and missing and source_missing:
            problem = PROBLEM_SOURCE_LANGUAGE
        elif (
            include_translation
            and missing
            and self.m_translation_enabled
            and not is_base
        ):
            total = len(missing)
            unsupported = False
            services = ServiceWatch()

            # Prefer the scanned default. If the scanner found no
            # literal default, fall back to the base locale entry.
            texts = {
                key: keys.get(key, "") or base_localizer.get_text(key) or ""
                for key in missing
            }
            own_texts = {
                key: get_own_translation(text, language, self.base_lang)
                for key, text in texts.items()
                if text and (key not in plural_texts or plural_texts[key].is_exact)
            }
            groups = GroupTranslator(
                {
                    key: TranslationRequest(
                        text=(
                            plural_texts[key].source
                            if key in plural_texts
                            else text
                        ),
                        source_lang=self.base_lang,
                        target_lang=language,
                        context=contexts.get(key),
                    )
                    for key, text in texts.items()
                    if text and own_texts.get(key) is None
                }
            )

            for index, key in enumerate(missing, 1):
                yield PreloadEvent(
                    kind=KIND_TRANSLATE,
                    done=index - 1,
                    total=total,
                    message=f"Translating {index}/{total}",
                    translated=translated_count,
                    missing=total - translated_count,
                    current_key=key,
                )

                default = texts[key]

                if not default:
                    continue

                translated = own_texts.get(key)

                if translated is None and unsupported:
                    continue

                try:
                    if translated is None and not services.stopped:
                        translate = partial(
                            translate_in_group,
                            services,
                            groups,
                            key,
                            translate_text,
                            self.base_lang,
                            language,
                            contexts.get(key),
                        )
                        plural = plural_texts.get(key)
                        translated = (
                            plural.translate(translate, self.base_lang, language)
                            if plural
                            else translate(default)
                        )
                except LanguageNotSupportedError as error:
                    logger.warning(
                        "Language pair not supported (%s -> %s): %s",
                        self.base_lang,
                        language,
                        error,
                    )
                    # The rest can still be in the glossary.
                    unsupported = True
                    self._unavailable_translation_pairs.add(
                        (self.base_lang, language)
                    )
                    continue
                except Exception as error:
                    logger.warning(
                        "Translation failed for '%s': %s", key, error
                    )
                    translated = None

                # ui_text() must not wait for the same failure again.
                if not translated:
                    self._failed_translations.add((language, key))

                if translated is not None:
                    if not self._save_ui_text(
                        localizer, key, translated, unchanged.get(key)
                    ):
                        logger.info("Preload stopped: the language changed")
                        break

                    translated_count += 1

            if translated_count < total:
                problem = PROBLEM_LANGUAGE if unsupported else services.problem

            yield PreloadEvent(
                kind=KIND_TRANSLATE,
                done=total,
                total=total,
                message=(
                    PROBLEM_MESSAGES[problem]
                    if problem
                    else f"Translated {translated_count} keys"
                ),
                translated=translated_count,
                missing=total - translated_count,
            )

        # ------------------------------------------------------------------
        # 5. Ready
        # ------------------------------------------------------------------
        yield PreloadEvent(
            kind=KIND_READY,
            done=1,
            total=1,
            message=PROBLEM_MESSAGES[problem] if problem else "Ready",
            translated=len(localizer.keys()),
            missing=len(missing) - translated_count,
            problem=problem,
        )

    # ------------------------------------------------------------------
    # GLFM
    # ------------------------------------------------------------------

    def reload_glfm(self) -> None:
        """Read the GLFM file again and rebuild the fallback chain.

        If the file cannot be read, the data in use is kept.
        """

        if not self.validator.reload():
            return

        with self._lock:
            self._validate_language()
            self._build_fallback_chain()

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_stats(self) -> dict[str, Any]:
        """Return the languages, the number of texts and the settings in use."""

        return {
            "lang_code": self.lang_code,
            "base_lang": self.base_lang,
            "glfm_loaded": self.validator.is_loaded,
            "glfm_fallback": self.glfm_fallback,
            "fallback_to_base": self.fallback_to_base,
            "m_translation_enabled": self.m_translation_enabled,
            "unavailable_translation_pairs": len(
                self._unavailable_translation_pairs
            ),
            "ui_keys": len(self.ui_localizer.texts),
            "template_keys": (
                len(self.template_localizer.templates)
                if self._has_templates()
                else 0
            ),
            "config": dict(self.config),
        }
