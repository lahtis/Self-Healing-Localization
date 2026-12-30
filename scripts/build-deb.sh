#!/bin/sh
# Build the Debian package python3-shl into dist-deb/<version>/.
#
# dpkg-buildpackage always writes to the parent folder. The build is done
# in a temporary copy, so nothing is left outside dist-deb/.
# The folder dist/ is only for PyPI, where everything in it is sent.
#
# The folder must be new, so that a released package is never replaced.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
version=$(dpkg-parsechangelog -l "$root/debian/changelog" -S Version)
target="$root/dist-deb/$version"

if [ -e "$target" ]; then
    echo "$target exists already." >&2
    echo "A new package needs a new version. Raise it first." >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

mkdir "$work/source"
cd "$root"
# The files of the working tree, without those that git ignores.
git ls-files -z --cached --others --exclude-standard |
    tar --create --null --files-from=- --ignore-failed-read |
    tar --extract --directory="$work/source"

cd "$work/source"
dpkg-buildpackage -us -uc -b

mkdir -p "$target"
find "$work" -maxdepth 1 -type f -exec mv -f {} "$target/" \;
echo "The package is in $target:"
ls "$target"
