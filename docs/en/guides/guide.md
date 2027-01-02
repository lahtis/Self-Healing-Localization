# SHL Guide

This is the full guide for Self-Healing Localization (SHL).
For a quick overview, see the [README](../README.md).

---

## Table of contents

1. [Installation](#installation)
2. [Configuration](#configuration)
3. [Basic usage](#basic-usage)
4. [Adding a new string](#adding-a-new-string)
5. [You stay in control](#you-stay-in-control)
6. [Language codes](#language-codes)
7. [Which provider should I use?](#which-provider-should-i-use)
8. [How it works](#how-it-works)
9. [Supported providers](#supported-providers)
10. [Coming from gettext?](#coming-from-gettext)
11. [Limitations](#limitations)
12. [Troubleshooting](#troubleshooting)

---

## Installation

```bash
pip install self-healing-localization
```

### Virtual environment (recommended)

```bash
python3 -m venv venv
source venv/bin/activate
pip install self-healing-localization
```

## Configuration

### Environment variables (.env)

Put the API keys in `~/.config/shl/.env`. If that file does not exist, SHL reads
the `.env` file in your project root:

```ini
# Free tier — good for small projects
MYMEMORY_EMAIL=your@email.com

# Or: best quality (a free plan has a quota)
# DEEPL_API_KEY=your-api-key

# Or: self-hosted LibreTranslate at http://localhost:5000, no key needed.
# Enable the "Local" provider in ~/.config/shl/shl-policy-config.json.
# The address is providers.local.url in ~/.config/shl/shl-config.json.

# Language detection (optional)
# DETECTLANGUAGE_API_KEY=your-api-key
```

A key is not enough on its own: **every provider is disabled in a new
installation**, also Local. Enable the ones you want in
`shl-policy-config.json`, see below. Without an enabled provider SHL works, but
missing texts are not translated.

Local needs no API key when the service runs on your own computer. LibreTranslate
uses `https://libretranslate.com` by default, which requires `LIBRETRANSLATE_API_KEY`.
Without the key SHL skips it.

### config.conf

Create a config.conf in the folder where you start the application:

```ini
[SETTINGS]
language = fin
base_lang = eng
m_translation_enabled = true
```

The same settings for all your projects can be under `general` in
`~/.config/shl/shl-config.json`. The settings of the project come first, and a saved
language always comes before the language of the system. See
[Configuration](configuration.md#language-and-translation-settings).

> The library generates shl-config.json and shl-policy-config.json
> automatically in ~/.config/shl.

### shl-policy-config.json (provider policy)

For fine-grained control over providers, use shl-policy-config.json:

```json
{
  "providers": {
    "MyMemory": {
      "enabled": true,
      "priority": 8,
      "requires_env": ["MYMEMORY_EMAIL"]
    },
    "Local": {
      "enabled": true,
      "priority": 1,
      "requires_env": []
    }
  }
}
```

> Tip: Use the [SHL Policy Editor](policy_editor.md)
> to edit this file visually.

## Basic usage

### UI localization

```python
from shl.engine import LocalizationEngine

engine = LocalizationEngine(base_lang="eng", lang_code="fin")
title = engine.ui_text("welcome_msg", "Welcome to the App!")
print(title)  # "Tervetuloa sovellukseen!" (if translation exists)
```

### Filesystem behavior

Creating a `LocalizationEngine` reads SHL configuration and creates the
configured UI and prompt directories if they do not exist. Its localizers
create the active language JSON files when needed, and may migrate legacy
language files. By default, these paths are relative to the process working
directory.

The localizers register an `atexit` handler to save pending changes when the
Python process exits. To save earlier, call `save()` or `close()` on
`engine.ui_localizer` or `engine.template_localizer`. Make sure the configured
localization paths are writable, or pass explicit paths to `ui_folder` and
`template_folder`.

### How SHL interprets base_lang and lang_code

- base_lang — the language your source code is written in.
  SHL uses it to know which JSON file is the authoritative source,
  and which language to translate from.
- lang_code — the language the user wants to see.
  SHL uses it to decide which JSON file to read and write.
- Example:
- base_lang="eng" → source strings are English.
- lang_code="fin" → user wants Finnish UI.

The texts in your code can be in any language, such as Finnish (`base_lang="fin"`) or
Chinese (`base_lang="zho"`). SHL does not guess it. Give `base_lang` in the code or in the
config.conf of the program. Without it nothing is translated: the program shows its own
texts and the saved translations, and SHL writes an error to the log.

### Enable machine translation

Machine translation is disabled by default. Enable it when you want
missing texts to be translated automatically:

```python
config = {"m_translation_enabled": True}
engine = LocalizationEngine(base_lang="eng", lang_code="fin", config=config)

text = engine.ui_text("new_key", "Hello World!")
# → "Hei maailma!" (automatically translated to Finnish)
```

### Prompt templates

SHL handles localized AI prompt templates the same way as UI text:

```python
prompt = engine.template("summarize_task", "Please summarize the following text:")
```

If the template file for the current language does not exist, it is
created automatically using the base language as the source.

### Dynamic language switching

Switch languages at runtime without restarting the application:

```python
engine = LocalizationEngine(
    base_lang="eng",
    lang_code="eng",
    config={"m_translation_enabled": True},
)

# Switch to Finnish
engine.set_language("fin")
print(engine.ui_text("greeting", "Hello!"))  # "Hei!" (machine-translated)

# Switch to Swedish
engine.set_language("swe")
print(engine.ui_text("greeting", "Hello!"))  # "Hej!" (machine-translated)
```

### Region subtag support

```python
# UI texts: another script has its own file, a region does not
engine = LocalizationEngine(base_lang="eng", lang_code="zh-Hans")  # → zho.json
engine = LocalizationEngine(base_lang="eng", lang_code="zh-Hant")  # → zho-Hant.json
engine = LocalizationEngine(base_lang="eng", lang_code="pt-BR")    # → por.json
engine = LocalizationEngine(base_lang="eng", lang_code="pt-PT")    # → por.json

# Give the script for traditional Chinese: "zh-Hant-TW", not "zh-TW".
```

### Direct translation (smart routing)

```python
from shl.engine.translation import translate_text

# Automatically chooses the best provider
result = translate_text("Hello World", target_lang="fin", source_lang="eng")
print(result)  # "Hei maailma"
```

## Adding a new string

Before:

```python
menu = Gtk.Menu()
menu.append(ui_text("File", "File"))
menu.append(ui_text("Edit", "Edit"))
```

You add a new item:

```python
menu.append(ui_text("Settings", "Settings"))   # ← new key
```

Next time the app starts:

```json
{
  "File": "Tiedosto",
  "Edit": "Muokkaa",
  "Settings": "Asetukset"   // ← translated automatically
}
```

No xgettext. No .po file. No msgfmt. No manual translation.

## You stay in control

Machine translation is a starting point, not the final word.
Once a translation is saved to `locales/<lang>.json`, you can edit it
by hand. SHL will not overwrite your edits — it only fills in what's
missing. You can edit the file while the program is running: the edits are
kept, and the program takes them into use when it next saves a text or looks
for a missing one.

Several programs can use the same language files at the same time. Each of
them adds its own texts and keeps the texts of the others. On Windows the
file is not locked, so texts that two programs save at the very same moment
can still be lost.

If you want to translate everything manually, just disable
m_translation_enabled in your config:

```python
config = {"m_translation_enabled": False}
engine = LocalizationEngine(base_lang="eng", lang_code="fin", config=config)
# Missing keys are created with the default value, but not translated.
```

## Language codes

SHL accepts ISO 639-1, ISO 639-3, and BCP-47 language codes.
Internally, files use the canonical ISO 639-3 form:

| Input | File |
| --- | --- |
| fin, fi, fi-FI | fin.json |
| fra, fr, fr-FR | fra.json |
| pt-BR, pt-PT | por.json |
| zh, zh-CN, zh-TW | zho.json |
| zh-Hant, zh-Hant-TW | zho-Hant.json |

The codes come from [GLFM](https://github.com/lahtis/GLFM), whose data comes with SHL. You can also use newer
data, or the one with the historical languages. See [Language data](configuration.md#language-data).
`shl languages` [finds the code](command_line.md#shl-languages) of a language.

`engine.get_direction()` tells whether the language is written from left to right or from right to left.
See [Writing direction](usage.md#writing-direction). The letters, dates and other data of a language are in
[Letters, dates and other language data](usage.md#letters-dates-and-other-language-data).

## Which provider should I use?

| Situation | Recommended |
| --- | --- |
| Offline / no API key | Local |
| Free tier, quick start | MyMemory |
| Best quality | DeepL |
| Self-hosted | Local |
| Enterprise | Microsoft Translator / Google |

Local is a LibreTranslate service that runs on your own computer, by default at
http://localhost:5000. It is free, needs no API key and works offline.

## How it works

```text
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  Your app       │────▶│  LocalizationEngine │───▶│  Provider router │
│  ui_text(...)   │     │  (fallback chain)  │     │  (10 providers)  │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                                                          │
                                                          ▼
                                                 ┌─────────────────┐
                                                 │ locales/fra.json │
                                                 └─────────────────┘
```

1. Your app calls ui_text("key", "Default text").
2. If the key exists in `locales/<lang>.json`, it is returned immediately.
3. If not, SHL asks the provider router for a translation.
4. The router tries providers in priority order (configurable).
5. The result is saved to `locales/<lang>.json` and returned.

### Eager translation, not lazy

Most localization libraries translate lazily: when the user opens a
menu, the string is translated on demand — and the UI lags.

SHL translates eagerly: preload() scans your source code,
translates all missing keys at startup, and saves them to JSON.
When the user opens a menu, the translation is already on disk.

No lazy loading. No UI lag. Translations are ready before the user
needs them.

## Supported providers

### Tested and operational

| Provider | Free tier | API key | Notes |
| --- | --- | --- | --- |
| MyMemory | ✅ | email | Rate-limited, good for small projects |
| DeepL | ✅ | ✅ | Best quality. The free plans have a [quota](configuration.md#limits-of-deepl), and the paid ones have more |
| Local | ✅ | optional | LibreTranslate on your own computer |
| LibreTranslate | ❌ | ✅ | Uses libretranslate.com, which requires a key. Tested only on a local server |
| LibreTranslate Community | ✅ | optional | Tested on a local server. Give the servers in `~/.config/shl/libretranslate_endpoints.json`. The file is empty at first |
| DetectLanguage | ✅ | ✅ | Language detection only |

[Testing](../development/testing.md) tells what was checked with each provider.

### Implemented, not yet fully tested

| Provider | Notes |
| --- | --- |
| Google Translate | Requires API key |
| Microsoft Translator | Requires API key |
| Papago | Korean-focused, requires Naver keys |
| Yandex | Russian-focused, requires API key |

> Developer note: SHL is a zero-budget project. Providers are
> implemented first, tested as resources allow. If you can test a
> provider, please open an issue with your results.

### Translation memory

SHL can also keep the translations in a private space at MyMemory.dev. It is optional
and off by default. See [Usage](usage.md#translation-memory).

> `MYMEMORY_EMAIL` is for MyMemory, the translation service. `MYMEMORY_DEV_API_KEY` is
> for MyMemory.dev, the memory. They are two separate services.

## Coming from gettext?

If your code already uses gettext-style calls:

```python
from gettext import gettext as _, ngettext

label = _("Welcome")
count = ngettext("%d message", "%d messages", n)
```

SHL's scanner will pick up "Welcome" and both forms of the plural. It also reads the
contexts of `pgettext`. See
[Plural forms and contexts](command_line.md#plural-forms-and-contexts). You can:

- Keep using gettext for runtime translation, and use SHL only to
  generate JSON files from your existing code.
- Migrate gradually: replace _() with L() one file at a time.
- Run both side by side — gettext for legacy code, SHL for new code.

SHL does not read or write .po / .mo files. If you need full
gettext interoperability (round-trip between JSON and .po), that is
not built in — but the scanner can read gettext-style calls, so SHL
can coexist with an existing gettext setup.

## Limitations

- SHL does not translate user-generated content. If your users
  write messages, comments, or reviews, those stay in the language
  they were written in. SHL is a localization library, not a content
  translation service.
- SHL does not modify user data or configuration files. It only
  operates on the application's own localization layer.
- SHL removes HTML that a service adds to a text, but it does not check what the
  translation says. A public service can return a wrong text or a web address.
- Machine translation quality depends on the provider. Review
  translations before shipping.
- Some providers require paid subscriptions or API keys.
- SHL is in beta. APIs may change before 1.0.

## Troubleshooting

### "My translations don't appear"

- Check that m_translation_enabled is True.
- Check that a provider is enabled in shl-policy-config.json.
- Check error.log for provider errors.
- Verify the JSON file exists: `locales/<lang>.json`.

### "The JSON file is empty"

SHL does not save a text that could not be translated. It tries again on the next
run. If the file stays empty:

- Check that a provider is enabled in shl-policy-config.json.
- Check that SHL finds the texts: shl-extract list .
- Check that the provider returned a translation.

### "Wrong language in the UI"

- Check lang_code in your config.
- Check that `locales/<lang>.json` exists and contains the right keys.
- If the language is not supported, SHL falls back to base_lang.

### "Translation failed for key X"

This is logged when a provider returns an error. The default value is
shown, but the key is not saved, so the next run will try again.

## See also

- [README](../../../README.md) — quick overview
- [Configuration](configuration.md) — all settings files
- [Usage](usage.md) — more features
- [Command line](command_line.md) — shl translate, shl sync, shl audit and shl-extract
- [API reference](../reference/api.md)
- [Policy Editor](policy_editor.md) — visual config editor
- Digital Guestbook — demo application
- [Codeberg repository](https://codeberg.org/lahtis/Self_Healing_Localization)
