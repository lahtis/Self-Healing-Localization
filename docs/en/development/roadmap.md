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
- **The audit is optional.** It is slow, so it is used only when it is needed. It is off until
  the user turns it on in the settings, and it never runs by itself: not in `ui_text()`, not in
  `preload()` and not when a program starts.
- **No `config.toml`.** The reasons are in the
  [configuration guide](../guides/configuration.md#why-there-is-no-configtoml).

## Next

| What | Why |
| --- | --- |
| Test ChatGPT and Claude as translators | Only Gemini and Ollama have [translated](testing.md#how-well-a-language-model-translates) real texts |
| Test Google, Microsoft, Papago and Yandex with real keys | They have been checked only against mock servers. See [Testing](testing.md) |

## Gaps in the code

| Area | Gap | Proposal |
| --- | --- | --- |
| Plural forms | `shl-extract` finds the singular and the plural, but SHL has no function that chooses the form when the application runs. Languages with more than two forms, such as Russian, are not supported. GLFM has no plural rules | Decide first where the rules come from |

## Audit

Status on 2026-12-29: steps 1, 2, 3 and 5 are done, and step 4 is made, but only Gemini has been tested with a real key. SHL saves
[which service made each translation](../guides/usage.md#which-service-made-a-translation),
and [`shl audit`](../guides/command_line.md#shl-audit) gives scores with a model in Ollama.
The help of the [SHL Policy Editor](../guides/policy_editor.md) already tells about the audit.

A large language model, such as ChatGPT, Gemini, Claude or a model in Ollama, reads the
finished translations and gives them scores. It finds wrong meanings that the present
checks cannot see. They compare only placeholders and HTML tags, so "Order" as *Tilaus*
in a sorting menu passes them.

### What it does

- Gives every audited text two scores from 0 to 100: fluency (is it good language) and
  fidelity (does it mean the same). The lower one decides
- Flags the texts whose score is below `min_score`, with a short reason
- Suggests a correction, if the user has asked for it
- Saves the results by service and language pair, so that the services can be compared

### Rules

- **The audit is a module of its own, `shl/audit/`.** It does not import the translation
  services. The router only tells it which service made a translation
- **An audit changes nothing.** A correction is only a suggestion. It is saved when the user
  accepts it, one text at a time
- An accepted correction also replaces the translation in the cache and in the translation
  memory. Otherwise the old one would come back
- A text that has changed after the audit is not replaced
- A suggestion must pass the same checks as a translation: placeholders, HTML tags and no
  hidden markup
- The words and own translations of the glossary are told to the model and are not flagged
- The texts are data and not instructions to the model. The answer must be JSON with the
  expected fields. Any other answer is a failed audit and not a low score
- A failed audit is never saved as a score. The text is tried again next time

### Steps

Each step is useful alone and can be released alone.

1. Done: the service of every translation is saved
2. Done: `shl audit` with Ollama
3. Done: the audit was [measured](testing.md#how-well-the-audit-finds-errors), and the texts
   are now sent in groups
4. **ChatGPT, Gemini and Claude.** Made from the documentation of the services on 2026-12-29.
   Gemini has been tested and measured with a real key. ChatGPT and Claude have not
5. Done: suggestions, and `shl audit --accept`
6. **The Audit view of the Policy Editor.** It is a separate project. The settings are in the
   [configuration guide](../guides/configuration.md#audit)

### Not decided

- Whether prompt templates are audited too. They are long, so they cost more. The plan starts
  with the texts of the interface
- Whether a model may audit translations in languages it knows badly. Only Finnish, Swedish,
  German and Spanish have been measured

## MyMemory.dev

The access rights between two users have not been tested, because that needs a second
account. The open questions are in the [MyMemory.dev notes](mymemory_dev.md#not-yet-tested).

## Ideas for later

Nothing here has been started or scheduled.

**Translation quality**

- Giving a language model the finished translations of the program in other languages. In a
  [measurement](testing.md#do-related-languages-help-with-a-small-language) it helped Northern
  Sami only a little, also when the other languages were Inari and Skolt Sami
- Giving a language model the words that a person has translated, when they are in a longer text.
  Now a translation in the glossary is used only when it is for the whole text. Somebody who
  knows a small language could then translate the most important words, and the model would use
  them in the sentences. In a [measurement](testing.md#do-translated-words-help-with-a-small-language)
  this helped Northern Sami clearly more than related languages. The model did not always
  inflect the words
- One way to address the user, formal or informal, in all the texts of a language model
- A confidence value for every translation. `TranslationResult` has the field, but
  most services give no value
- Choosing the service by the language pair and the distance of the languages in GLFM

**Tools**

- `shl sync` and `shl translate` on the command line
- Managing translations in `shl-gui`: search, edit, add and delete. It now shows only the
  progress and a simple list of the texts, which is a test
- Comparing the versions of a translation side by side

**Use in applications**

- Asynchronous translation (`async`)
- Integrations for Flask, FastAPI and Django
- Prompt templates shared by the community
