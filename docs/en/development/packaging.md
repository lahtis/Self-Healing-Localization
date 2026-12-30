# Debian package and PPA

The Debian package is `python3-shl`. It has the library `shl`, the commands `shl`, `shl-extract`
and `shl-gui`, and their manual pages in English and in Finnish. The files that tell how it is built
are in `debian/`.

## Building the package

```bash
sudo apt install build-essential devscripts debhelper dh-python pybuild-plugin-pyproject python3-all python3-setuptools python3-wheel python3-pytest
```

```bash
scripts/build-deb.sh
```

```bash
sudo apt install ./dist/DEBIAN/<version>/python3-shl_<version>_all.deb
```

The package is built from the files of the working tree, and all the tests are run. It takes a few
minutes. `DEB_BUILD_OPTIONS=nocheck` before the command leaves the tests out.

Every version gets a folder of its own in `dist/DEBIAN/`, and the source packages of the PPA in
`dist/PPA/`. Git ignores them. An existing package is never replaced.

The packages of PyPI are in `dist/` itself. Before building them, remove only the old ones. Removing the
whole folder `dist/` would also remove the Debian packages:

```bash
rm -f dist/*.whl dist/*.tar.gz
```

```bash
python3 -m build
```

Send only them, and not `dist/*`:

```bash
twine upload dist/*.whl dist/*.tar.gz
```

## Sending to the PPA

`scripts/publish-ppa.sh` makes a signed source package for each Ubuntu series, and Launchpad builds the
packages from them. The address of the PPA and the series are in `scripts/ppa.conf`. The PPA is the same
as for the [SHL Policy Editor](../guides/policy_editor.md).

```bash
scripts/publish-ppa.sh --dry-run
```

```bash
scripts/publish-ppa.sh --upload
```

The script needs `dput` and a GPG key that Launchpad knows. It uses the git tag of the version, and not
the files of the working tree. The tag 0.8.0 is older than the folder `debian/`, so that version needs
`--git-ref main`:

```bash
scripts/publish-ppa.sh --git-ref main --upload
```

Launchpad does not accept the same version twice.

## A new version

1. Change the version in `shl/_version.py` and in `CHANGELOG.md`
2. Add an entry to `debian/changelog`. A test checks that the version is the same
3. Commit, and make the tag
4. Build and send the packages
