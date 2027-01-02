# Instructions for coding agents

## Git

- Do not create branches. Work directly on `main`.
- Always commit finished work without asking first. Commit only the files
  that belong to the change.

## Changelog

- Update `CHANGELOG.md` with every change, in the same commit.
- Add entries under `## [Unreleased]`, which is always the topmost section.
  Put the newest entry first.
- Follow [Semantic Versioning](https://semver.org/). On release, rename
  `[Unreleased]` to the new version with its date and add a new, empty
  `[Unreleased]` section above it.

## No hard-coding

- Do not hard-code data anywhere in the code. This includes language codes,
  language names, aliases and lists of supported languages.
- Take the identity of a language and its relations from GLFM, the languages of
  a service from the service itself, and settings from the configuration.
- If a source lacks something, fix the lookup or report the gap. Do not add an
  exception for one language or one service.

## GLFM

- Read the [GLFM README](https://github.com/lahtis/GLFM) before you touch
  anything that concerns languages.
- The language data always comes from GLFM: from the data that GLFM has saved
  for the user, or else from the database in `shl/data/` that comes with SHL. Do
  not add other sources, copies, downloads or dependencies. SHL does not
  download or build the data itself, and works also without the `glfm` command.
- When the code starts to read a new field of GLFM, add it to `REQUIRED_FIELDS`
  in `shl/utils/glfm_load_database.py`.
- Do not change GLFM or its data. The user updates it about once a year, and SHL
  must then work without code changes.
- The script and region of a language are in `bcp47`, `default_script` and
  `default_region`. Another script is given in the language code, such as
  `zh-Hant`.

## Language

- Write all code in English: names, comments, docstrings, log and error
  messages, and tests.
