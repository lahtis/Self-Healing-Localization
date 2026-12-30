"""
File: lang_utils.py
Shared BCP-47 language tag parsing and normalization for SHL.
Single source of truth for region/script subtag handling.
"""

import logging
import re
from typing import Any

from shl.utils.defaults import DEFAULT_LANGUAGE

logger = logging.getLogger(__name__)


_BCP47_RE = re.compile(
    r"^([a-z]{2,3})"
    r"(?:-([a-z]{4}))?"
    r"(?:-([a-z]{2}|\d{3}))?"
    r"$"
)


def parse_bcp47(
    lang_code: str,
) -> tuple[
    str | None,
    str | None,
    str | None,
]:
    """
    Parse a language code into language, script, and region.

    Accepts hyphens or underscores as separators and any case.
    Encoding suffixes such as .UTF-8 are removed.

    Examples:
        parse_bcp47("fi-FI")
        -> ("fi", None, "fi")

        parse_bcp47("zh-Hant-TW")
        -> ("zh", "hant", "tw")

        parse_bcp47("en")
        -> ("en", None, None)
    """
    if (
        not isinstance(lang_code, str)
        or not lang_code.strip()
    ):
        return None, None, None

    code = (
        lang_code
        .strip()
        .lower()
        .replace("_", "-")
    )

    if "." in code:
        code = code.split(".", 1)[0]

    match = _BCP47_RE.match(code)

    if not match:
        return None, None, None

    language, script, region = match.groups()

    return language, script, region


def normalize_full_tag(
    lang_code: str,
    default: str = DEFAULT_LANGUAGE,
) -> str:
    """
    Normalize a full language tag for file names and GLFM lookup.

    Examples:
        zh-TW -> zh-tw
        zh-Hant-TW -> zh-hant-tw
        es-419 -> es-419
        FI -> fi
    """
    if (
        not isinstance(lang_code, str)
        or not lang_code.strip()
    ):
        return default.lower()

    language, script, region = parse_bcp47(
        lang_code
    )

    if not language:
        # Without a default the caller itself notices that there is no language.
        logger.log(
            logging.WARNING if default else logging.DEBUG,
            "Unparseable language code: %s, "
            "using '%s'",
            lang_code,
            default,
        )

        return default.lower()

    parts = [language]

    if script:
        parts.append(script)

    if region:
        parts.append(region)

    return "-".join(parts)


def base_language(
    lang_code: str,
    default: str = DEFAULT_LANGUAGE,
) -> str:
    """
    Return only the base language subtag.

    Examples:
        zh-Hant-TW -> zh
        fi-FI -> fi
        en-US -> en
    """
    if (
        not isinstance(lang_code, str)
        or not lang_code.strip()
    ):
        return default

    language, _, _ = parse_bcp47(
        lang_code
    )

    return language or default


def has_region(
    lang_code: str,
) -> bool:
    """Return True if the language code has a region."""
    _, _, region = parse_bcp47(
        lang_code
    )

    return region is not None


def get_parent(
    lang_code: str,
    default: str = DEFAULT_LANGUAGE,
) -> str:
    """
    Return the parent tag without its region.

    Examples:
        zh-Hant-TW -> zh-hant
        fi-FI -> fi
        en -> en
    """
    if (
        not isinstance(lang_code, str)
        or not lang_code.strip()
    ):
        return default

    language, script, _ = parse_bcp47(
        lang_code
    )

    if not language:
        return default

    if script:
        return f"{language}-{script}"

    return language


def split_tag(
    lang_code: str,
) -> dict[str, Any]:
    """
    Return a structured language-tag dictionary.

    The return value intentionally contains only these keys:

        language
        script
        region
        tag

    Examples:
        split_tag("fi-FI")
        -> {
            "language": "fi",
            "script": None,
            "region": "fi",
            "tag": "fi-fi",
        }

        split_tag("invalid")
        -> {
            "language": None,
            "script": None,
            "region": None,
            "tag": None,
        }
    """
    language, script, region = parse_bcp47(
        lang_code
    )

    if language:
        tag = normalize_full_tag(
            lang_code
        )
    else:
        tag = None

    return {
        "language": language,
        "script": script,
        "region": region,
        "tag": tag,
    }


def is_valid(
    lang_code: str,
) -> bool:
    """
    Return True if the language code is valid.

    Examples:
        is_valid("fi-FI") -> True
        is_valid("zh-Hant-TW") -> True
        is_valid("invalid") -> False
        is_valid("") -> False
    """
    language, _, _ = parse_bcp47(
        lang_code
    )

    return language is not None


def normalize_language(
    lang_code: str,
    default: str = DEFAULT_LANGUAGE,
) -> str:
    """Alias for normalize_full_tag()."""
    return normalize_full_tag(
        lang_code,
        default,
    )
