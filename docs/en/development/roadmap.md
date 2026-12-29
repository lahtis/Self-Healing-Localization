# Roadmap

All plans and known gaps of SHL are in this file. When something is done, remove it
from here and add it to the [changelog](../../../CHANGELOG.md). Every open item was
checked against the code on 2026-12-29.

## Decisions

These are settled. Do not plan against them.

- **GLFM is the only language data.** SHL adds no other sources, copies or language
  lists in the code.
- **The desktop interface is GTK 4 on Linux.** There will be no web interface.
- **One language at a time.** Languages are never mixed text by text in the interface.
- **No dependencies.** The library uses only the standard library of Python.
- **No `config.toml`.** The reasons are in the
  [configuration guide](../guides/configuration.md#why-there-is-no-configtoml).

## Next

| What | Why |
| --- | --- |
| Release a new version on PyPI | PyPI has 0.4.0. It saves untranslated texts when no service is enabled, and the example of the README does not work with it |
| Test Google, Microsoft, Papago and Yandex with real keys | They have been checked only against mock servers. See [Testing](testing.md) |
| Read the languages of Papago and MyMemory from the services | Their list is a fixed file that comes with SHL |

## Gaps in the code

| Area | Gap | Proposal |
| --- | --- | --- |
| Settings | `config.conf` of a project is not checked for misspelled names | Use the check of `shl-config.json` for it |
| Settings | Only DeepL, Papago, Microsoft and LibreTranslate Community use their time in the `ttl` section | Use it in the other services, or remove the names |
| Router | The state shared by all threads, such as the lists of unavailable services, has no locks | Add locks, or keep the state in an object |
| Cache | The cache is one JSON file. Two processes that use it at the same time can overwrite each other's entries | An optional SQLite cache |
| Scanner | `shl-extract` does not understand plural forms or contexts | Read the plural of `ngettext` and add a way to give a context |
| Migration | Old language files stay in the folder after they have been moved to the new names | An option that removes them |
| Unused code | `googlev3.py`, `libretranslate_mirrors.py`, `local_translator_mirrors.py` and `usage_tracker.py` are not used by anything | Finish them or remove them |
| Documentation | The API reference is written by hand | Generate it from the docstrings |

## MyMemory.dev

The access rights between two users have not been tested, because that needs a second
account. The open questions are in the [MyMemory.dev notes](mymemory_dev.md#not-yet-tested).

## Ideas for later

Nothing here has been started or scheduled.

**Translation quality**

- Translation through a language model for texts that the services cannot translate
- Checking and correcting translations with a language model
- A confidence value for every translation. `TranslationResult` has the field, but
  most services give no value
- Translations that depend on the context, such as a button or a title
- Choosing the service by the language pair and the distance of the languages in GLFM

**Tools**

- `shl sync` and `shl translate` on the command line
- Managing translations in `shl-gui`. It now shows the progress and the loaded texts
- Comparing the versions of a translation side by side

**Use in applications**

- Asynchronous translation (`async`)
- Integrations for Flask, FastAPI and Django
- Prompt templates shared by the community
