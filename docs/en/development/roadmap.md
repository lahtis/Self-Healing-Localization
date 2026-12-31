# Roadmap

All plans and known gaps of SHL are in this file. When something is done, remove it
from here and add it to the [changelog](../../../CHANGELOG.md). Something is done when it is in the
source code, also before it is released. Every open item was checked against the code on 2026-12-30.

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
| Test ChatGPT and Claude as translators and in the audit | Only Gemini and Ollama have [translated](testing.md#how-well-a-language-model-translates) and audited real texts |
| Try LM Studio, vLLM, LocalAI, KoboldCpp, llamafile, SGLang and TabbyAPI | They have been made from their documentation and code. See [Testing](testing.md#local-engines) |
| Test Google, Microsoft, Papago and Yandex with real keys | They have been checked only against mock servers. See [Testing](testing.md) |

## Gaps in the code

| Area | Gap | Proposal |
| --- | --- | --- |
| Language detection | Google, Microsoft, Papago and Yandex can detect a language, but SHL does not use it | See [Language detection](#language-detection) |
| Audit | It does not notice when a term has been translated with different words in different texts | See [Terms in the audit](#terms-in-the-audit) |
| Writing direction | SHL does not tell whether a language is written from right to left, so every program needs a list of its own | See [Writing direction](#writing-direction) |
| Plural forms | `shl-extract` finds the singular and the plural, but SHL has no function that chooses the form when the application runs. Languages with more than two forms, such as Russian, are not supported. GLFM has no plural rules | Left for later. See [Plural forms](#plural-forms) |

## Plural forms

Studied on 2026-12-30 and left for later. Nothing has been decided or made.

- **Translate with a real number.** With LibreTranslate "5 files" became the correct "5 tiedostoa", but
  "{count} files" got a wrong form. Three texts were tried in seven languages, and the forms were nearly
  always right. The number stayed as digits in 98 of 105 translations. The others were Arabic, which
  often writes it as a word
- **The rule tells which numbers have the same form.** SHL could then translate one example for each
  form, change the number back to the placeholder, and do it before the program starts
- **GLFM is the proposed place for the rules**, because it is the only language data. They would come
  from CLDR. The author of GLFM decides this
- **Without a rule** SHL could translate every number separately. It works for every language, but uses
  the limits of the services, and a new number needs a connection
- The translations of other programs on the computer also have rules, but they do not agree with each
  other. Polish has 3 or 4 forms in them, and Northern Sami 2 or 3

## Writing direction

Not made. Proposed on 2026-12-31, when a guestbook was translated into Arabic. The program had to have
its own list of the languages that are written from right to left.

- **SHL would tell the direction of a language**, `rtl` or `ltr`, and the program would turn its
  window by it. SHL cannot turn the window itself
- **The script decides, not the language.** SHL already knows it: `LanguageParser.get_script()` gives
  `Arab` for Arabic from the `default_script` of GLFM, and another script if the language code has one,
  such as `az-Arab`
- **What is missing is the direction of a script.** GLFM does not have it. A list of scripts in the
  code of SHL would be hard-coded data, so it must come from one of these:
  - **GLFM**, as a new field. The direction is then known also before anything has been translated. The
    author of GLFM decides this
  - **The translated texts.** The standard library of Python knows the direction of every letter
    (`unicodedata.bidirectional`), so most of the letters tell the direction. It needs no list, but
    it works only when there are translations
- **It must be tested** with Arabic, Hebrew, Persian and Urdu, with a language in another script than
  its default one, and with texts that have Latin words among them

## Terms in the audit

Not made. `shl audit` checks every text separately, and the texts of a large program go to the model
in several groups. It gave full scores to every text of a guestbook in which the word "message" had
been translated in two ways in Chinese.

- **A check of its own**, which compares the texts of one language with each other. The scores of a
  single text do not change
- **Find the terms without a model first**: words that are in several original texts, such as
  "Message", "Saved messages" and "Search Messages...". Only the texts that have a term in common are
  sent to the model, so that all of them fit into one question
- **The model tells how each term has been translated**, and SHL counts whether there is more than one
  way. A different form of the same word, such as *viesti* and *viestit*, is not another translation
- **Two translations can be right.** "Order" is a different word in a shop and in a sorted list. The
  contexts must be given, and the result is a note and not a low score
- The user could add the chosen word to the [glossary](../guides/usage.md#glossary)
- It must be measured with texts whose right answers have been written down before the test

## Language detection

SHL detects a language with DetectLanguage, DeepL, the language models, Local, LibreTranslate and
LibreTranslateCommunity. The code and its
history were checked on 2026-12-30: the services below have never had detection in SHL. By their
[documentation](service_features.md) they can do it.

| Service | How it can be tested |
| --- | --- |
| Google, Microsoft, Papago and Yandex | With mock servers, until there are real keys. Tell in [Testing](testing.md) that they have not been tried for real |

- MyMemory is not in the list, because it cannot detect languages
- The settings go to the `language_detection` section, and every service is off by default
- A service that does not have the target language is not asked. The languages come from the
  service itself
- Requests that use the limits of a service are counted in the
  [usage limits](../guides/configuration.md#usage-limits)
- Google and Yandex already tell the language that they found when they translate. SHL only
  compares it with the source language, so it is not detection for the other services

## Audit

Status on 2026-12-29: steps 1, 2, 3 and 5 are done, and step 4 is made, but only Gemini has been tested with a real key. SHL saves
[which service made each translation](../guides/usage.md#which-service-made-a-translation),
and [`shl audit`](../guides/command_line.md#shl-audit) gives scores with a model in Ollama.
The [SHL Policy Editor](../guides/policy_editor.md) has a view for the settings of the audit.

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
6. Done: the Audit view of the Policy Editor. The settings are also in the
   [configuration guide](../guides/configuration.md#audit)

### Not decided

- Whether prompt templates are audited too. They are long, so they cost more. The plan starts
  with the texts of the interface
- Whether a model may audit translations in languages it knows badly. Only Finnish, Swedish,
  German and Spanish have been measured

## SHL Policy Editor

The [editor](../guides/policy_editor.md) is a separate project with a roadmap of its own. Its
documentation and code were compared with SHL on 2026-12-30. The default settings of the audit,
the language models and `shl-config.json` were the same in both.

The editor was checked again later on the same day. It now uses `language_detection`, has the
corrected features of the services, and has views for the glossary, the usage limits and
the settings of SHL. Its policy file works in SHL. A glossary shared from it was also
[fetched for real](testing.md#fetching-a-shared-glossary).

### What SHL has to do

Nothing at the moment. SHL reads `language_detection`, which the Detection view of the editor 0.7.0
saves.

**Detecting the language.** Done: a [language model](../guides/configuration.md#detecting-the-language)
detects the language of a text. The settings are in `language_detection`, a section of its own.

**Local engines.** Done: SHL has the same engines as the editor, with the same names and addresses.
They are only [data](../guides/configuration.md#local-engines), and one class asks them all. Only
llama.cpp has been [tried for real](testing.md#local-engines).

### What the editor could do

There are no proposals at the moment.

### What must stay the same

The editor reads these from SHL. If one of them changes, the editor must be changed too:

- `default_language_models.json`, `default_audit.json` and `default_language_detection.json` in `shl/data/`. The editor reads from
  them which engines SHL has
- `shl.config.provider_capabilities` and `shl.utils.safe_local_http`
- The tables of `~/.config/shl/usages.sql`
- The names of the files and settings in `~/.config/shl/`

## MyMemory.dev

The access rights between two users have not been tested, because that needs a second
account. The open questions are in the [MyMemory.dev notes](mymemory_dev.md#not-yet-tested).

## Ideas for later

Nothing here has been started or scheduled.

**Translation quality**

- Giving a language model the finished translations of the program in other languages. In a
  [measurement](testing.md#do-related-languages-help-with-a-small-language) it helped Northern
  Sami only a little, also when the other languages were Inari and Skolt Sami
- Finding the inflected forms of a glossary word in a text, such as "branches" when the glossary
  has "Branch". Now a language model gets only the words that are in the text in the same form.
  GLFM has no rules for inflection, so another way is needed
- One way to address the user, formal or informal, in all the texts of a language model. A request can
  have `formality`, and the language models get it, but there is no setting that gives it to all
  the texts of a program
- A confidence value for every translation. `TranslationResult` has the field, but
  most services give no value
- Choosing the service by the language pair and the distance of the languages in GLFM

**Tools**

- Managing translations in `shl-gui`: search, edit, add and delete. It now shows only the
  progress and a simple list of the texts, which is a test
- Telling in the window of `shl-gui`, and with its exit code, how many texts have no translation. Now
  only `shl-gui --cli` does it
- Comparing the versions of a translation side by side

**Use in applications**

- Asynchronous translation (`async`)
- An integration for Flask
- Prompt templates shared by the community

**Sharing glossaries**

Done:

- `shl glossary export` and `import` move the words as a file
- The [SHL Policy Editor](../guides/policy_editor.md#glossary) shares them in a public space of
  mymemory.dev, and [`shl glossary fetch`](../guides/usage.md#fetching-a-shared-glossary) adds them from
  there

Not done:

- **With a program.** The developer adds a glossary to the program, and SHL uses it only in that
  program. The user's own glossary is stronger. Now SHL reads only the user's glossary, which is the
  same for all programs, so the user must import the words, and they change the translations of
  every program
- **A common collection.** A project of its own, like GLFM, that has glossaries of many languages.
  The public spaces of mymemory.dev already do a part of this, so there is no hurry.
  It needs rules for the license, for checking the words and for words with several meanings.
  Words cannot be copied from other projects, such as KDE, before their license has been checked
