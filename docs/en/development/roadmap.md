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
- **`googlev3.py` stays in reserve.** Nothing uses it, because Google Cloud Translation v3
  needs the sign-in of a service account. SHL uses `googlev2.py`.
- **No `config.toml`.** The reasons are in the
  [configuration guide](../guides/configuration.md#why-there-is-no-configtoml).

## Next

| What | Why |
| --- | --- |
| Release a new version on PyPI | PyPI has 0.4.0. It saves untranslated texts when no service is enabled, and the example of the README does not work with it |
| Test Google, Microsoft, Papago and Yandex with real keys | They have been checked only against mock servers. See [Testing](testing.md) |

## Gaps in the code

| Area | Gap | Proposal |
| --- | --- | --- |
| Plural forms | `shl-extract` finds the singular and the plural, but SHL has no function that chooses the form when the application runs. Languages with more than two forms, such as Russian, are not supported. GLFM has no plural rules | Decide first where the rules come from |
| MyMemory | An answer with a match of 0.1 or more is accepted. In rare languages a match of 0.2–0.4 was often a sentence about something else, and it is saved as the translation | Measure which limit removes the wrong sentences but keeps the good answers |
| Migration | Old language files stay in the folder after they have been moved to the new names | An option that removes them |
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
