# Instructions for coding agents

## Read the documentation first

- **Read the documentation of a feature before you answer, claim, propose or change anything about it.** Do this
  every time, also when you think that you remember it. Start from `docs/en/guides/usage.md`, and search all of
  `docs/` and `README.md`.
- Before you propose new work, check in the guides and in the code that it has not been done. The roadmap alone is
  not enough.
- Before you say that something has not been tested, or ask the user about it, read `docs/en/development/`.
- If the documentation and the code do not agree, tell the user. Do not guess.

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

### Look up languages with `glfm`

These rules are for your own work. The code of SHL must not run `glfm`. They come
from the [GLFM guide for AI assistants](https://codeberg.org/lahtis/GLFM/src/branch/main/docs/en/ai.md).

- Do not answer from memory what the code, script, region, family, relatives, plural
  rules, alphabet or writing direction of a language is. Look it up:
  `glfm show "LANGUAGE" --json --neighbors 5`
- LANGUAGE is an ISO 639 code (`fi`, `fin`), a tag (`fi-Latn-FI`), a Glottocode
  (`finn1318`) or an English name (`Finnish`). Always put it in quotes.
- `"error": "not_found"` or `"ambiguous"`: choose the right language from `matches`
  and look it up again by its `code`. If none of them is clearly right, ask the user.
- `"error": "dataset"`, or the command is missing: tell the user. Do not download or
  install anything without asking.
- An empty value means that the fact is unknown. Say so, and do not guess it.
- `default_script` and `default_region` are the most likely ones, not the only ones.
- `glfm show` uses the research dataset if it is installed, so it can know a language
  that SHL does not. Add `--tier consumer` to see what SHL has by default.

## Language

- Write all code in English: names, comments, docstrings, log and error
  messages, and tests.
