"""Write docs/en/reference/api.md from the docstrings of the public code.

    python tools/api_reference.py           Write the file
    python tools/api_reference.py --check   Tell whether it is up to date

The tool stops if a public function, method or parameter has no
description, or if a docstring describes a parameter that does not exist.
"""

import dataclasses
import importlib
import inspect
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
API_FILE = ROOT / "docs" / "en" / "reference" / "api.md"

# Every name in their __all__ must be in a section.
PUBLIC_MODULES = ("shl", "shl.engine", "shl.engine.translation", "shl.audit", "shl.config")

INTRO = """\
# API reference

The public classes and functions of SHL. This page is made from the docstrings of the
code with `tools/api_reference.py`, so change the docstrings and not this page.
"""


class Section(NamedTuple):
    title: str
    module: str
    names: tuple[str, ...]
    intro: str = ""
    # Only one line of each, for many similar classes.
    short: bool = False


SECTIONS = (
    Section(
        "LocalizationEngine",
        "shl.engine",
        ("LocalizationEngine",),
        "See [Usage](../guides/usage.md) and "
        "[Settings](../guides/configuration.md#language-and-translation-settings).",
    ),
    Section("PreloadEvent", "shl.engine.preload", ("PreloadEvent",)),
    Section(
        "Localizer and TemplateLocalizer",
        "shl.engine",
        ("Localizer", "TemplateLocalizer"),
    ),
    Section(
        "Translation functions",
        "shl.engine.translation",
        (
            "translate_text",
            "translate_text_with_metadata",
            "get_provider_priority",
            "get_best_provider",
            "get_supported_languages",
            "clear_unavailable_cache",
            "get_unavailable_cache_stats",
        ),
        "They return a [TranslationResult](#translationresult) or its text, and raise "
        "the [exceptions](#exceptions).",
    ),
    Section(
        "Use and limits of the services",
        "shl",
        (
            "get_usage_stats",
            "get_account_usage",
            "set_usage_limit",
            "reset_usage",
        ),
        "See [Usage limits](../guides/configuration.md#usage-limits).",
    ),
    Section(
        "Glossary",
        "shl",
        (
            "keep_word",
            "add_translation",
            "remove_from_glossary",
            "get_glossary",
            "get_own_translation",
        ),
        "See [Glossary](../guides/usage.md#glossary).",
    ),
    Section(
        "Audit",
        "shl.audit",
        ("get_translation_service", "save_translation_service"),
        "See [Which service made a translation]"
        "(../guides/usage.md#which-service-made-a-translation).",
    ),
    Section(
        "TranslationRequest", "shl.engine.translation", ("TranslationRequest",)
    ),
    Section("TranslationResult", "shl.engine.translation", ("TranslationResult",)),
    Section(
        "Exceptions",
        "shl.engine.translation",
        (
            "TranslationError",
            "LanguageNotSupportedError",
            "ServiceUnavailableError",
            "NoServiceAnsweredError",
            "NoServiceEnabledError",
            "RateLimitExceededError",
            "ProviderAccessError",
            "InvalidRequestError",
        ),
        short=True,
    ),
    Section(
        "Services",
        "shl.engine.translation",
        (
            "DeepLAdapter",
            "GoogleV2Adapter",
            "LibreTranslateAdapter",
            "LocalTranslatorAdapter",
            "MicrosoftTranslatorAdapter",
            "MyMemoryAdapter",
            "PapagoAdapter",
            "YandexAdapter",
        ),
        "The translation functions choose and use these, so you seldom need them.",
        short=True,
    ),
    Section("TranslationCache", "shl.engine.translation", ("TranslationCache",)),
    Section(
        "Language detection",
        "shl.engine.language_detection.detection_router",
        ("detect_language",),
        "Set `detection_enabled` to `true` for at least one service or language model in the policy.",
    ),
    Section("LanguageValidator", "shl", ("LanguageValidator",)),
    Section(
        "Language tags",
        "shl",
        (
            "parse_bcp47",
            "normalize_full_tag",
            "base_language",
            "has_region",
            "get_parent",
            "split_tag",
        ),
    ),
    Section(
        "MemoryManager",
        "shl.engine.translation.memory.memory_manager",
        ("MemoryManager",),
        "See [Translation memory](../guides/usage.md#translation-memory).",
    ),
    Section(
        "Settings",
        "shl.config",
        ("get_config_value", "get_ttl", "ConfigManager"),
        "`get_config_value()` reads `shl-config.json`, and `ConfigManager` reads "
        "`shl-policy-config.json`. See [Configuration](../guides/configuration.md).",
    ),
    Section(
        "Logging",
        "shl",
        ("setup_logging", "set_level", "get_logger", "get_log_stats"),
        "SHL does not write the API keys to the log.",
    ),
    Section("Preloaders", "shl", ("PreloaderManager", "PreloaderEntry")),
)

