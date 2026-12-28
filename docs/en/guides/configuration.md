# Configuration

## config.conf

```ini
[SETTINGS]
language = fi                    # Active UI target language
base_lang = en                   # Developer-defined source code language
m_translation_enabled = false    # Enable Machine translation (default: false)
fallback_to_base = true          # Fall back to base language when key is missing
glfm_lite = true                 # Use GLFM Lite (true) or Full (false)
```

If lang_code is not explicitly provided when initializing the engine, SHL automatically reads the configuration from config.conf. Values defined in config.conf take precedence over environment variables.


| Key | Description | Default |
|--------|-------------|-------------|
| language | Active UI language | en (or auto-detected) |
| base_lang | Developer-defined source code language | en | 
| m_translation_enabled | Enable automatic machine translation | false | 
| fallback_to_base | Fall back to base language when a key is missing | true |
| glfm_lite | Use GLFM Lite (true) or Full (false) | true | 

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

Only API keys are fetched from environment variables:
- Language settings (language, base_lang) are read exclusively from config.conf
- Environment variables are used only for API keys

SHL uses the providers that are enabled in `~/.config/shl/shl-policy-config.json`,
in the order of their `priority`. In a new installation every provider is
disabled.

---

## Language Detection Priority
When lang_code is not provided directly to LocalizationEngine, the target language is resolved using the following priority order:

1. config.conf → [SETTINGS] language
2. SHL_LANGUAGE environment variable
3. LANG environment variable
4. Default fallback: "en"

Note: Providing an explicit lang_code argument during initialization always takes the highest priority and bypasses this detection chain completely.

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
