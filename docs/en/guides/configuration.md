# Configuration

## Language and translation settings

SHL reads these settings from two files:

| File | For |
|------|-----|
| `config.conf` in the folder where the application is started | One project |
| `~/.config/shl/shl-config.json` | All projects of the user |

In `config.conf`:

```ini
[SETTINGS]
language = fi                    # Language of the user interface
base_lang = en                   # Language of the texts in the source code
m_translation_enabled = true     # Machine translation
fallback_to_base = true          # Show the base language when a text is missing
```

In `shl-config.json`, add a `general` section next to the other sections:

```json
{
    "general": {
        "language": "fi",
        "base_lang": "en",
        "m_translation_enabled": true,
        "fallback_to_base": true
    }
}
```

| Setting | Description | Default |
|--------|-------------|-------------|
| language | Language of the user interface | The language of the system |
| base_lang | Language of the texts in the source code | en |
| m_translation_enabled | Translate missing texts by machine | false |
| fallback_to_base | Show the base language when a text is missing | true |

Each setting is taken from the first place that has it:

1. A value given in the code, such as `lang_code` or `config`
2. `config.conf` of the project
3. `general` in `~/.config/shl/shl-config.json`
4. Only for the language: the environment variables `SHL_LANGUAGE` and then `LANG`
5. The default

A saved language always comes before the language of the system. The settings are read
when `LocalizationEngine` is created.

### Why there is no config.toml

SHL does not read `config.toml`. This is a deliberate choice:

- **Two files are enough.** `config.conf` has the settings of a project and
  `shl-config.json` those of the user. A third place for the same settings would make
  it harder to see where a value comes from.
- **Python 3.10 would no longer be supported.** Python can read TOML without other
  packages only from version 3.11 on (`tomllib`), and SHL has no dependencies. Support
  for `config.toml` would raise the oldest supported version from 3.10 to 3.11.
- **The name is common.** Many applications have a `config.toml` of their own for other
  settings.

---

## Environment Variables (.env)
The file is `~/.config/shl/.env`.

```ini
MYMEMORY_EMAIL=your@email.com
LIBRETRANSLATE_API_KEY=your-api-key
DEEPL_API_KEY=your-api-key
GOOGLE_API_KEY=your-api-key
```

| Variable                 | Description                       | Example           |
| ------------------------ | --------------------------------- | ----------------- |
| `DEEPL_API_KEY`          | DeepL API key                     | `your-deepl-key`  |
| `GOOGLE_API_KEY`         | Google Cloud API key              | `your-google-key` |
| `LIBRETRANSLATE_API_KEY` | LibreTranslate API key, required by libretranslate.com | `your-lt-key`     |

The address of a LibreTranslate service is set in `shl-config.json`, not in an
environment variable: `providers.local.url` for the Local provider and
`providers.libretranslate.url` for LibreTranslate. In a new installation Local
uses `http://localhost:5000`, a LibreTranslate on your own computer that needs no
API key. LibreTranslate uses `https://libretranslate.com`, which requires a key.
SHL skips LibreTranslate without `LIBRETRANSLATE_API_KEY`. If your own server needs no
key, use Local, or remove the name from `requires_env` in `shl-policy-config.json`.

The servers of LibreTranslate Community are in
`~/.config/shl/libretranslate_endpoints.json`. SHL has no servers of its own, so
the list is empty until you add one:

```json
{
    "endpoints": ["https://libretranslate.example"]
}
```

SHL uses the providers that are enabled in `~/.config/shl/shl-policy-config.json`,
in the order of their `priority`. In a new installation every provider is
disabled.

---

## Translation Services
Enable a service in `~/.config/shl/shl-policy-config.json` before use, and turn on `m_translation_enabled`. The services with an API key also need it in the `.env` file. [Testing](../development/testing.md) tells which services have been tested.

| Service | Role | Limits | Notes |
|---------|------|--------|-------|
| **MyMemory** | Free provider | 1,000 chars/day (30,000 with email) | Translation memory with machine-translation fallback |
| **LibreTranslate** | Public or self-hosted provider | libretranslate.com requires an API key | Open-source machine-translation service |
| **DeepL** | Premium provider (optional) | API key required | Highest quality, supports formality & glossary |
| **Google Cloud Translation** | Premium provider (optional) | API key required | Supports HTML formatting, automatic failover |

---