_HEADING_RE = re.compile(
    r"^(Args|Attributes|Returns|Raises|Examples?):\s*$", re.MULTILINE
)
_ENTRY_RE = re.compile(r"^([*\w]+(?:,\s+[*\w]+)*):\s*(.*)$", re.DOTALL)


class DescriptionError(Exception):
    """A public name is not described, or the description is wrong."""


def split_docstring(text: str) -> tuple[str, dict[str, str]]:
    """Split a docstring into its text and its sections, such as Args."""
    parts = _HEADING_RE.split(text)
    sections = {
        name.rstrip("s") if name.startswith("Example") else name: inspect.cleandoc(
            "\n" + body
        )
        for name, body in zip(parts[1::2], parts[2::2], strict=True)
    }
    return parts[0].strip(), sections


def read_entries(text: str) -> dict[str, str]:
    """Read "name: description" entries. A long one continues indented."""
    entries: dict[str, str] = {}

    for block in re.split(r"\n(?=\S)", text):
        match = _ENTRY_RE.match(block)

        if match is None:
            raise DescriptionError(f"cannot read the entry {block!r}")

        entries[" ".join(match[1].split())] = " ".join(match[2].split())

    return entries


def prose(text: str) -> str:
    """Join the lines of the paragraphs, and leave the indented blocks."""
    paragraphs = []

    for part in re.split(r"\n\s*\n", text):
        if part.startswith(("    ", "- ")):
            paragraphs.append(part)
        else:
            joined = re.sub(r"\n(?=- )", "\n\n", part, count=1)
            head, separator, items = joined.partition("\n\n")
            paragraphs.append(escape(" ".join(head.split())) + separator + items)

    return "\n\n".join(paragraphs)


def escape(text: str) -> str:
    text = re.sub(r"(?<!`)\b(__\w+__)(?!`)", r"`\1`", text)
    return text.replace("<", "\\<").replace("|", "\\|")


def table(*rows: tuple[str, ...]) -> str:
    head, *body = rows
    lines = [head, ("---",) * len(head), *body]
    return "\n".join(
        ("| " + " | ".join(cells) + " |").replace("|  |", "| |") for cells in lines
    )


def parameters_of(item: Any) -> dict[str, inspect.Parameter]:
    parameters = dict(inspect.signature(item).parameters)
    parameters.pop("self", None)

    if dataclasses.is_dataclass(item):
        for field in dataclasses.fields(item):
            if field.default_factory is not dataclasses.MISSING:
                parameters[field.name] = parameters[field.name].replace(
                    default=field.default_factory()
                )

    return parameters


def signature(name: str, item: Any) -> str:
    """Return the call without the types, such as "sync()"."""
    parts = []
    keyword_only = False

    for parameter in parameters_of(item).values():
        if parameter.kind is parameter.KEYWORD_ONLY and not keyword_only:
            keyword_only = True
            parts.append("*")

        if parameter.default is parameter.empty:
            parts.append(str(parameter.replace(annotation=parameter.empty)))
        else:
            parts.append(f"{parameter.name}={default_text(parameter.default)}")

    return f"{name}({', '.join(parts)})"


def default_text(value: Any) -> str:
    # A full path would be different on every computer.
    return repr(value.name if isinstance(value, Path) else value)


def default_of(parameters: dict[str, inspect.Parameter], names: str) -> str:
    found = [
        default_text(parameters[name].default)
        for name in names.split(", ")
        if name in parameters and parameters[name].default is not inspect.Parameter.empty
    ]
    # One value is enough when all of them have the same.
    return ", ".join(f"`{text}`" for text in dict.fromkeys(found))


def quoted(names: str) -> str:
    return ", ".join(f"`{name}`" for name in names.split(", "))


def entry_table(
    title: str,
    entries: dict[str, str],
    parameters: dict[str, inspect.Parameter],
) -> str:
    rows = [
        (quoted(names), escape(text), default_of(parameters, names))
        for names, text in entries.items()
    ]

    if any(default for *_, default in rows):
        return table((title, "Description", "Default"), *rows)

    return table((title, "Description"), *(row[:2] for row in rows))


