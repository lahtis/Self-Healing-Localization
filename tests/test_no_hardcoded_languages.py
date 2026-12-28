"""
The code of the library must not contain fixed language codes.

The identity of a language comes from GLFM, the languages of a service from
the service, and the default language from shl/data/defaults.json. If this
test fails, fix the lookup. Do not add an exception here.
"""

import ast
import re
from pathlib import Path

import pytest

import shl
from shl.utils.glfm_load_database import load_language_data

LIBRARY = Path(shl.__file__).parent
TAG = re.compile(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*")
ABOUT_LANGUAGE = re.compile(r"lang|locale|(^|_)(source|target)(_|$)", re.IGNORECASE)

# A collection is a language list when at least this many, and this share, of
# its texts are language codes. Three-letter words are often valid codes.
LIST_SIZE = 3
LIST_SHARE = 0.75


@pytest.fixture(scope="module")
def codes():
    languages = load_language_data()
    return set(languages) | {
        info["iso639_1"] for info in languages.values() if info.get("iso639_1")
    }


def _find_languages(source, codes):
    """Return (line, text) for every fixed language code or list."""

    def is_code(text):
        base = re.split("[-_]", text)[0].lower()
        return bool(TAG.fullmatch(text)) and base in codes

    def names(node):
        """Names and texts in a node, other than possible codes."""
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                yield child.id
            elif isinstance(child, ast.Attribute):
                yield child.attr
            elif isinstance(child, ast.arg):
                yield child.arg
            elif (
                isinstance(child, ast.Constant)
                and isinstance(child.value, str)
                and not is_code(child.value)
            ):
                yield child.value

    def about_language(*nodes):
        return any(
            ABOUT_LANGUAGE.search(name) for node in nodes for name in names(node)
        )

    def code_values(*nodes):
        """Codes that are the value itself, also as one branch of it."""
        for node in nodes:
            if isinstance(node, ast.Constant):
                if isinstance(node.value, str) and is_code(node.value):
                    yield node.lineno, node.value
            elif isinstance(node, ast.BoolOp):
                yield from code_values(*node.values)
            elif isinstance(node, ast.IfExp):
                yield from code_values(node.body, node.orelse)

    found = set()
    tree = ast.parse(source)

    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Set, ast.Tuple, ast.Dict)):
            groups = [[node]]

            if isinstance(node, ast.Dict):
                groups += [[key for key in node.keys if key], node.values]

            for group in groups:
                texts = [
                    child.value
                    for part in group
                    for child in ast.walk(part)
                    if isinstance(child, ast.Constant)
                    and isinstance(child.value, str)
                ]
                hits = [text for text in texts if is_code(text)]

                if len(hits) >= max(LIST_SIZE, LIST_SHARE * len(texts)):
                    found.add((node.lineno, " ".join(hits[:5])))

        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if key is not None and about_language(key):
                    found.update(code_values(value))

        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            words = re.split(r"[\s,;|]+", node.value.strip())

            if len(words) > LIST_SIZE and all(map(is_code, words)):
                found.add((node.lineno, " ".join(words[:5])))

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            positional = arguments.posonlyargs + arguments.args
            pairs = list(
                zip(reversed(positional), reversed(arguments.defaults))
            ) + list(zip(arguments.kwonlyargs, arguments.kw_defaults))

            for argument, default in pairs:
                if default is not None and ABOUT_LANGUAGE.search(argument.arg):
                    found.update(code_values(default))

            if ABOUT_LANGUAGE.search(node.name):
                for child in ast.walk(node):
                    if isinstance(child, ast.Return) and child.value:
                        found.update(code_values(child.value))

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = getattr(node, "targets", None) or [node.target]

            if node.value is not None and about_language(*targets):
                found.update(code_values(node.value))

        elif isinstance(node, (ast.Compare, ast.BoolOp, ast.IfExp)):
            if about_language(node):
                parts = (
                    [node.left, *node.comparators]
                    if isinstance(node, ast.Compare)
                    else [node]
                )
                found.update(code_values(*parts))

        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg and ABOUT_LANGUAGE.search(keyword.arg):
                    found.update(code_values(keyword.value))

            # The first argument of get() is a key, not a language.
            is_get = getattr(node.func, "attr", None) == "get"

            if is_get and node.args and about_language(node.args[0]):
                found.update(code_values(*node.args[1:]))
            elif not is_get and about_language(node.func):
                found.update(code_values(*node.args))

    return sorted(found)


@pytest.mark.parametrize(
    "source",
    [
        'CODES = {"fi", "en", "sv"}',
        'PAIRS = [("fi", "en"), ("en", "fi")]',
        'NAMES = {"fi": "Finnish", "en": "English", "sv": "Swedish"}',
        'ALIASES = {"nor": "nb", "nob": "no"}',
        'CODES = "fi en sv da".split()',
        'def translate(text, source_lang="en"): pass',
        'def translate(*, base_language="eng"): pass',
        'language = "zh-Hant"',
        'config = {"language": "en"}',
        'value = config.get("base_lang", "en")',
        'value = language or "en"',
        'value = "en" if not args else args[0]; lang = "en" if x else y',
        'if self.lang_code == "nb": pass',
        'def detect_language(): return "en"',
        'adapter.translate(target_lang="fi")',
        'parser.normalize_language("fi")',
    ],
)
def test_fixed_languages_are_found(codes, source):
    assert _find_languages(source, codes)


@pytest.mark.parametrize(
    "source",
    [
        '"""Examples: "fi", "en" and "sv"."""',
        'WORDS = ("key", "default", "context", "env")',
        'value = language_info.get("id")',
        'value = config.get("ttl", 5)',
        'payload["to"] = request.target_lang',
        'language = DEFAULT_LANGUAGE',
        'request_languages(method="GET")',
    ],
)
def test_other_texts_are_not_reported(codes, source):
    assert _find_languages(source, codes) == []


def test_library_has_no_fixed_languages(codes):
    found = [
        f"{path.relative_to(LIBRARY.parent)}:{line}: {text}"
        for path in sorted(LIBRARY.rglob("*.py"))
        for line, text in _find_languages(
            path.read_text(encoding="utf-8"), codes
        )
    ]

    assert not found, "Fixed languages in the code:\n" + "\n".join(found)
