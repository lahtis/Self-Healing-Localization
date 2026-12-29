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
| Test Google, Microsoft, Papago and Yandex with real keys | They have been checked only against mock servers. See [Testing](testing.md) |

## Gaps in the code

| Area | Gap | Proposal |
| --- | --- | --- |
| Plural forms | `shl-extract` finds the singular and the plural, but SHL has no function that chooses the form when the application runs. Languages with more than two forms, such as Russian, are not supported. GLFM has no plural rules | Decide first where the rules come from |

## Audit

Status: planned on 2026-12-29. Step 1 is done: SHL saves which service made each
translation, see [the guide](../guides/usage.md#which-service-made-a-translation). The help of the
[SHL Policy Editor](../guides/policy_editor.md) already tells about it.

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

### How it is used

```bash
shl audit locales/ --base-lang en --language fi --source src/
```

- It is a command of its own. `ui_text()` and `preload()` never wait for a language model
- It is off until the user enables an audit service. Nothing is sent before that
- The model gets the text, the translation, the two languages with their names from GLFM,
  and the `context` that `shl-extract` finds in the code. The texts leave the computer,
  except with Ollama, and the guide must say so
- A text is not audited again while the text, the translation, the context and the model
  are the same

### Settings

Audit services have a section of their own in `shl-policy-config.json`, because their
settings differ from those of the translation services:

```json
"audit": {
  "Ollama": {
    "enabled": false,
    "priority": 1,
    "model": "",
    "min_score": 70,
    "sample_rate": 1.0,
    "suggest": false,
    "timeout": 60,
    "retry": 2,
    "retry_delay": 2.0,
    "requires_env": []
  }
}
```

- `model` has no default. The names of the models change, so they are never in the code. An
  enabled service without a model is reported as an error
- `sample_rate` is the share of the texts to audit, from 0 to 1. The same texts are chosen
  every time, so that two audits can be compared
- The numbers above are examples until step 3 has measured them
- Keys are in `~/.config/shl/.env`, as for the other services. The addresses of the official
  services are in the code. The address of Ollama is a setting, because the user runs it
- SHL and Policy Editor 0.6.1 already accept a file that has this section

### What is missing from SHL

| Need | Now | Plan |
| --- | --- | --- |
| A place for the results | `~/.config/shl/audits.sql` has only the services of the translations | A table of its own in the same database. A translation whose service is not known is reported as "unknown" |
| Services that answer with scores | The adapters only translate | Audit adapters of their own, with the same safe HTTP functions and only the standard library |
| Limits of use | `shl usage` counts the characters of the translation services | Count the audit services in the same way, so that the user can limit the costs |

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
2. **`shl audit` with one service.** Ollama first: it is free, needs no key, and the texts
   stay on the computer. It shows the scores and the flagged texts
3. **Measure the audit itself** before its scores are trusted. The
   [context measurement](testing.md#what-a-context-does) gives a test set of right and wrong
   translations. Count how many wrong ones are found and how many right ones are flagged in
   vain, choose `min_score` by the result, and write it in [Testing](testing.md)
4. **ChatGPT, Gemini and Claude**, each tested with a real key
5. **Suggestions**, and the command that accepts them
6. **The Audit view of the Policy Editor.** It is a separate project, and needs the final
   form of the `audit` section from step 2

### Not decided

- Whether prompt templates are audited too. They are long, so they cost more. The plan starts
  with the texts of the interface
- Whether a model may audit translations in languages it knows badly. Step 3 must show which
  languages give reliable scores

## MyMemory.dev

The access rights between two users have not been tested, because that needs a second
account. The open questions are in the [MyMemory.dev notes](mymemory_dev.md#not-yet-tested).

## Ideas for later

Nothing here has been started or scheduled.

**Translation quality**

- Translation through a language model for texts that the services cannot translate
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
