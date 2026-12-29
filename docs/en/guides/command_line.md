# Command line

| Command | What it does |
| --- | --- |
| `shl version` | Shows the version |
| `shl usage` | Shows how much each service has translated, and sets [limits](configuration.md#usage-limits) |
| `shl glossary` | Words that are not translated, and your own translations. See [Glossary](usage.md#glossary) |
| `shl clean` | Finds language files that older versions have left, and [deletes](#shl-clean) them if you want |
| `shl extract` | The same as `shl-extract extract` |
| `shl-extract` | Finds the texts in the source code. It only reads the code and does not run it |
| `shl-gui` | Opens a GTK 4 window that translates the texts and shows the progress |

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
