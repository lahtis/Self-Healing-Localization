# API reference

The public classes and functions of SHL. The docstrings in the code tell more about each
one. `shl/__init__.py` lists what can be imported directly from `shl`.

- [LocalizationEngine](#localizationengine)
- [PreloadEvent](#preloadevent)
- [Localizer and TemplateLocalizer](#localizer-and-templatelocalizer)
- [Translation functions](#translation-functions)
- [TranslationRequest](#translationrequest)
- [TranslationResult](#translationresult)
- [Exceptions](#exceptions)
- [Language detection](#language-detection)
- [LanguageValidator](#languagevalidator)
- [MemoryManager](#memorymanager)
- [Settings](#settings)
- [Logging](#logging)

## LocalizationEngine

```python
from shl.engine import LocalizationEngine
```

| Parameter | Description | Default |
| --- | --- | --- |
| `lang_code` | Language of the user | The saved setting, then the language of the system |
| `base_lang` | Language of the texts in the code | The saved setting, then `en` |
| `ui_folder` | Folder of the language files | `locales` |
| `template_folder` | Folder of the prompt templates | `prompts` |
| `config` | Settings as a dictionary: `language`, `base_lang`, `m_translation_enabled`, `fallback_to_base` | The [saved settings](../guides/configuration.md#language-and-translation-settings) |
| `glfm_path` | Another GLFM database file | The one that comes with SHL |

| Method | Description |
| --- | --- |
| `ui_text(key, default_value="")` | Returns the text of the key. Translates and saves a missing one |
| `template(key, default="", **kwargs)` | Returns a prompt template and fills in the values |
| `set_language(lang_code)` | Changes the active language |
| `sync()` | Adds the missing texts of the base language to the active language |
| `preload(include_translation=True, source_path=None)` | Generator that translates the texts beforehand and gives [PreloadEvent](#preloadevent) objects |
| `ensure_language(lang_code)` | Creates the files of a language |
| `ensure_ui_key(key, default="")` | The same as `ui_text()` |
| `ensure_template_key(key, default="")` | Creates a missing prompt template |
| `reload_glfm()` | Reads the same GLFM file again. Keeps the data in use if the file cannot be read |
| `get_stats()` | Returns the languages, the number of texts and the settings in use |

The attributes `ui_localizer` and `template_localizer` are the objects that handle the
files.

## PreloadEvent

| Attribute | Description |
| --- | --- |
| `kind` | `scan`, `glfm`, `language`, `translate` or `ready` |
| `message` | Text for the user |
| `done`, `total`, `phase_fraction` | Progress of the phase. `phase_fraction` is from 0.0 to 1.0 |
| `translated`, `missing`, `key_fraction` | Progress of the texts |
| `current_key` | The key that is being translated |

## Localizer and TemplateLocalizer

They read and write the files of one language and do not translate. The engine creates
them, so you seldom need to.

| Method | Description |
| --- | --- |
| `save()` | Saves the changes now. Otherwise they are saved when the program ends |
| `close()` | Saves the changes and stops using the file |
| `has_key(key)`, `keys()`, `values()`, `items()` | The texts of the active language |
| `Localizer.set_text(key, value)` | Changes a text |
| `TemplateLocalizer.set_template(key, value)` | Changes a template |

## Translation functions

```python
from shl.engine.translation import (
    get_best_provider,
    get_provider_priority,
    translate_text,
    translate_text_with_metadata,
)
```

| Function | Description |
| --- | --- |
| `translate_text(text, target_lang, source_lang="en")` | Returns the translation, or `None` if it did not succeed |
| `translate_text_with_metadata(text, target_lang, source_lang="en")` | Returns a [TranslationResult](#translationresult), or raises an [exception](#exceptions) |
| `get_provider_priority(target_lang, source_lang="en")` | The services that can translate the language pair, in order |
| `get_best_provider(target_lang, source_lang="en")` | The first of them |
| `clear_unavailable_cache()` | Forgets which services were found to be unavailable |
| `get_usage_stats()` | The use and the limits of each service. See [Usage limits](../guides/configuration.md#usage-limits) |
| `get_account_usage()` | How much of the quota of the key has been used according to DeepL |
| `set_usage_limit(service, period, amount)` | Sets how many characters a service may translate in a `day`, a `month`, in `total` or in one `text`. `None` removes the limit |
| `reset_usage(service=None)` | Starts the count of one service, or of all, from zero |

Both translation functions also take these:

| Parameter | Description | Default |
| --- | --- | --- |
| `use_cache` | Use the saved translations | `True` |
| `total_timeout` | Seconds for all the services together | `30.0` |
| `max_retries`, `retry_delay` | Replace the values of the policy | The policy |
| `placeholder_pattern` | Regular expression for placeholders of your own | `None` |
| `request` | A [TranslationRequest](#translationrequest) | `None` |
| `deepl_key`, `google_api_key` and other keys | Replace the keys of `.env` | `.env` |

## TranslationRequest

Gives more information about a text. A service ignores what it does not support.

```python
from shl.engine.translation import TranslationRequest, translate_text_with_metadata

request = TranslationRequest(
    text="How are you?",
    source_lang="en",
    target_lang="de",
    formality="formal",
)
result = translate_text_with_metadata(
    request.text,
    target_lang=request.target_lang,
    source_lang=request.source_lang,
    request=request,
)
```

| Field | Description |
| --- | --- |
| `formality` | `formal` or `informal` |
| `honorific` | Polite style of Papago |
| `glossary`, `glossary_id` | Terms and their translations, or a glossary saved in DeepL |
| `style_id` | Style rules saved in DeepL |
| `context_type`, `domain`, `style` | Where the text is used, for example `button` |
| `html_format` | The text is HTML. SHL also notices this by itself |
| `placeholder_pattern` | Regular expression for placeholders of your own |
| `key`, `screen`, `component`, `source_id`, `metadata` | Your own information. It is not sent to the service |

## TranslationResult

| Field | Description |
| --- | --- |
| `translated_text` | The translation |
| `source` | Where it came from, such as `deepl` |
| `confidence` | How certain the service is, if it tells |
| `raw_response` | The answer of the service |
| `request_metadata` | The request |

## Exceptions

All of them are subclasses of `TranslationError` and are in `shl.engine.translation`.

| Exception | When |
| --- | --- |
| `LanguageNotSupportedError` | No enabled service supports the language pair |
| `ServiceUnavailableError` | The services did not answer |
| `RateLimitExceededError` | The quota of a service, or its [limit in SHL](../guides/configuration.md#usage-limits), is used up |
| `ProviderAccessError` | The key is missing or wrong |
| `InvalidRequestError` | The request is not valid |

## Language detection

```python
from shl.engine.language_detection.detection_router import detect_language

for result in detect_language("Hyvää huomenta"):
    print(result)
```

Set `detection_enabled` to `true` for at least one service in the policy.
`detect_language()` raises `RuntimeError` if none is on.

## LanguageValidator

```python
from shl import LanguageValidator
```

Reads the GLFM database. The language can be given as an ISO 639-1, ISO 639-3 or BCP 47
code.

| Method | Description |
| --- | --- |
| `is_valid(lang_code)` | Whether GLFM knows the language |
| `get_name(lang_code)` | Name of the language |
| `get_bcp47(lang_code)` | BCP 47 tag |
| `get_default_script(lang_code)`, `get_written_scripts(lang_code)` | Scripts |
| `get_region(lang_code)`, `get_family(lang_code)` | Region and language family |
| `get_nearest_languages(lang_code)` | The nearest languages with the same group and script |
| `get_fallback_chain(lang_code)` | Languages in the order in which they can stand in |
| `get_language_info(lang_code)` | Everything that GLFM knows |

## MemoryManager

```python
from shl.engine.translation.memory.memory_manager import MemoryManager
```

The optional translation memory in MyMemory.dev. See
[Usage](../guides/usage.md#translation-memory).

| Method | Description |
| --- | --- |
| `find_translations(query, source_lang=None, target_lang=None, limit=20)` | Finds translations by words or by meaning |
| `search_translation(source_text, source_lang, target_lang)` | Returns the translation of exactly this text |
| `store_translation(source_text, translated_text, source_lang, target_lang)` | Stores a translation |
| `delete_translation(source_text, source_lang, target_lang)` | Deletes a translation. It cannot be undone on a free plan |

## Settings

```python
from shl.config import ConfigManager, get_config_value

print(get_config_value("providers.local.url"))
```

`get_config_value(key, default=None)` reads `shl-config.json`. `ConfigManager` reads
`shl-policy-config.json`:

| Method | Description |
| --- | --- |
| `get_enabled_providers()` | Services that are on |
| `get_available_providers()` | Services that are on and have their keys, in order |
| `get_provider(name)` | Settings of a service |
| `validate_config()` | Warnings about the settings |
| `on_reload(callback)` | Calls the function when the file has changed |
| `close()` | Stops watching the file |

## Logging

```python
import shl

shl.setup_logging("DEBUG")
```

`setup_logging()` shows the messages in the terminal and writes the warnings and errors to
`error.log`. `shl.set_level()` changes the level later. SHL does not write the API keys to
the log.
