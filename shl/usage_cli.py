"""Command shl usage: shows and sets the limits of the services."""

import argparse
import json
import sqlite3
import sys

from shl.audit.settings import DEFAULTS_FILE
from shl.engine.translation.router import (
    get_account_usage,
    get_usage_stats,
    reset_usage,
    set_usage_limit,
)
from shl.engine.translation.usage_tracker import PERIODS, USAGE_FILE


def _amount(value: str) -> int | None:
    return None if value == "none" else int(value)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shl usage",
        description="Show how much each service has been used.",
    )
    commands = parser.add_subparsers(dest="command")

    limit = commands.add_parser("limit", help="Set or remove a limit")
    limit.add_argument("service", help="Name of the service, such as deepl")
    limit.add_argument("period", choices=PERIODS)
    limit.add_argument("amount", type=_amount, help="Characters or tokens, or none")

    reset = commands.add_parser("reset", help="Start the count from zero")
    reset.add_argument("service", nargs="?", help="Default: all services")

    return parser


def _show() -> None:
    rows = [["Service", "Today", "This month", "Total", "One text"]]

    audits = {name.lower() for name in json.loads(DEFAULTS_FILE.read_text("utf-8"))}

    for service, stats in get_usage_stats().items():
        row = [f"{service} (tokens)" if service in audits else service]

        for period in ("day", "month", "total"):
            limit = stats[period]["limit"]
            used = str(stats[period]["characters"])
            row.append(used if limit is None else f"{used} / {limit}")

        limit = stats["text"]["limit"]
        row.append("" if limit is None else f"max {limit}")
        rows.append(row)

    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]

    for line in rows:
        cells = (cell.ljust(width) for cell, width in zip(line, widths, strict=True))
        print("  ".join(cells).rstrip())

    print(f"\nCharacters, or tokens in an audit. The limits are in {USAGE_FILE}")

    # Includes the use of the same key outside SHL.
    for service, account in get_account_usage().items():
        limit = "no limit" if account["limit"] is None else account["limit"]
        print(f"According to {service}: {account['characters']} / {limit}")


def main(argv: list[str]) -> int:
    args = _build_parser().parse_args(argv)

    try:
        if args.command == "limit":
            set_usage_limit(args.service, args.period, args.amount)
        elif args.command == "reset":
            reset_usage(args.service)

        _show()
    except (ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    return 0
