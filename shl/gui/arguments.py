"""The arguments of shl-gui. GTK is not needed for reading them."""

import argparse
from collections.abc import Sequence
from pathlib import Path


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    """Read the arguments. The first one is the name of the command.

    language is None if it is not given. The language in the settings of the
    program is then used.
    """
    parser = argparse.ArgumentParser(
        prog="shl-gui",
        description=(
            "Translate the texts of a program and show the progress in a window. "
            "The texts are sent to the services that are on in "
            "shl-policy-config.json."
        ),
    )
    parser.add_argument(
        "program",
        nargs="?",
        default="shl-gui",
        help="Name of the program. The files are saved in ~/.config/<program>",
    )
    parser.add_argument(
        "language",
        nargs="?",
        help="Such as fi. Default: language in config.json of the program",
    )
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="Folder of the source code. Default: the current folder",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Do the same without a window, and print the progress",
    )
    args = parser.parse_args(argv[1:])

    if not args.folder.is_dir():
        parser.error(f"{args.folder} is not a folder")

    return args
