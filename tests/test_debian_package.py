"""The Debian package has the version of the library."""

import re
from pathlib import Path

from shl._version import __version__

ROOT = Path(__file__).parent.parent


def test_debian_changelog_has_the_version_of_the_library():
    text = (ROOT / "debian" / "changelog").read_text(encoding="utf-8")
    # The packages of the PPA have an ending, such as 0.8.0ppa1~noble1.
    found = re.match(r"python3-shl \(([\d.]+)(?:ppa\d+~\w+)?\) ", text)
    assert found and found[1] == __version__