def docstring(name: str, item: Any) -> str:
    # A class would otherwise show the docstring of its parent.
    text = item.__doc__ if inspect.isclass(item) else inspect.getdoc(item)

    if not text or text.startswith(f"{name}("):
        raise DescriptionError(f"{name} has no docstring")

    return inspect.cleandoc(text)


def describe(name: str, item: Any) -> list[str]:
    """Describe a function, or a class without its methods."""
    text, sections = split_docstring(docstring(name, item))
    parameters = parameters_of(item)
    blocks = [prose(text)]

    if "Args" in sections:
        entries = read_entries(sections["Args"])
        told = {part for names in entries for part in names.split(", ")}

        if told != parameters.keys():
            wrong = ", ".join(sorted(told ^ parameters.keys()))
            raise DescriptionError(f"{name}: Args and the parameters differ: {wrong}")

        blocks.append(entry_table("Parameter", entries, parameters))
    elif inspect.isclass(item) and parameters and "Attributes" not in sections:
        raise DescriptionError(f"{name} has no Args")

    if "Attributes" in sections:
        entries = read_entries(sections["Attributes"])
        blocks.append(entry_table("Attribute", entries, parameters))

    if "Returns" in sections:
        blocks.append("Returns: " + prose(sections["Returns"]))

    if "Raises" in sections:
        blocks.append(entry_table("Exception", read_entries(sections["Raises"]), {}))

    if "Example" in sections:
        blocks.append(f"```python\n{sections['Example']}\n```")

    return blocks


def method_table(item: type) -> str:
    rows = []

    for name, member in vars(item).items():
        if name.startswith("_"):
            continue

        if isinstance(member, property):
            call, function = name, member.fget
        elif isinstance(member, staticmethod | classmethod):
            function = getattr(item, name)
            call = signature(name, function)
        elif inspect.isfunction(member):
            call, function = signature(name, member), member
        else:
            continue

        text, _ = split_docstring(docstring(f"{item.__name__}.{name}", function))

        if re.search(r"^( +|- )", text, re.MULTILINE):
            raise DescriptionError(f"{item.__name__}.{name}: a list does not fit a table")

        rows.append((f"`{call}`".replace("|", "\\|"), escape(" ".join(text.split()))))

    return table(("Method", "Description"), *rows) if rows else ""


def write_section(section: Section) -> list[str]:
    module = importlib.import_module(section.module)
    names = ", ".join(section.names)
    line = f"from {section.module} import {names}"

    if len(line) > 88:
        names = "".join(f"\n    {name}," for name in section.names)
        line = f"from {section.module} import ({names}\n)"

    blocks = [f"## {section.title}", f"```python\n{line}\n```"]

    if section.intro:
        blocks.append(section.intro)

    items = [(name, getattr(module, name)) for name in section.names]

    if section.short:
        rows = [
            (f"`{name}`", prose(docstring(name, item).split("\n\n")[0]))
            for name, item in items
        ]
        return [*blocks, table(("Class", "Description"), *rows)]

    for name, item in items:
        if inspect.isclass(item):
            if len(items) > 1:
                blocks.append(f"### {name}")
            blocks += describe(name, item)
            blocks.append(method_table(item))
        else:
            blocks += [f"### {name}", f"`{signature(name, item)}`"]
            blocks += describe(name, item)

    return blocks


def check_names() -> None:
    described = {name for section in SECTIONS for name in section.names}

    for module_name in PUBLIC_MODULES:
        module = importlib.import_module(module_name)
        missing = [
            name
            for name in module.__all__
            if name not in described and not name.startswith("__")
        ]
        if missing:
            raise DescriptionError(f"{module_name}: not in any section: {missing}")


def build() -> str:
    """Return the content of the reference."""
    check_names()
    contents = "\n".join(
        f"- [{section.title}](#{section.title.lower().replace(' ', '-')})"
        for section in SECTIONS
    )
    blocks = [INTRO.strip(), contents]

    for section in SECTIONS:
        blocks += write_section(section)

    return "\n\n".join(block for block in blocks if block) + "\n"


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv

    try:
        text = build()
    except DescriptionError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if "--check" in arguments:
        if API_FILE.read_text(encoding="utf-8") == text:
            return 0

        print("The API reference is old. Run: python tools/api_reference.py")
        return 1

    API_FILE.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
