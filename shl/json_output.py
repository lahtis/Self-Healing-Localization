"""
File: shl/json_output.py
Author: Tuomas Lähteenmäki
License: MIT
Description:
    The option --json of the commands. With it everything is JSON, also a
    wrong argument and the warnings, so that a program or an AI can read it.
"""

import argparse
import contextlib
import json
import logging
import sys
from collections.abc import Iterator, Sequence
from typing import Any, NoReturn

from shl.config.policy_manager import ConfigManager


class JsonParser(argparse.ArgumentParser):
    """A parser with the option --json.

    Args:
        fields: The fields of the output with their empty values. They are
            printed when an argument is wrong.
        options: The options of ArgumentParser.
    """

    def __init__(self, fields: dict[str, Any], **options: Any) -> None:
        # A shortened --json would not be noticed in a wrong command.
        super().__init__(allow_abbrev=False, **options)
        self._fields = fields
        self._as_json = False
        self.add_argument(
            "--json",
            action="store_true",
            help="Print JSON, also for errors. For other programs and AI",
        )

    def parse_args(self, args: Sequence[str], namespace: Any = None) -> Any:  # type: ignore[override]
        # An argument after "--" can look like an option.
        options = args[: args.index("--")] if "--" in args else args
        self._as_json = "--json" in options
        return super().parse_args(args, namespace)

    def error(self, message: str) -> NoReturn:
        if not self._as_json:
            super().error(message)

        print_json(self._fields | {"error": message, "warnings": []})
        sys.exit(2)


class _Collector(logging.Handler):
    """Collects the warnings of the library. The same one is kept only once."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()

        if message not in self.messages:
            self.messages.append(message)


@contextlib.contextmanager
def collected_warnings() -> Iterator[list[str]]:
    """Collect the warnings into a list instead of showing them."""
    logger = logging.getLogger("shl")
    collector = _Collector()
    propagate, handlers = logger.propagate, logger.handlers
    logger.propagate, logger.handlers = False, [collector]

    try:
        # The policy was read when SHL was imported, before the warnings were
        # collected. It is read again to tell if the file is broken.
        with ConfigManager():
            pass

        yield collector.messages
    finally:
        logger.propagate, logger.handlers = propagate, handlers


def print_json(report: dict[str, Any]) -> None:
    print(json.dumps(report, ensure_ascii=False, indent=4))
