# SHL — Self-Healing Localization

> **Your app speaks English. Your users don't.**
> Add a new menu item. SHL translates it automatically.
> No `xgettext`. No `.po` files. No `msgfmt`. No manual work.

[![PyPI](https://img.shields.io/pypi/v/self-healing-localization)](https://pypi.org/project/self-healing-localization/)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Status: Beta](https://img.shields.io/badge/Status-Beta-yellow)
[![Downloads](https://static.pepy.tech/badge/self-healing-localization)](https://pepy.tech/project/self-healing-localization)

[![SHL library in action](https://img.youtube.com/vi/Tehwo6AOTPc/0.jpg)](https://www.youtube.com/watch?v=Tehwo6AOTPc)

---

## What SHL does

You write the texts of your application in one language. When a user needs
another language, SHL finds the texts that are missing, translates them and saves
them to a JSON file.

**Missing key → translate → save → reuse.**

- **Automatic** — missing language files and keys are created on first use.
- **Users can add their own language** — a program can let its user translate it into a
  language that it does not have, with the services that the user has chosen.
- **You stay in control** — translations are plain JSON files. SHL never
  overwrites the texts you edit.
- **Resilient** — if one translation service fails, the next one takes over.
- **Works offline** — with LibreTranslate, or a language model in Ollama, llama.cpp or another
  [local engine](docs/en/guides/configuration.md#local-engines) on your own computer.
- **No dependencies** — the library needs only Python.

---

## Installation

SHL needs Python 3.10 or newer.

### With pip

```bash
python3 -m venv venv
source venv/bin/activate
pip install self-healing-localization
```

### From the PPA

For Ubuntu 24.04 or newer and Linux Mint 22 or newer. The SHL Policy Editor is in the same PPA.

```bash
sudo add-apt-repository ppa:lahtis/shl-policy-editor
sudo apt update
sudo apt install python3-shl
```

### From a Debian package

For Linux Mint, Ubuntu and Debian with Python 3.10 or newer, such as Linux Mint 21 or newer.

Download the file `python3-shl_<version>_all.deb` from the
[releases on Codeberg](https://codeberg.org/lahtis/Self_Healing_Localization/releases), and install it
in the folder where you saved it:

```bash
sudo apt install ./python3-shl_*_all.deb
```

This package is not updated by itself, as the one from the PPA is.

The PPA and the Debian package install SHL for the whole system, with the commands `shl`,
`shl-extract` and `shl-gui` and their manual pages. A virtual environment sees them only if it was
made with `--system-site-packages`.

---

## Basic usage

### 1. Use `ui_text()` for the texts of your application

Save this as `app.py`:

```python
from shl.engine import LocalizationEngine

engine = LocalizationEngine(
    base_lang="eng",
    lang_code="fin",
    config={"m_translation_enabled": True},
)

print(engine.ui_text("greeting", "Hello!"))
print(engine.ui_text("settings", "Settings"))
```

- `base_lang` is the language of the texts in your code. It can be any language, and nothing
  is translated without it.
- `lang_code` is the language the user sees. If you leave it out, SHL uses
  the [saved setting](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/configuration.md#language-and-translation-settings),
  or the language of the system if there is none.
- `m_translation_enabled` turns on machine translation. It is off by default.
- `ui_text(key, default)` returns the text of the key in the user's language.

Run it once:

```bash
python app.py
```

It prints the texts in English and a warning, because no translation service is
enabled yet.
The first run creates the settings files in `~/.config/shl`.

### 2. Enable a translation service

Open `~/.config/shl/shl-policy-config.json` and change `"enabled"` to `true` for
the service you want. You can also do this with the
[SHL Policy Editor](#shl-policy-editor). Two easy ones to start with:

| Service | What it needs |
|---|---|
| `MyMemory` | Your email address in `~/.config/shl/.env`: `MYMEMORY_EMAIL=your@email.com` |
| `Local` | [LibreTranslate](https://github.com/LibreTranslate/LibreTranslate) running on your own computer at `http://localhost:5000`. No key |

### 3. Run it again

```text
Hei!
Asetukset
```

SHL saved the translations to `locales/fin.json`:

```json
{
    "greeting": "Hei!",
    "settings": "Asetukset"
}
```

From now on the texts are read from the file, without calling the service. When you
add a new `ui_text()` to your code, SHL translates only the new text. If a
translation is not good, edit the file.

### Changing the language

```python
engine.set_language("swe")
print(engine.ui_text("greeting", "Hello!"))
```

---

## More ways to use SHL

The guides in [docs/en](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/) tell more:

| I want to | Guide |
|---|---|
| Read everything in one place | [SHL Guide](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md) |
| Choose a translation service | [Which provider should I use?](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md#which-provider-should-i-use) |
| Translate a text directly, without language files | [Direct translation](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#direct-translation) |
| Localize AI prompts | [Prompt templates](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md#prompt-templates) |
| Use another script or region, such as `zh-Hant` | [Language codes](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md#language-codes) |
| Show a language that is written from right to left | [Writing direction](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#writing-direction) |
| Write dates and times as in the language of the user, or get its letters and quotation marks | [Letters, dates and other language data](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#letters-dates-and-other-language-data) |
| Choose between "1 file" and "2 files" in every language | [Plural forms](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#plural-forms) |
| Get newer language data, or the historical languages | [Language data](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/configuration.md#language-data) |
| Move from gettext | [Coming from gettext?](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md#coming-from-gettext) |
| Set API keys and server addresses | [Configuration](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/configuration.md) |
| Translate the texts before they are needed | [Preloading](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#texts-translated-before-they-are-needed) |
| Translate a whole program from the command line | [shl translate](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/command_line.md#shl-translate) |
| Store and search translations in a memory | [Translation memory](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/usage.md#translation-memory) |
| Find wrong translations with a language model, and correct them | [Audit](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/command_line.md#shl-audit) |
| Check in continuous integration that no text is missing | [Command line](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/command_line.md) |
| Look up a class or a function | [API reference](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/reference/api.md) |
| Solve a problem | [Troubleshooting](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/guide.md#troubleshooting) |

---

## The ecosystem

SHL is more than one library. It is a small ecosystem of optional tools
that share the same core.

| Component | What it does | Needs | Link |
|---|---|---|---|
| **`shl`** | The library itself | Python 3.10+ | [Codeberg](https://codeberg.org/lahtis/Self_Healing_Localization) |
| **`shl-gui`** | GTK4 window that translates the texts and shows the progress | GTK4 (optional) | [Codeberg](https://codeberg.org/lahtis/Self_Healing_Localization) |
| **SHL Policy Editor** | Full GTK4 visual editor for provider policy | GTK4 | [Codeberg](https://codeberg.org/lahtis/shl_policy_editor) |
| **Digital Guestbook** | Demo application: a multilingual guestbook for hotels | Flet | [Codeberg](https://codeberg.org/lahtis/Digital-Guestbook) |

You only need `shl`. The rest are optional.

---

## Limitations

* SHL does not translate user-generated content. If your users write messages, comments, or reviews, those stay in the language they were written in. SHL is a localization library, not a content translation service.
* SHL does not modify user data or configuration files. It only operates on the application's own localization layer.
* Machine translation quality depends on the provider. Review translations before shipping.
* Some providers require paid subscriptions or API keys.
* SHL is in beta. APIs may change before 1.0.

## Filesystem behavior

Creating a `LocalizationEngine` has filesystem side effects. It creates the
configured UI and prompt directories when they do not exist. The UI and prompt
localizers also create the active language JSON files when needed (and may
migrate a legacy language file). These paths are relative to the current
working directory unless you provide another path.

The localizers register an exit handler that saves pending changes when the
Python process shuts down. To save earlier, call `save()` or `close()` on
`engine.ui_localizer` or `engine.template_localizer`. If your application
should not write to its working directory, pass explicit writable paths or
arrange localization files in a location your application can write to.

---

## SHL Policy Editor

[SHL Policy Editor](https://codeberg.org/lahtis/shl_policy_editor) is a separate
GTK4 program for Linux. With it you choose the translation services, the language models
and their order without editing JSON by hand. SHL does not need it.

![SHL Policy Editor showing the Translation view](https://codeberg.org/lahtis/Self_Healing_Localization/raw/branch/main/docs/img/ui-policy-editor.png)

### Install the editor

The editor is available only as a Debian package, `shl-policy-editor`, or from the PPA. It is not on
PyPI, so `pip` cannot install it, and it does not come with SHL.

From the PPA, on Ubuntu 24.04 or newer and Linux Mint 22 or newer:

```bash
sudo add-apt-repository ppa:lahtis/shl-policy-editor
sudo apt update
sudo apt install shl-policy-editor
```

On other systems, [install it from the source code](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/policy_editor.md#from-the-source-code).

### Use the editor

1. Start **SHL Policy Editor** from the menu, or run `shl-policy-editor`. The first
   time it opens `~/.config/shl/shl-policy-config.json`, the file that SHL reads.
2. Click a service in the list and turn on **Enabled**.
3. Drag the services into the order in which SHL tries them.
4. Save with **Ctrl+S**. SHL uses the new settings without a restart.

The [Policy Editor guide](https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/guides/policy_editor.md) tells about language models,
the audit, the glossary, usage statistics, language detection, the settings of SHL, server addresses, the
translation memory and projects.

---

## Links

- Canonical repository (Codeberg): https://codeberg.org/lahtis/Self_Healing_Localization
- GitHub mirror: https://github.com/lahtis/Self-Healing-Localization
- Documentation: https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/
- Ohjeet suomeksi: https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/fi/README.md
- Roadmap: https://codeberg.org/lahtis/Self_Healing_Localization/src/branch/main/docs/en/development/roadmap.md
- Demo video: https://www.youtube.com/watch?v=t5veRZtt3dU

---

## Contributing

Contributions are welcome.  
This project aims to become a new standard for open‑source localization — simple, automatic, and self‑maintaining.

---

## License

MIT License — free for personal and commercial use.

---

## Vision

Localization should never be a burden.

With SHL, any project can become multilingual — automatically, reliably, and without manual maintenance.

> **No more missing translations. No more incomplete language packs. Localization that heals itself.**


#localization • #i18n • #l10n • #self-healing • #translation • #multilingual #json • #python • #developer-tools • #automation • #templates • #cli #ai-assisted • #language-files • #internationalization • #localization-engine
