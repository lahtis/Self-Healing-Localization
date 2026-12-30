# Command line

| Command | What it does |
| --- | --- |
| `shl version` | Shows the version |
| `shl audit` | A language model gives scores to the translations. See [shl audit](#shl-audit) |
| `shl usage` | Shows how much each service has translated, and sets [limits](configuration.md#usage-limits) |
| `shl glossary` | Words that are not translated, and your own translations. They can be [shared as a file](usage.md#sharing-a-glossary) or [fetched](usage.md#fetching-a-shared-glossary) from mymemory.dev. See [Glossary](usage.md#glossary) |
| `shl languages` | Finds the code of a language. See [shl languages](#shl-languages) |
| `shl clean` | Finds language files that older versions have left, and [deletes](#shl-clean) them if you want |
| `shl extract` | The same as `shl-extract extract` |
| `shl-extract` | Finds the texts in the source code. It only reads the code and does not run it |
| `shl-gui` | Opens a GTK 4 window that translates the texts and shows the progress |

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

- The first column is the GLFM code, and the second one the two-letter code, if there is one. Both can
  be used everywhere in SHL.
- The start of a word is enough. The language with exactly the same code or name is first.
- GLFM has the names only in English. If nothing is found, SHL shows similar names.
- That GLFM has a language does not mean that a translation service supports it. SHL itself is
  ready for the language. See
  [A language that no service supports](usage.md#a-language-that-no-service-supports).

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
| 0 | Everything is in order |
| 1 | Texts are missing from the base language. With `--strict`, also when the files have keys that the code no longer uses, or a key has two different default texts |
| 2 | A language file is missing or could not be read |

`--json` prints the result as JSON.

### What it finds

By default it reads calls of these functions: `ui_text`, `L`, `template`,
`ensure_ui_key`, `ensure_template_key`, `_`, `gettext`, `ngettext`, `pgettext` and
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

`shl-extract` only finds the texts. SHL has no function that chooses the plural form when
the application runs, so choose the key in your own code. The source code has two forms,
but some languages need more, such as Russian and Arabic. SHL cannot make those.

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
