# Usage

More features of SHL. Start with [Getting started](getting_started.md) if you have not
used SHL before.

- [Texts translated before they are needed](#texts-translated-before-they-are-needed)
- [Synchronizing a language](#synchronizing-a-language)
- [Direct translation](#direct-translation)
- [Prompt templates](#prompt-templates)
- [Scripts and regions](#scripts-and-regions)
- [Nearest language as a substitute](#nearest-language-as-a-substitute)
- [Language information](#language-information)
- [Translation memory](#translation-memory)

## Texts translated before they are needed

`preload()` finds the texts in your source code and translates the missing ones. Call
it at startup, so that the user does not wait for a translation when a window opens.

```python
from pathlib import Path

from shl.engine import LocalizationEngine

engine = LocalizationEngine(
    lang_code="fin",
    config={"m_translation_enabled": True},
)

for event in engine.preload(source_path=Path("src")):
    print(event.kind, event.message)
```

`preload()` is a generator: nothing happens until you go through the events. Use them
to show the progress. `event.phase_fraction` is the progress from 0.0 to 1.0.

## Synchronizing a language

`sync()` adds the texts of the base language that the active language does not have.
With machine translation on, it translates them. Otherwise it copies them.

```python
engine.sync()
```

It handles one language at a time. For several languages, call
`engine.set_language()` and `engine.sync()` for each.

## Direct translation

`translate_text()` translates one text without language files. It uses the same
services and the same order as the engine.

```python
from shl.engine.translation import translate_text

print(translate_text("Hello world", target_lang="fin"))
```

It returns `None` when the text cannot be translated. To find out why, use
`translate_text_with_metadata()`. It raises an exception instead, and its result also
tells which service translated the text:

```python
from shl.engine.translation import TranslationError, translate_text_with_metadata

try:
    result = translate_text_with_metadata("Hello world", target_lang="fin")
    print(result.translated_text, result.source)
except TranslationError as error:
    print("Not translated:", error)
```

For a formal tone, a glossary or a context, give a
[TranslationRequest](../reference/api.md#translationrequest). Not every service
supports them.

## Prompt templates

Prompts for a language model are localized like the texts of the interface. They are in
`prompts/<lang>.json`. Values are filled in with the names in braces:

```python
prompt = engine.template(
    "summarize",
    "Summarize this text: {text}",
    text="SHL is a library.",
)
```

SHL does not translate the templates by machine. Edit the file to change them.

## Scripts and regions

Another script than the default one of the language has a file of its own. A region
does not.

| Language code | File |
| --- | --- |
| `zh`, `zh-Hans`, `zh-CN`, `zh-TW` | `zho.json` |
| `zh-Hant`, `zh-Hant-TW` | `zho-Hant.json` |
| `pt`, `pt-BR`, `pt-PT` | `por.json` |

Give the script for traditional Chinese: `zh-Hant`, not `zh-TW`.

## Nearest language as a substitute

When the active language has no UI texts at all and cannot be translated, the
engine shows the whole UI in one related language instead. It picks the nearest
language in GLFM that has texts in your `locales` folder. With only `est.json`
present, a Finnish user sees the UI in Estonian.

Languages are never mixed text by text:

- As soon as the active language has any texts, no substitute is used. A missing
  text is translated, or shown in the base language.
- The substitute is chosen once for the whole UI. A text missing from it is
  shown in the base language.
- Substitute texts are never saved to the active language's file.

Only languages with the same language group and script are used, and only those
nearer than the base language. Set `fallback_to_base` to `False` in `config` to
turn off both the substitute and the base language.

## Language information

`LanguageValidator` reads the GLFM database, which knows more than 7,900 languages. The
database comes with SHL.

```python
from shl import LanguageValidator

languages = LanguageValidator()

print(languages.is_valid("fin"))
print(languages.get_name("fin"))
print(languages.get_bcp47("fin"))
print(languages.get_nearest_languages("fin"))
```

## Translation memory

The MyMemory.dev memory is optional and off by default. When it is on, you can
look up the translations SHL has stored there:

```python
from shl.engine.translation.memory.memory_manager import MemoryManager

memory = MemoryManager()

for entry in memory.find_translations("save", target_lang="fi", limit=10):
    print(entry.source_text, "->", entry.translated_text, entry.similarity)
```

The search finds words and similar meanings, best match first. Delete a wrong
translation with the values of the entry:

```python
memory.delete_translation(
    entry.source_text,
    entry.source_lang,
    entry.target_lang,
    style_id=entry.style_id,
    glossary=entry.glossary,
)
```

MyMemory.dev indexes new memories in the background, so a new translation can
take a while to appear in the results.
