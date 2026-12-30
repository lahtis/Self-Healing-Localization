"""Command shl languages: find the code of a language in GLFM."""

import argparse
import difflib
import sys

from shl.language_validator import LanguageValidator


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="shl languages",
        description="Find a language in GLFM by its English name or its code.",
    )
    parser.add_argument("text", nargs="+", help="Such as Finnish, sami or fi")
    text = " ".join(parser.parse_args(argv).text)

    languages = LanguageValidator()

    if not languages.is_loaded:
        print("error: the GLFM database cannot be read", file=sys.stderr)
        return 2

    found = languages.search(text)

    for info in found:
        print(f"{info['id']}  {info.get('iso639_1') or '':2}  {info['name']}")

    if found:
        return 0

    print(f"error: GLFM does not have '{text}'", file=sys.stderr)
    names = {info["name"].casefold(): info["name"] for info in languages.languages.values()}
    similar = difflib.get_close_matches(text.casefold(), names)

    if similar:
        print(
            f"Similar names: {', '.join(names[name] for name in similar)}",
            file=sys.stderr,
        )

    print("The names are in English.", file=sys.stderr)
    return 1
