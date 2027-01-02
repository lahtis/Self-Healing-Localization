# API reference

The public classes and functions of SHL. This page is made from the docstrings of the
code with `tools/api_reference.py`, so change the docstrings and not this page.

- [LocalizationEngine](#localizationengine)
- [PreloadEvent](#preloadevent)
- [Localizer and TemplateLocalizer](#localizer-and-templatelocalizer)
- [Translation functions](#translation-functions)
- [Use and limits of the services](#use-and-limits-of-the-services)
- [Glossary](#glossary)
- [Audit](#audit)
- [TranslationRequest](#translationrequest)
- [TranslationResult](#translationresult)
- [Exceptions](#exceptions)
- [Services](#services)
- [TranslationCache](#translationcache)
- [Language detection](#language-detection)
- [LanguageValidator](#languagevalidator)
- [Language tags](#language-tags)
- [MemoryManager](#memorymanager)
- [Settings](#settings)
- [Logging](#logging)
- [Preloaders](#preloaders)

## LocalizationEngine

```python
from shl.engine import LocalizationEngine
```

See [Usage](../guides/usage.md) and [Settings](../guides/configuration.md#language-and-translation-settings).

Returns the texts of the user interface in the language of the user.

A missing text is translated and saved, when machine translation is on.

| Parameter | Description | Default |
| --- | --- | --- |
| `lang_code` | Language of the user. By default the saved setting, and then the language of the system. | `None` |
| `base_lang` | Language of the texts in the code, which can be any language. It can also be in config.conf of the project. Nothing is translated without it. | `None` |
| `ui_folder` | Folder of the language files. | `'locales'` |
| `template_folder` | Folder of the prompt templates. | `'prompts'` |
| `config` | Settings as a dictionary: language, base_lang, m_translation_enabled and fallback_to_base. They replace the saved settings. | `None` |
| `glfm_path` | Another GLFM database file. By default the one that GLFM has saved for the user, or the one that comes with SHL. | `None` |
| `app_name` | Name of the program. When it is given and the folders of the program cannot be written, the files are saved in ~/.config/\<app_name>. The language given to translate_to() is also remembered there. | `None` |

| Attribute | Description |
| --- | --- |
| `ui_localizer` | The Localizer that handles the language files. |

| Method | Description |
| --- | --- |
| `ensure_language(lang_code)` | Create the files of a language if they do not exist. |
| `set_language(lang_code)` | Change the active language. |
| `get_direction()` | Return the writing direction of the active language. It is "ltr" or "rtl", or None if GLFM does not know it. |
| `get_alphabet()` | Return the letters, other_letters and index_letters of the active language. It is empty if GLFM does not know them. |
| `get_quotation_marks()` | Return start, end, inner_start and inner_end of the active language. |
| `get_date_formats()` | Return the date patterns of CLDR for the active language. They are full, long, medium and short, such as "d.M.y". |
| `get_time_formats()` | Return the time patterns of CLDR for the active language. |
| `get_date_rule(length='short')` | Return the rule for writing a date in the active language. It is for a program that writes the date itself. It has the pattern of CLDR, and is_borrowed tells if it is the one of the main language of the region. None means that no rule is known. |
| `get_time_rule(length='short')` | Return the rule for writing a time, like get_date_rule(). |
| `format_date(value, length='short')` | Write a date as it is written in the active language. If GLFM does not know the form, it is that of the main language of the region. None means that it is not known either, or that it needs the name of a month or a weekday, which GLFM does not have. |
| `format_time(value, length='short')` | Write a time as it is written in the active language. If GLFM does not know the form, it is that of the main language of the region. None means that it is not known either, or that it needs a word, such as AM and PM of the 12-hour clock. |
| `get_plural_form(number, kind='cardinal')` | Choose the plural form that goes with a number in the active language. It is "zero", "one", "two", "few", "many" or "other", or None if GLFM does not know the rules. Give a number with decimals as text, such as "1.5". With the kind "ordinal" the number tells the order. |
| `ensure_ui_key(key, default='', *, context=None)` | Return the localized value of a key, creating it if missing. Follows the same rules as ui_text(): with machine translation enabled, a key that cannot be translated is not created. |
| `ui_text(key, default_value='', *, context=None)` | Return localized UI text. A text in the active language always has priority. When it is missing and machine translation is enabled, the text is translated and saved. A failed translation is never saved: the text of the substitute or base language, or default_value, is returned instead, the key stays missing, and the next engine instance tries it again. When machine translation is disabled, or the active language is the base language, a missing key is created with default_value. It is not created while a substitute language is shown, because the active language would then no longer be empty. context is an optional sentence for the translation services, such as "A button that closes the window." It tells which meaning a short text has. It is not translated or shown. |
| `ui_plural(key, count, *, other, zero=None, one=None, two=None, few=None, many=None, context=None)` | Return the localized UI text in the plural form that count needs. Give the forms that the language of the code has, with {count} in the place of the number. English has two: one="{count} file" and other="{count} files". Each form of the active language is a text of its own in the language file, such as "files.few". A missing form is translated with a number that has the form. If it cannot be translated, the form "other" of the active language is used, and then the other languages as in ui_text(). Give a number with decimals as text, such as "1.5". {count} is not filled in here, so that the program can write the number as it wants. |
| `template_localizer` | The TemplateLocalizer that handles the prompt templates. It is made when it is needed the first time, because it creates the folder of the templates, and many programs have no templates. |
| `ensure_template_key(key, default='')` | Return a prompt template, and create it if it is missing. |
| `template(key, default='', **kwargs)` | Return a prompt template with the values filled in. |
| `sync()` | Synchronize missing keys from the base language. Texts of the GLFM fallback languages are only shown, never copied: a saved copy would pass for a real translation. With machine translation enabled this calls the providers once for every missing UI key, including keys that failed earlier. |
| `translate_to(language, source_path)` | Translate the program into a language that the user has asked for. A generator of PreloadEvent objects like preload(). Machine translation is turned on, and also the texts that are still in the language of the code are translated. With app_name the language is remembered for the next start of the program, unless there was a problem. The program must have given its base_lang to the engine, because the texts in the code can be in any language. ValueError is raised if it has not, or if the language is unknown. |
| `preload(include_translation=True, source_path=None, translate_unchanged=False, include_base_file=False)` | Translate the texts beforehand. A generator of PreloadEvent objects. The phases are "scan" (the keys are read from the code), "glfm" (the database is read), "language" (the language file is read), "translate" (the missing texts are translated) and "ready". A text that cannot be translated does not stop it. The text is written to the log and counted as missing. ui_text() does not try it again, so that the interface does not wait. The next start of the program does. If no service answers, the rest of the texts are not tried, and the last event tells the problem. With translate_unchanged also the texts that are still in the language of the code are translated. They are in the file if the program has been used in this language without machine translation. With include_base_file also the texts that are only in the file of base_lang are translated, such as those whose key is made in the code. |
| `reload_glfm()` | Read the GLFM file again and rebuild the fallback chain. If the file cannot be read, the data in use is kept. |
| `get_stats()` | Return the languages, the number of texts and the settings in use. |

## PreloadEvent

```python
from shl.engine.preload import PreloadEvent
```

One step of LocalizationEngine.preload(), for showing the progress.

| Attribute | Description | Default |
| --- | --- | --- |
| `kind` | The phase: "scan", "glfm", "language", "translate" or "ready". | |
| `done`, `total` | Completed and all steps of the phase. They do not count texts. | |
| `message` | Text for the user. | |
| `translated`, `missing` | Number of texts that are ready and that are missing in the active language. | `0` |
| `current_key` | The key that is being translated, or "" in the other phases. | `''` |
| `problem` | In the last event, why the translating was stopped: "no_service" (no service is on), "no_answer" (the services do not answer), "language" (no service has the language), "source_language" (base_lang is not given), or "". | `''` |

| Method | Description |
| --- | --- |
| `key_total` | Total number of keys considered (translated + missing). |
| `phase_fraction` | Phase progress as 0.0..1.0. Safe when total is 0. |
| `key_fraction` | Key progress as 0.0..1.0. Safe when there are no keys. |

## Localizer and TemplateLocalizer

```python
from shl.engine import Localizer, TemplateLocalizer
```

### Localizer

Reads and writes the texts of one language. It does not translate.

The engine creates the localizers, so you seldom need to.

| Parameter | Description | Default |
| --- | --- | --- |
| `lang_code` | Language of the texts. By default the saved setting, and then the language of the system. | `None` |
| `base_lang` | Language that is used when a text is missing. | `'en'` |
| `folder` | Folder of the language files. | `'locales'` |

| Method | Description |
| --- | --- |
| `read_changes()` | Read the texts that another program or the user has saved. |
| `save()` | Save the changes now. Otherwise they are saved when the program ends. |
| `close()` | Save the changes and stop using the file. Return False if saving failed. |
| `L(key, default='')` | Return the text of a key. A missing key is saved with the default. |
| `get(key, default='')` | The same as L(). |
| `get_text(key, lang_code=None, fallback=True)` | Return a text without adding it, or None. With fallback the text of the base language is used when it is missing. |
| `has_texts(lang_code=None)` | Return True when a language has at least one non-empty text. |
| `set_text(key, value)` | Change a text and save it. Return False if saving failed. |
| `set_language(lang_code)` | Save the changes and read the texts of another language. |
| `has_key(key)` | Return True when the active language has the key. |
| `keys()` | Return the keys of the active language. |
| `values()` | Return the texts of the active language. |
| `items()` | Return the keys and texts of the active language as pairs. |

### TemplateLocalizer

Reads and writes the prompt templates of one language.

The engine creates the localizers, so you seldom need to.

| Parameter | Description | Default |
| --- | --- | --- |
| `lang_code` | Language of the templates. By default the saved setting, and then the language of the system. | `None` |
| `base_lang` | Language that is used when a template is missing. | `'en'` |
| `folder` | Folder of the prompt templates. | `'prompts'` |

| Method | Description |
| --- | --- |
| `read_changes()` | Read the templates that another program or the user has saved. |
| `save()` | Save the changes now. Otherwise they are saved when the program ends. |
| `close()` | Save the changes and stop using the file. Return False if saving failed. |
| `ensure_key(key, default_value='')` | Return a template. A missing key is saved with the default. |
| `get(key, default_value='')` | The same as ensure_key(). |
| `get_template(key, lang_code=None, fallback=True)` | Return a template without adding it, or None. With fallback the template of the base language is used when it is missing. |
| `set_template(key, value)` | Change a template, save it and return it. |
| `set_language(lang_code)` | Save the changes and read the templates of another language. |
| `format_template(key, **kwargs)` | Return a template with the values filled in. If a value is missing, the template is returned as it is. |
| `has_key(key)` | Return True when the active language has the key. |
| `keys()` | Return the keys of the active language. |
| `values()` | Return the templates of the active language. |
| `items()` | Return the keys and templates of the active language as pairs. |

## Translation functions

```python
from shl.engine.translation import (
    translate_text,
    translate_text_with_metadata,
    get_provider_priority,
    get_best_provider,
    get_supported_languages,
    clear_unavailable_cache,
    get_unavailable_cache_stats,
)
```

They return a [TranslationResult](#translationresult) or its text, and raise the [exceptions](#exceptions).

### translate_text

`translate_text(text, target_lang, source_lang, use_cache=True, mymemory_email=None, deepl_key=None, google_api_key=None, google_backup_api_key=None, papago_client_id=None, papago_client_secret=None, microsoft_api_key=None, yandex_api_key=None, local_api_key=None, max_retries=None, retry_delay=None, total_timeout=30.0, placeholder_pattern=None, request=None, raise_on_language_not_supported=False, raise_on_no_answer=False)`

Translate a text, or return None when it cannot be translated.

The parameters are the same as in translate_text_with_metadata(), and raise_on_language_not_supported raises LanguageNotSupportedError instead of returning None. raise_on_no_answer raises NoServiceAnsweredError when no service can be used now.

### translate_text_with_metadata

`translate_text_with_metadata(text, target_lang, source_lang, use_cache=True, mymemory_email=None, deepl_key=None, google_api_key=None, google_backup_api_key=None, papago_client_id=None, papago_client_secret=None, microsoft_api_key=None, yandex_api_key=None, local_api_key=None, max_retries=None, retry_delay=None, total_timeout=30.0, placeholder_pattern=None, request=None)`

Translate a text with the first service that succeeds.

| Parameter | Description | Default |
| --- | --- | --- |
| `text` | The text to translate. | |
| `target_lang` | Language of the translation. | |
| `source_lang` | Language of the text. | |
| `use_cache` | Use the saved translations. | `True` |
| `deepl_key`, `google_api_key`, `google_backup_api_key` | Replace the keys in .env. | `None` |
| `papago_client_id`, `papago_client_secret` | Replace the keys in .env. | `None` |
| `microsoft_api_key`, `yandex_api_key`, `local_api_key` | Replace the keys in .env. | `None` |
| `mymemory_email` | Replaces MYMEMORY_EMAIL in .env. | `None` |
| `max_retries`, `retry_delay` | Replace the values of the policy. | `None` |
| `total_timeout` | Seconds for all the services together. | `30.0` |
| `placeholder_pattern` | Regular expression for placeholders of your own. | `None` |
| `request` | A TranslationRequest that tells more about the text. | `None` |

| Exception | Description |
| --- | --- |
| `LanguageNotSupportedError` | No enabled service supports the language pair. |
| `ServiceUnavailableError` | No service translated the text. |
| `NoServiceAnsweredError` | The same, but because no service can be used now. |
| `NoServiceEnabledError` | The same, but because no service is on. |

### get_provider_priority

`get_provider_priority(target_lang, source_lang, deepl_key=None, google_api_key=None, papago_client_id=None, papago_client_secret=None, microsoft_api_key=None, mymemory_email=None, yandex_api_key=None, local_api_key=None, request=None)`

Return the services that can translate the language pair, in order.

The keys replace those in .env.

### get_best_provider

`get_best_provider(target_lang, source_lang, deepl_key=None, google_api_key=None, papago_client_id=None, papago_client_secret=None, microsoft_api_key=None, mymemory_email=None, yandex_api_key=None, local_api_key=None, request=None)`

Return the first service of get_provider_priority().

### get_supported_languages

`get_supported_languages(base_url=None, api_key=None, timeout=10)`

Ask a LibreTranslate server for its languages.

| Parameter | Description | Default |
| --- | --- | --- |
| `base_url` | Address of the server. By default the one in the settings. | `None` |
| `api_key` | Replaces LIBRETRANSLATE_API_KEY in .env. | `None` |
| `timeout` | Seconds to wait for the answer. | `10` |

Returns: A list of dictionaries, as the server gives them.

### clear_unavailable_cache

`clear_unavailable_cache()`

Forget which services and language pairs were found to be unavailable.

### get_unavailable_cache_stats

`get_unavailable_cache_stats()`

Return how many language pairs each service is avoided for.

## Use and limits of the services

```python
from shl import get_usage_stats, get_account_usage, set_usage_limit, reset_usage
```

See [Usage limits](../guides/configuration.md#usage-limits).

### get_usage_stats

`get_usage_stats()`

Return the characters, requests and limits of each service.

### get_account_usage

`get_account_usage()`

Ask the services how much of the quota of the key has been used.

Only DeepL can tell it. A service without a key, or one that does not answer, is left out. A limit that does not exist is None.

### set_usage_limit

`set_usage_limit(service, period, amount)`

Set how many characters a service may translate.

| Parameter | Description |
| --- | --- |
| `service` | Name of the service, such as "deepl". |
| `period` | "day", "month", "total" for all time, or "text" for the longest single text. |
| `amount` | Number of characters, or None to remove the limit. |

### reset_usage

`reset_usage(service=None)`

Start the count of one service, or of all, from zero.

## Glossary

```python
from shl import (
    keep_word,
    add_translation,
    remove_from_glossary,
    get_glossary,
    get_own_translation,
)
```

See [Glossary](../guides/usage.md#glossary).

### keep_word

`keep_word(word, target_lang=None)`

Add a word that is not translated, such as the name of a program.

| Parameter | Description | Default |
| --- | --- | --- |
| `word` | The word, or several words. Upper and lower case are different. | |
| `target_lang` | Language in which the word is kept. By default all languages. | `None` |

### add_translation

`add_translation(text, translation, target_lang, source_lang)`

Add a translation of your own. It replaces the previous one.

It is used when the whole text is the same, also in upper and lower case. Then no service is called.

| Parameter | Description |
| --- | --- |
| `text` | The text to translate. |
| `translation` | The translation. It must have the same placeholders and HTML tags. |
| `target_lang` | Language of the translation. |
| `source_lang` | Language of the text. |

### remove_from_glossary

`remove_from_glossary(text, target_lang=None)`

Remove a word and its translations, and return how many there were.

| Parameter | Description | Default |
| --- | --- | --- |
| `text` | The word or the text. | |
| `target_lang` | Remove only what was added for this language. By default everything is removed. | `None` |

### get_glossary

`get_glossary()`

Return the words and translations of the glossary.

"kept_words" has the words that are not translated, and "translations" has your own translations. A target_lang that is None means all languages.

### get_own_translation

`get_own_translation(text, target_lang, source_lang)`

Return the translation of a text in the glossary, or None.

## Audit

```python
from shl.audit import get_translation_service, save_translation_service
```

See [Which service made a translation](../guides/usage.md#which-service-made-a-translation).

### get_translation_service

`get_translation_service(text, translation, target_lang, source_lang)`

Return the service that made a translation, such as "deepl".

None means that it is not known: the translation was written or corrected by hand, it came from the glossary or only from the translation memory, or it is older than this feature.

| Parameter | Description |
| --- | --- |
| `text` | The original text. |
| `translation` | The translation, as it is in the language file. |
| `target_lang` | Language of the translation. |
| `source_lang` | Language of the text. |

### save_translation_service

`save_translation_service(text, translation, target_lang, source_lang, service)`

Remember which service made a translation. The router calls this.

## TranslationRequest

```python
from shl.engine.translation import TranslationRequest
```

Tells more about a text. A service ignores what it does not support.

| Attribute | Description | Default |
| --- | --- | --- |
| `text` | The text to translate. | |
| `source_lang` | Language of the text. | |
| `target_lang` | Language of the translation. | |
| `context` | Sentence that tells the meaning of the text, such as "A button that closes the window." DeepL, Microsoft, Local and the language models get it. It is not translated. | `None` |
| `context_type` | What the text is, such as "button" or "menu". | `None` |
| `domain` | Where the text is used, such as "desktop_ui" or "web". | `None` |
| `formality` | "formal" or "informal". | `None` |
| `honorific` | Polite style of Papago. | `None` |
| `glossary` | Terms and their translations. The language models also get the words of the text that are in the glossary of SHL. | `None` |
| `glossary_id` | Glossary saved in DeepL. | `None` |
| `keep_words` | Words that are not translated, in addition to those in the glossary of SHL. | `()` |
| `style` | Free description of the style. No service uses it yet. | `None` |
| `style_id` | Style rules saved in DeepL. | `None` |
| `html_format` | The text is HTML. SHL also notices this by itself. | `False` |
| `placeholder_pattern` | Regular expression for placeholders of your own. | `None` |
| `key`, `screen`, `component` | Key and place of the text. DeepL, Microsoft, Local and the language models get these as the context of the text. | `None` |
| `source_id`, `metadata` | Your own information. It is not sent to the services. | `None`, `{}` |

```python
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

| Method | Description |
| --- | --- |
| `full_context` | Everything that tells about the meaning, as it is sent to a service. "" when there is nothing. A stored translation is reused only for the same context, because the same word can have another meaning. |
| `glossary_signature` | Identify the glossary settings, or "" when there are none. Stored translations are reused only for the same signature. |

## TranslationResult

```python
from shl.engine.translation import TranslationResult
```

The translation and where it came from.

| Attribute | Description | Default |
| --- | --- | --- |
| `translated_text` | The translation. | |
| `source` | The service, such as "deepl". | |
| `confidence` | How certain the service is, if it tells. | `None` |
| `raw_response` | The answer of the service, if it is kept. | `None` |
| `request_metadata` | The request. | `None` |

## Exceptions

```python
from shl.engine.translation import (
    TranslationError,
    LanguageNotSupportedError,
    ServiceUnavailableError,
    NoServiceAnsweredError,
    NoServiceEnabledError,
    RateLimitExceededError,
    ProviderAccessError,
    InvalidRequestError,
)
```

| Class | Description |
| --- | --- |
| `TranslationError` | The translation failed. All the other exceptions are its subclasses. |
| `LanguageNotSupportedError` | No enabled service supports the language pair. |
| `ServiceUnavailableError` | The services did not answer or did not translate the text. |
| `NoServiceAnsweredError` | No service can be used now, so other texts would fail as well. |
| `NoServiceEnabledError` | No service is on in the policy, or those that are on have no key. |
| `RateLimitExceededError` | The quota of a service, or its limit in SHL, is used up. |
| `ProviderAccessError` | The key is missing or wrong. |
| `InvalidRequestError` | The request is not valid. |

## Services

```python
from shl.engine.translation import (
    DeepLAdapter,
    GoogleV2Adapter,
    LibreTranslateAdapter,
    LocalTranslatorAdapter,
    MicrosoftTranslatorAdapter,
    MyMemoryAdapter,
    PapagoAdapter,
    YandexAdapter,
)
```

The translation functions choose and use these, so you seldom need them.

| Class | Description |
| --- | --- |
| `DeepLAdapter` | DeepL translation adapter. |
| `GoogleV2Adapter` | Google Cloud Translation Basic (v2) adapter. |
| `LibreTranslateAdapter` | LibreTranslate translation adapter. |
| `LocalTranslatorAdapter` | Translation adapter for the SHL local translation API. |
| `MicrosoftTranslatorAdapter` | Microsoft Translator adapter. |
| `MyMemoryAdapter` | MyMemory translation adapter. |
| `PapagoAdapter` | Papago translation adapter (Naver Cloud). |
| `YandexAdapter` | Yandex Cloud Translate adapter. |

## TranslationCache

```python
from shl.engine.translation import TranslationCache
```

Saved translations, also on the disk.

| Parameter | Description | Default |
| --- | --- | --- |
| `ttl` | Seconds that a translation is kept. | `3600` |
| `max_size` | Number of translations. The oldest ones are removed first. | `10000` |
| `persist` | Save the translations to the disk. | `True` |
| `persist_path` | The file. By default ~/.cache/shl/shl_cache.json. | `None` |

| Method | Description |
| --- | --- |
| `save_to_disk()` | Save the cache to disk, together with the entries of other programs. |
| `get(text, source_lang, target_lang, formality=None, context_type=None, style_id=None, glossary='', context='')` | Return a saved translation, or None if there is none or it is too old. |
| `set(text, translated, source_lang, target_lang, formality=None, context_type=None, style_id=None, glossary='', context='')` | Save a translation. |
| `replace(old, new, *key)` | Replace a saved translation, if it is the old one. key has the same values as get(). Return True if it was replaced. |
| `clear()` | Remove all the translations. |
| `size()` | Return the number of the translations. |
| `is_dirty()` | Return True when there are changes that are not on the disk. |

## Language detection

```python
from shl.engine.language_detection.detection_router import detect_language
```

Turn on at least one service in the `language_detection` section of the policy.

### detect_language

`detect_language(text, source_lang=None, total_timeout=30.0, target_lang=None)`

Detect the language of a text with the first service that succeeds.

The order of the services, the timeouts and the retries come from the policy.

| Parameter | Description | Default |
| --- | --- | --- |
| `text` | The text. | |
| `source_lang` | Language that the text probably is. DeepL needs it. | `None` |
| `total_timeout` | Seconds for all the services together. | `30.0` |
| `target_lang` | Language that you want to compare with the text. A service that does not have it is not asked. | `None` |

| Exception | Description |
| --- | --- |
| `ValueError` | The text is empty or is not a string. |
| `RuntimeError` | No service is on or has target_lang, or all of them failed. |

```python
for result in detect_language("Hyvää huomenta"):
    print(result)
```

## LanguageValidator

```python
from shl import LanguageValidator
```

Reads the languages of the GLFM database.

A language can be given as an ISO 639-1, ISO 639-3 or BCP 47 code.

| Parameter | Description | Default |
| --- | --- | --- |
| `glfm_path` | Another GLFM database file. By default the one that GLFM has saved for the user, or the one that comes with SHL. | `None` |
| `base_language` | Language that is the last one in the fallback chain. | `'en'` |

| Method | Description |
| --- | --- |
| `reload()` | Read the database file again. Without glfm_path the file is also chosen again, so the data that GLFM has downloaded after the start is found. Returns False and keeps the data in use if the file cannot be read. |
| `is_loaded` | Check if GLFM database is loaded and contains data. |
| `search(text)` | Find languages by a code, or by the words of the English name. "sami" finds Northern Sami and Inari Sami. The start of a word is enough. The languages with exactly this code or name are first, and the others are in the order of their names. |
| `is_valid(lang_code, strict=False)` | Return True when GLFM has the language. If the database could not be read, every language is accepted, or none with strict. |
| `get_bcp47(lang_code)` | Get BCP-47 tag for a language code. |
| `get_fallback(lang_code)` | Get fallback language from GLFM. A fallback in another script than the one in lang_code is not returned. |
| `get_language_info(lang_code)` | Get full language information from GLFM. |
| `get_name(lang_code)` | Get language name from GLFM. |
| `get_region(lang_code)` | Get region from language code. Note: This is a convenience wrapper around parse_bcp47. For more detailed region data, use get_language_info(). |
| `get_written_scripts(lang_code)` | Get scripts used to write this language. |
| `get_default_script(lang_code)` | Get default script for a language. |
| `get_direction(lang_code)` | Get the writing direction of a language, "ltr" or "rtl". The script decides it. It is the default script of the language, unless lang_code has another one, such as in "az-Arab". None means that GLFM does not know the direction. |
| `get_native_name(lang_code)` | Get the name of a language in the language itself, such as "suomi". |
| `get_scripts(lang_code)` | Get the scripts of a language as ISO 15924 codes, the default first. |
| `get_script_properties(lang_code)` | Get the properties of the script of a language. They are direction, has_case, needs_ime and breaks_between_letters. The script is the default one, unless lang_code has another. |
| `get_alphabet(lang_code)` | Get the letters of a language. "letters" are needed to write the language, "other_letters" are in foreign words and names, and "index_letters" are the headings of an alphabetical list. It is empty if GLFM does not know the letters. |
| `get_quotation_marks(lang_code)` | Get the quotation marks: start, end, inner_start and inner_end. The inner ones are for a quotation inside another one. It is empty if GLFM does not know them. |
| `get_punctuation_marks(lang_code)` | Get the punctuation marks that are usual in a language. |
| `get_date_formats(lang_code)` | Get the date patterns of a language: full, long, medium and short. They are patterns of CLDR, such as "d.M.y", and not of strftime(). A region in lang_code matters: "en-GB" and "en" are different. |
| `get_time_formats(lang_code)` | Get the time patterns of a language, like get_date_formats(). |
| `format_date(value, lang_code, length='short')` | Write a date as it is written in a language, such as "31.12.2026". A region in lang_code matters. The short form has only numbers in every language. If GLFM does not know the form, it is that of the main language of the region. None means that it is not known either, or that the form needs a word, such as the name of a month, which GLFM does not have. |
| `format_time(value, lang_code, length='short')` | Write a time as it is written in a language, such as "14.05". If GLFM does not know the form, it is that of the main language of the region. None means that it is not known either, or that the form needs a word that GLFM does not have, such as AM and PM of the 12-hour clock. |
| `get_date_rule(lang_code, length='short')` | Get the rule for writing a date, for a program that writes it itself. It is the rule that format_date() uses. Its is_borrowed tells that it is the one of the main language of the region. It can have the place of a word, such as MMMM for the name of the month. None means that no rule is known. |
| `get_time_rule(lang_code, length='short')` | Get the rule for writing a time, like get_date_rule(). |
| `get_plural_rules(lang_code)` | Get the plural rules of CLDR. "cardinal" is for amounts and "ordinal" for the order. Each has the rules by the form, such as "one" and "other". |
| `get_plural_form(number, lang_code, kind='cardinal')` | Choose the plural form that goes with a number in a language. It is "zero", "one", "two", "few", "many" or "other". The names are those of CLDR: "one" can be used also for 21, as in Russian. None means that GLFM does not know the rules. They are not borrowed from another language. |
| `get_region_language(lang_code)` | Get the main language of the region, which is usually not a relative. |
| `find_locales(lang_code, field, locale_field)` | Return the data of every region of a language, by the locale. Only the locales in the script of lang_code are given. |
| `get_family(lang_code)` | Get language family. |
| `get_nearest_languages(lang_code, base_language=None)` | Get the nearest languages whose texts can stand in for a language. They come from the related languages of GLFM, which are in the order of the family tree and the map. Distant relatives are among them, so only languages of the same language group that are written in the script of lang_code are returned. |
| `get_fallback_chain(lang_code, base_language=None, max_nearest=None)` | Get complete fallback chain for a language. Order: 1. Full normalized tag (e.g., 'zh-TW') 2. Base language (e.g., 'zh') 3. GLFM fallback (if defined) 4. Nearest languages (at most max_nearest) 5. ISO 639-5 family (if available) 6. User's base_language (from SHL) 7. English (absolute last resort) |
| `get_best_available_fallback(lang_code, available_languages, base_language=None)` | Find the best available fallback language from a list of supported languages. |

## Language tags

```python
from shl import (
    parse_bcp47,
    normalize_full_tag,
    base_language,
    has_region,
    get_parent,
    split_tag,
)
```

### parse_bcp47

`parse_bcp47(lang_code)`

Parse a language code into language, script, and region.

Accepts hyphens or underscores as separators and any case. Encoding suffixes such as .UTF-8 are removed.

```python
parse_bcp47("fi-FI")
-> ("fi", None, "fi")

parse_bcp47("zh-Hant-TW")
-> ("zh", "hant", "tw")

parse_bcp47("en")
-> ("en", None, None)
```

### normalize_full_tag

`normalize_full_tag(lang_code, default='en')`

Normalize a full language tag for file names and GLFM lookup.

```python
zh-TW -> zh-tw
zh-Hant-TW -> zh-hant-tw
es-419 -> es-419
FI -> fi
```

### base_language

`base_language(lang_code, default='en')`

Return only the base language subtag.

```python
zh-Hant-TW -> zh
fi-FI -> fi
en-US -> en
```

### has_region

`has_region(lang_code)`

Return True if the language code has a region.

### get_parent

`get_parent(lang_code, default='en')`

Return the parent tag without its region.

```python
zh-Hant-TW -> zh-hant
fi-FI -> fi
en -> en
```

### split_tag

`split_tag(lang_code)`

Return a structured language-tag dictionary.

The return value intentionally contains only these keys:

    language
    script
    region
    tag

```python
split_tag("fi-FI")
-> {
    "language": "fi",
    "script": None,
    "region": "fi",
    "tag": "fi-fi",
}

split_tag("invalid")
-> {
    "language": None,
    "script": None,
    "region": None,
    "tag": None,
}
```

## MemoryManager

```python
from shl.engine.translation.memory.memory_manager import MemoryManager
```

See [Translation memory](../guides/usage.md#translation-memory).

The optional translation memory in MyMemory.dev.

| Parameter | Description | Default |
| --- | --- | --- |
| `config_manager` | Settings that are used instead of shl-policy-config.json. | `None` |

| Method | Description |
| --- | --- |
| `search_translation(source_text, source_lang, target_lang, style_id=None, glossary='', context='', placeholder_pattern=None)` | Search the private translation memory for an exact source text and matching language pair. MyMemory.dev performs the semantic search. SHL then validates the returned memory entries against the canonical language pair and stored source text before accepting a translation. A translation whose placeholders or HTML tags differ from the source text is skipped, so that the text is translated again. |
| `find_translations(query, source_lang=None, target_lang=None, limit=20)` | Find stored translations by words or by meaning. Unlike search_translation(), the text does not have to match exactly. The query may be in any language. Other notes in the same space are left out. |
| `delete_translation(source_text, source_lang, target_lang, style_id=None, glossary='', context='')` | Delete the stored translations of a text, for example a wrong one. Only entries that search_translation() would accept are deleted: the source text, language pair, style, glossary and context must match. On a free MyMemory.dev plan the deletion is permanent. |
| `store_translation(source_text, translated_text, source_lang, target_lang, style_id=None, glossary='', context='')` | Store a successful translation in the enabled memory backend. |

## Settings

```python
from shl.config import get_config_value, get_ttl, ConfigManager
```

`get_config_value()` reads `shl-config.json`, and `ConfigManager` reads `shl-policy-config.json`. See [Configuration](../guides/configuration.md).

### get_config_value

`get_config_value(key, default=None)`

Return a setting of shl-config.json, or the default.

| Parameter | Description | Default |
| --- | --- | --- |
| `key` | Names of the setting and its sections with dots between them. | |
| `default` | The value when there is no setting. | `None` |

```python
get_config_value("providers.local.url")
```

### get_ttl

`get_ttl(provider, default=None)`

Return how many seconds the translations of a service are kept.

### ConfigManager

Reads shl-policy-config.json and notices when it changes.

It can be used from several threads.

| Parameter | Description | Default |
| --- | --- | --- |
| `path` | Another policy file. By default the one in ~/.config/shl. | `None` |
| `check_interval` | Seconds between the checks for changes. | `1.0` |
| `env_path` | File of the keys. By default ~/.config/shl/.env. | `'.env'` |

| Method | Description |
| --- | --- |
| `get_env(key, default=None)` | Return an environment variable. |
| `reload(force=False)` | Read the file again if it has changed. Return True if it was read. With force it is read in any case. If the file cannot be read, the previous settings stay in use. |
| `get()` | Return a copy of all the settings. |
| `get_value(key, default=None)` | Return one setting from the top level of the file. |
| `get_provider(name)` | Return the settings of a service, or an empty dictionary. |
| `get_provider_setting(name, key, default=None)` | Return one setting of a service. |
| `is_enabled(provider_name)` | Return True when a service is on. |
| `is_available(provider_name)` | Return True when a service is on and has the keys that it requires. |
| `get_timeout(provider_name, default=10.0)` | Return the provider timeout in seconds. |
| `get_retry(provider_name, default=0)` | Return the provider retry count. |
| `get_retry_delay(provider_name, default=0.0)` | Return the provider retry delay in seconds. Defaults to 0.0 rather than 1.0 so a missing `retry_delay` does not introduce an implicit wait. |
| `get_enabled_providers()` | Return the names of all enabled providers. |
| `get_available_providers()` | Return enabled providers with satisfied env requirements, ordered by translation priority. |
| `get_fallback_providers(current_provider=None)` | Return enabled providers excluding the current one. |
| `on_reload(callback)` | Register a callback invoked after each successful reload. |
| `remove_reload_callback(callback)` | Remove a previously registered reload callback. |
| `start_watcher()` | Start the background thread that watches for file changes. |
| `stop_watcher()` | Stop the background watcher thread. |
| `close()` | Stop the watcher and release resources. |
| `get_detection_service(name)` | Return the settings of a detection service, or an empty dictionary. A setting that is not given has its default value. |
| `get_available_detection_providers()` | Return the services that can detect a language, in order. They are on, and they have a priority and the keys that they require. |
| `validate_config()` | Return warnings about the current configuration. Empty list means the config looks usable. Callers can log these at startup to give the user a head start, before any runtime error appears. |
| `get_memory_settings(backend)` | Return configuration settings for a memory backend. |
| `set_memory_setting(backend, key, value)` | Set and persist a memory backend configuration value. Writes atomically via a temporary file. Returns True on success, False if the write failed (previous config is kept). |

## Logging

```python
from shl import setup_logging, set_level, get_logger, get_log_stats
```

SHL does not write the API keys to the log.

### setup_logging

`setup_logging(console_level=20, file_level=30, log_file='error.log', max_bytes=1048576, backup_count=3, force=False)`

Configure unified logging for the entire SHL library.

This is typically called once at application startup. To change settings later, use force=True.

| Parameter | Description | Default |
| --- | --- | --- |
| `console_level` | Console output log level (default: INFO) | `20` |
| `file_level` | File output log level (default: WARNING) | `30` |
| `log_file` | Log file path (default: "error.log") | `'error.log'` |
| `max_bytes` | Maximum file size before rotation (default: 1MB) | `1048576` |
| `backup_count` | Number of old log files to keep (default: 3) | `3` |
| `force` | Force re-initialization even if already initialized | `False` |

Returns: Root logger object

```python
>>> setup_logging()
>>> setup_logging(console_level=logging.DEBUG, force=True)
```

### set_level

`set_level(level, logger_name=None)`

Change log level on the fly.

| Parameter | Description | Default |
| --- | --- | --- |
| `level` | New log level (e.g. logging.DEBUG) | |
| `logger_name` | Logger name (None = root) | `None` |

```python
>>> set_level(logging.DEBUG)
>>> set_level(logging.WARNING, 'shl.engine.localizer')
```

### get_logger

`get_logger(name, add_shl_prefix=True)`

Return a logger for the named module.

| Parameter | Description | Default |
| --- | --- | --- |
| `name` | Module name (typically `__name__`) | |
| `add_shl_prefix` | If True, ensure logger is in SHL namespace | `True` |

Returns: Logger object

```python
>>> logger = get_logger(__name__)
>>> logger.info("Message")
>>> logger = get_logger("my_module", add_shl_prefix=False)
```

### get_log_stats

`get_log_stats()`

Return logging statistics.

Returns: Dictionary with logging information

```python
>>> stats = get_log_stats()
>>> print(stats['log_files'])
```

## Preloaders

```python
from shl import PreloaderManager, PreloaderEntry
```

### PreloaderManager

Finds and runs the tasks that a program does when it starts.

A preloader is a Python file with the function preload(manager), or an entry point of a package.

| Parameter | Description | Default |
| --- | --- | --- |
| `entry_point_group` | Name of the entry points, such as "shl.preloaders". Without it entry points are not used. | `None` |

| Attribute | Description |
| --- | --- |
| `preloaders` | The preloaders that have been found. |
| `loaded` | Names of those that succeeded. |
| `errors` | Names and exceptions of those that failed. |
| `registry` | Values that the preloaders have registered. |

| Method | Description |
| --- | --- |
| `discover_from_directory(directory)` | Add the Python files of a directory. Names that start with _ are skipped. |
| `discover_from_entry_points()` | Add the entry points of the group. |
| `run_one(index)` | Run one preloader and return its PreloaderEntry. Exceptions are saved. |
| `run_all()` | Run all the preloaders in order. |
| `register(key, value)` | Save a value that the program can use later. |
| `get(key, default=None)` | Return a registered value. |
| `summary()` | Return the names of the loaded ones, the errors and the registered keys. |

### PreloaderEntry

One preloader and its state.

| Parameter | Description |
| --- | --- |
| `name` | Name of the preloader. |
| `runner` | Function that runs it. |

| Attribute | Description |
| --- | --- |
| `status` | "pending", "running", "ok" or "error". |
| `error` | The exception, if it failed. |
