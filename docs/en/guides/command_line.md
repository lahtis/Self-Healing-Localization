# Command line

| Command | What it does |
| --- | --- |
| `shl version` | Shows the version |
| `shl text` | Translates one text. See [shl text](#shl-text) |
| `shl translate` | Translates a program into a language. See [shl translate](#shl-translate) |
| `shl sync` | Translates the texts that are missing from the languages of a program. See [shl sync](#shl-sync) |
| `shl audit` | A language model gives scores to the translations. See [shl audit](#shl-audit) |
| `shl usage` | Shows how much each service has translated, and sets [limits](configuration.md#usage-limits) |
| `shl glossary` | Words that are not translated, and your own translations. They can be [shared as a file](usage.md#sharing-a-glossary) or [fetched](usage.md#fetching-a-shared-glossary) from mymemory.dev. See [Glossary](usage.md#glossary) |
| `shl languages` | Finds the code of a language. See [shl languages](#shl-languages) |
| `shl clean` | Finds language files that older versions have left, and [deletes](#shl-clean) them if you want |
| `shl extract` | The same as `shl-extract extract` |
| `shl-extract` | Finds the texts in the source code. It only reads the code and does not run it |
| `shl-gui` | Opens a GTK 4 window that translates the texts and shows the progress |

The same in short is in the manual pages, in English and in Finnish:

```bash
man shl
```

`shl-extract` and `shl-gui` have pages of their own. The pages are installed with the library on Linux
and other systems that have `man`, and shown in the language of the system. `man -L en shl` shows it in English. In a virtual environment they are found when the environment is active. An editable
installation (`pip install -e`) does not install them, so open the file in the source code:
`man ./man/shl.1`, or `man ./man/fi/shl.1` in Finnish.

## shl text

Translates one text. It is a quick way to try the settings or to look up a word:

```bash
shl text "Save the file" --from en --to fi
```

```text
Tallenna tiedosto
```

With `--json` the output is for another program, such as an AI assistant or a script:

```bash
shl text "Save the file" --from en --to fi --json
```

```json
{
    "text": "Save the file",
    "translation": "Tallenna tiedosto",
    "from": "en",
    "to": "fi",
    "context": null,
    "service": "local",
    "error": null,
    "warnings": []
}
```

- `service` tells which service made the translation. It can also be `cache`, `translation_memory`
  or `glossary`, when no service was needed.
- The fields are always the same. If the text was not translated, `translation` is `null` and `error`
  tells why.
- An error in the command itself, such as a missing `--to`, is JSON too. The fields that are not
  known are then `null`.
- `warnings` is a list of the warnings that SHL would otherwise write to the log, such as a service
  whose key is missing. There can be warnings also when the text was translated.
- Read only the standard output. If a settings file is broken, SHL tells it also in the error
  output when it starts.

| Option | Meaning |
| --- | --- |
| `--from`, `--to` | Language of the text, and language of the translation. Both are required |
| `--context` | Sentence that tells the [meaning of the text](usage.md#context-of-a-text) |
| `--json` | Prints the translation, the service, the errors and the warnings as JSON |
| `--no-cache` | Does not use the translations in the cache, for example to try another service |

- The text is sent to the [services that are on](configuration.md), in the same order as in a
  program. The usage limits and the glossary are used too.
- Without the text the command reads it from another command:

```bash
echo "Save the file" | shl text --from en --to fi > translation.txt
```

- A text that starts with a hyphen needs `--` before it: `shl text --from en --to fi -- "-5 degrees"`.

| Exit code | Meaning |
| --- | --- |
| 0 | The text was translated |
| 1 | No service could translate the text. The error tells why |
| 2 | An argument is wrong, such as an unknown language |

## shl translate

Translates the texts of a program without starting it. A translator gets a draft of the whole
program and only has to correct it:

```bash
shl translate locales/ fi sv --source src/ --base-lang en
```

```text
fin  120 translated, 0 missing
swe  119 translated, 1 missing
  not translated: menu.view
```

The first argument is the folder of the language files, and after it come the languages. The folder is
made if it does not exist.

| Option | Meaning |
| --- | --- |
| `--source` | Folder of the source code. New texts and their [contexts](usage.md#context-of-a-text) are found there. Without it only the texts in the file of the original language are translated |
| `--base-lang` | Language of the original texts. It can be left out if `base_lang` is in [`config.conf`](configuration.md#language-and-translation-settings) of the folder where the command is started |
| `--json` | Prints the result, the errors and the warnings as JSON |

With `--json` the output is for another program, such as an AI assistant or a script:

```json
{
    "folder": "locales",
    "from": "en",
    "languages": [
        {
            "language": "swe",
            "file": "locales/swe.json",
            "translated": 119,
            "missing": 1,
            "not_translated": [
                "menu.view"
            ],
            "error": null
        }
    ],
    "error": null,
    "warnings": []
}
```

- The JSON comes when the whole command is ready, and the fields are always the same. The
  translations themselves are in `file`. It is `null` if the language has no file, because nothing
  could be translated.
- `not_translated` has the keys that were tried without success.
- `error` of a language tells why it was not translated, for example that no service has the language.
  The other `error` tells why the whole command stopped, and it also tells about wrong arguments.
- `warnings` is the same as in [`shl text`](#shl-text).

About translating:

- The texts are sent to the [services that are on](configuration.md). The command turns machine
  translation on by itself, but it does not turn on any service. The
  [usage limits](configuration.md#usage-limits) and the [glossary](usage.md#glossary) are used
  as in a program.
- Texts that somebody has translated or corrected are kept. A text that is still the same as the
  original is translated.
- Every translation is saved at once. You can stop with Ctrl+C and continue later.
- If a service does not support one of the languages, the others are still translated.
- If the original text changes, the old translation stays. Remove it from the file, and give the
  command again.
- Prompt templates are not translated.
- Machine translation makes mistakes. Check the result yourself, or find the most suspicious ones
  with [`shl audit`](#shl-audit).

| Exit code | Meaning |
| --- | --- |
| 0 | Every text has a translation |
| 1 | Some texts could not be translated |
| 2 | The command could not be done, or it stopped before the end |

## shl sync

When the program has new texts, this adds them to every language that is in the folder:

```bash
shl sync locales/ --source src/ --base-lang en
```

The options and the exit codes are the same as in [`shl translate`](#shl-translate). Differences:

- The languages are not given. They are the language files of the folder.
- Only missing texts are translated. A text that is already in a file is never changed or sent, even
  if it is the same as the original.

## shl languages

Finds a language in GLFM by its English name or its code:

```bash
shl languages sami
```

```text
smn      Inari Sami
sjd      Kildin Sami
smj      Lule Sami
sme  se  Northern Sami
...
```

It finds one name or code at a time. All the words belong to the same name, so quotes are not
needed: `shl languages Northern Sami`.

- The first column is the GLFM code, and the second one the two-letter code, if there is one. Both can
  be used everywhere in SHL.
- The start of a word is enough. The language with exactly the same code or name is first.
- GLFM has the names only in English. If nothing is found, SHL shows similar names.
- That GLFM has a language does not mean that a translation service supports it. SHL itself is
  ready for the language. See
  [A language that no service supports](usage.md#a-language-that-no-service-supports).

If you have installed [GLFM](https://github.com/lahtis/GLFM) itself, its own command tells more about a
language, such as its own name, script, writing direction, plural forms and related languages:

```bash
glfm show sme
```

With `--json` the output is for an AI assistant or another program. GLFM has
[instructions for AI assistants](https://codeberg.org/lahtis/GLFM/src/branch/main/docs/en/ai.md) that you can
copy to your own project.

See `glfm --help` and `man glfm`. SHL does not need the command, because the data comes with SHL, but it
uses the newer data that `glfm download --install` saves. See
[Language data](configuration.md#language-data).

## shl audit

A language model reads the finished translations and tells which ones look wrong:

```bash
shl audit locales/ --base-lang en --language fi --source src/
```

```text
Score below 80:

   10  Volume -> Tilavuus  (fin, deepl)
       fluency 100, fidelity 10. The translation means the size of a container.
```

The audit is off until you turn it on. See [Audit](configuration.md#audit).

| Option | Meaning |
| --- | --- |
| `--language` | Audits only this language. By default all languages in the folder |
| `--base-lang` | Language of the original texts. It can be left out if `base_lang` is in the settings |
| `--source` | Folder of the source code. Use it: the [contexts](usage.md#context-of-a-text) of the texts are found there, and without them the model cannot know which meaning is right |
| `--json` | Prints all scores as JSON |
| `--service NAME` | Uses this service, if [several are on](configuration.md#audit) |
| `--models [SERVICE]` | Only shows the models of the service. The folder is not needed |
| `--accept` | Asks the model for corrections, and lets you accept them one by one |

- A translation gets two scores from 0 to 100: fidelity tells if the meaning is right, and
  fluency if the language is good. The lower one decides.
- **Nothing is changed** without `--accept`.
- If a right translation is blamed because it does not say what the context tells, use the words of the
  text also in the [context](usage.md#context-of-a-text).
- The scores are the opinion of a model, and it can be wrong in both directions. A larger
  model is usually better and slower. See the
  [measurement](../development/testing.md#how-well-the-audit-finds-errors).
- The table at the end compares the services that made the translations. "unknown" means that
  SHL [does not know the service](usage.md#which-service-made-a-translation).
- The scores are saved. A translation is sent again only when the text, the translation, the
  context or the model has changed. You can stop with Ctrl+C and continue later.
  Only the group of texts that was being audited is sent again.
- Your own translations in the glossary are not audited. If the model flags a right translation
  every time, [add it to the glossary](usage.md#glossary).

| Exit code | Meaning |
| --- | --- |
| 0 | No translation was flagged, or all of them were corrected |
| 1 | At least one flagged translation was not corrected |
| 2 | The audit could not be done, or it stopped before the end |

### Letters, quotation marks and dates

The command also compares every translation with the [GLFM data](usage.md#letters-dates-and-other-language-data)
of the language, without the model:

```text
Not usual in the language:

  Options -> Opções  (glg)
       Galician has ç, õ only in foreign words and names. Portuguese has them
```

| Remark | What it finds |
| --- | --- |
| Letters | Letters that are not in the alphabet of the language. They can tell that the text is in a near language |
| Quotation marks | Marks that the language does not use. `"` is always accepted |
| Dates | A date in numbers with a year of four digits, such as 12/31/2026 in Finnish, where it is written 31.12.2026. 2026-12-31 is always accepted |

- **A remark is not always an error.** A name can have any letters, and some languages have several right
  quotation marks. The remarks do not change the scores or the exit code.
- Letters that are also in the original text are not told.
- Nothing is told if GLFM does not know the letters, the marks or the dates of the language. Without the
  letters, only the letters of another script are told.
- With `--json` they are in `remarks`.

### Correct the flagged translations

With `--accept` the model also suggests a correction for every flagged translation, and you
choose what is saved:

```text
1/5  Volume  (fin)
  context:    How loud the sound is.
  now:        Tilavuus
  suggestion: Äänenvoimakkuus
  reason:     The translation means the size of a container.
Save the suggestion? [y]es, [e]dit, [n]o, [q]uit:
```

| Answer | What happens |
| --- | --- |
| `y` | The suggestion is saved in the language file |
| `e` | You write the translation yourself |
| `n` | The translation stays as it is |
| `q` | The command ends. What you have accepted before that is saved |

- A model can also suggest a wrong translation. Accept only what you understand.
- A suggestion that has lost a placeholder, an HTML tag or a word that must be kept is not
  offered.
- A translation that has changed after the audit is not replaced.
- The wrong translation is replaced also in the cache, and in the translation memory if it is
  on, so that it does not come back.
- A corrected translation is audited the next time you give the command.
- To see the suggestions without accepting anything, turn on `suggest` in the
  [settings](configuration.md#audit). They are then also in `--json`.

## shl-extract

### List the keys

```bash
shl-extract list src/
```

### Write a file for the base language

```bash
shl-extract extract src/ --output locales/eng.json
```

Without `--output` the command prints a report: how many keys there are and which calls
it could not read.

### Check that no text is missing

```bash
shl-extract check src/ --locales locales/ --base eng
```

The command compares the source code with the language files, and shows how complete each
language is. It is useful in continuous integration:

| Exit code | Meaning |
| --- | --- |
| 0 | No text is missing from the base language |
| 1 | Texts are missing from the base language. With `--strict`, also when the files have keys that the code no longer uses, or a text in the code is not the same as in the file of the base language |
| 2 | The base language is unknown, its file is missing, or a language file could not be read |

To stop continuous integration on every problem, add `--strict`. Without it, such keys
and texts are only told, and the command reminds you of `--strict`.

`--json` prints the result as JSON.

### What it finds

By default it reads calls of these functions: `ui_text`, `L`, `template`,
`ui_plural`, `ensure_ui_key`, `ensure_template_key`, `_`, `gettext`, `ngettext`, `pgettext` and
`npgettext`. Methods such as `engine.ui_text()` are included. Choose others with `--functions`.

The key must be written out in the call. These are only reported as dynamic calls:

```python
ui_text(f"key_{name}")
ui_text(key)
ui_text("a" + "b")
```

### Plural forms and contexts

| Call | Keys | Text to translate |
| --- | --- | --- |
| `ui_plural("files", n, one="{count} file", other="{count} files")` | `files.one` and `files.other` | The form |
| `ngettext("%d file", "%d files", n)` | `%d file` and `%d files` | The same as the key |
| `pgettext("menu", "Open")` | `menu\|Open` | `Open` |
| `npgettext("mail", "%d new", "%d new ones", n)` | `mail\|%d new` and `mail\|%d new ones` | The part after the context |

A context separates two texts that are the same in the source language but not in others,
such as "Open" as a command and as a state. With `ui_text()` no function of its own is
needed, because the key is the context:

```python
ui_text("menu.open", "Open")
ui_text("state.open", "Open")
```

Some languages need more forms than the source code has, such as Russian and Arabic. SHL makes them only for
`ui_plural()`. See [Plural forms](usage.md#plural-forms). `shl-extract check` knows which forms each language
needs. The texts of `ngettext` are translated as they are, two for every language.

## shl clean

Older versions of SHL named the language files in other ways, such as `fi.json`,
`fi-FI.json` or `lang_fi.json`. SHL copies the texts to the new file, `fin.json`, and
leaves the old one in the folder. This shows the old files and deletes nothing:

```bash
shl clean locales/
```

```text
Old      fi.json, all texts are in fin.json
Kept     sv.json, texts different in swe.json: 2
```

This deletes the files that are marked as `Old`:

```bash
shl clean locales/ --delete
```

A file is deleted only when the new file has exactly the same text for every key. Check
first that no other program reads the old file.

## shl-gui

The window needs GTK 4 and PyGObject. On Debian and Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0
```

To load the texts in a program of your own, see
[In a GTK program](usage.md#in-a-gtk-program).

The window shows the progress, and then the texts in a list. The list is a test: the texts
cannot be edited in it. They are in `~/.config/<app>/locales/`, in a file with the same name
as in the library: `fi`, `fin` and `fi-FI` are all `fin.json`.

The language of the texts in the code must be in `base_lang` in `config.conf` of the folder
where the command is started, or in `~/.config/<app>/config.json`. Without it the command
ends with an error.

In a virtual environment, create it with `--system-site-packages`. The same work without
a window:

```bash
shl-gui --cli my-app fin src/
```

With `--cli` the exit code is the same as in [`shl translate`](#shl-translate): 0 when every text has a
translation, 1 when some are missing, and 2 when an argument is wrong, no service is on or the
services do not answer. `shl-gui --help` shows all the arguments.
