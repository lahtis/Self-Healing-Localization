#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: scripts/publish-ppa.sh [options]

Build signed Debian source packages for a Launchpad PPA, one for each Ubuntu
series of scripts/ppa.conf, into dist-deb/ppa/<version>/.

Options:
  --upload              Upload the packages with dput when all are built.
  --ppa PPA             Launchpad PPA to use instead of the one in
                        scripts/ppa.conf, for example ppa:owner/name.
  --series SERIES       Comma- or space-separated Ubuntu series to use instead
                        of those in scripts/ppa.conf.
  --key KEYID           GPG key to sign with.
  --unsigned            Do not sign, for trying the build. Launchpad does not
                        accept these packages.
  --git-ref REF         Git ref to build (default: the tag of the version at
                        the top of debian/changelog).
  --dry-run             Show what would be built.
  -h, --help            Show this help.

The packages are built from git, so changes in the working tree are left out
and the working tree is not changed.
EOF
}

fail() {
    echo "$1" >&2
    exit 1
}

cd "$(dirname "$0")/.."

package="$(dpkg-parsechangelog -SSource)"
ppa=""
series=""
# shellcheck source=scripts/ppa.conf
. scripts/ppa.conf

key_id=""
git_ref=""
unsigned=0
upload=0
dry_run=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --ppa|--series|--key|--git-ref)
            [[ -n "${2:-}" ]] || fail "$1 needs a value."
            case "$1" in
                --ppa) ppa="$2" ;;
                --series) series="$2" ;;
                --key) key_id="$2" ;;
                --git-ref) git_ref="$2" ;;
            esac
            shift 2
            ;;
        --unsigned) unsigned=1; shift ;;
        --upload) upload=1; shift ;;
        --dry-run) dry_run=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *)
            echo "Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

read -r -a series_list <<< "${series//,/ }"
[[ ${#series_list[@]} -gt 0 ]] || fail "No series specified."

if [[ "$upload" -eq 1 ]]; then
    [[ -n "$ppa" ]] || fail "No PPA in scripts/ppa.conf. Give it with --ppa."
    [[ "$dry_run" -eq 0 ]] || fail "--upload cannot be combined with --dry-run."
    [[ "$unsigned" -eq 0 ]] || fail "--upload cannot be combined with --unsigned."
    command -v dput >/dev/null || fail "dput was not found. Install it with: sudo apt install dput"
fi
for cmd in dpkg-buildpackage dch; do
    command -v "$cmd" >/dev/null || fail "Required command not found: $cmd"
done

if [[ -z "$git_ref" ]]; then
    git_ref="refs/tags/$(dpkg-parsechangelog -SVersion)"
    git rev-parse -q --verify "$git_ref^{commit}" >/dev/null ||
        fail "There is no tag ${git_ref#refs/tags/}. Make the release first, or give --git-ref."
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/source"
git archive "$git_ref" | tar -x -C "$work/source"

[[ -f "$work/source/debian/changelog" ]] ||
    fail "${git_ref#refs/tags/} has no debian folder. Give a newer commit with --git-ref."
version="$(dpkg-parsechangelog -l "$work/source/debian/changelog" -SVersion)"
grep -qxF "__version__ = \"$version\"" "$work/source/shl/_version.py" ||
    fail "debian/changelog and shl/_version.py have different versions in $git_ref."

for name in "${series_list[@]}"; do
    output="dist-deb/ppa/${version}ppa1~${name}1"
    [[ ! -e "$output" ]] || fail "$output exists already. A new package needs a new version."
done

# dch stops to ask if it does not know who makes the change.
maintainer="$(sed -n 's/^Maintainer: //p' "$work/source/debian/control")"
export DEBFULLNAME="${maintainer% <*}"
DEBEMAIL="${maintainer##*<}"
export DEBEMAIL="${DEBEMAIL%>}"

build_args=(-S)
[[ -z "$key_id" ]] || build_args+=("-k$key_id")
[[ "$unsigned" -eq 0 ]] || build_args+=(-us -uc)

changes=()
for name in "${series_list[@]}"; do
    ppa_version="${version}ppa1~${name}1"
    output="dist-deb/ppa/$ppa_version"
    echo "$name: $output/"
    [[ "$dry_run" -eq 0 ]] || continue

    mkdir "$work/$name"
    cp -a "$work/source" "$work/$name/$package-$version"
    (
        cd "$work/$name/$package-$version"
        dch --distribution "$name" --newversion "$ppa_version" \
            --force-distribution "Build for the Ubuntu $name PPA."
        dpkg-buildpackage "${build_args[@]}"
    )
    mkdir -p "$output"
    find "$work/$name" -maxdepth 1 -type f -exec mv -t "$output" {} +
    changes+=("$output/${package}_${ppa_version}_source.changes")
done

if [[ "$upload" -eq 1 ]]; then
    for file in "${changes[@]}"; do
        echo "Uploading: $file"
        dput "$ppa" "$file"
    done
fi
