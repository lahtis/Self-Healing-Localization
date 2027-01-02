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
| base_lang | Language of the texts in the source code. Required for translating, see below | – |
| m_translation_enabled | Translate missing texts by machine | false |
| fallback_to_base | Show the base language when a text is missing | true |

Each setting is taken from the first place that has it:

1. A value given in the code, such as `lang_code` or `config`
2. `config.conf` of the project
3. `general` in `~/.config/shl/shl-config.json`
4. Only for the language: the environment variables `SHL_LANGUAGE` and then `LANG`
5. The default

`base_lang` belongs to the program, because the texts of each program can be in a different
language. Nothing is translated unless it is given in the code or in `config.conf`. The
value in `shl-config.json` is the same for all programs, so it is not used for translating.

A saved language always comes before the language of the system. The settings are read
when `LocalizationEngine` is created.

### Mistakes in the files

SHL checks the names and values in both files when it reads them, and writes a warning to
the log:

```text
Unknown setting general.langauge. Did you mean general.language?
cache.ttl must be a number that is 0 or greater. The default is used.
providers.libretranslate.url must be an address that starts with http:// or https://. It is ignored.
```

A wrong value is ignored, and the other settings are used as usual. SHL does not change
the files, and the warning does not show the value.

`[SETTINGS]` in `config.conf` may also have settings of the application itself, such as
`theme`. SHL warns only about a name that resembles one of its own settings.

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

SHL reads the `.env` file of the folder where the application is started only if that
file does not exist.

| Variable | Service |
| --- | --- |
| `MYMEMORY_EMAIL` | MyMemory. An email address, not a key |
| `LOCAL_TRANSLATOR_API_KEY` | Local, only if your server asks for a key |
| `LIBRETRANSLATE_API_KEY` | LibreTranslate, required by libretranslate.com |
| `LIBRETRANSLATE_COMMUNITY_API_KEY` | LibreTranslate Community, only if the server asks for a key |
| `DEEPL_API_KEY` | DeepL |
| `GOOGLE_API_KEY` | Google |
| `MICROSOFT_TRANSLATOR_KEY` | Microsoft Translator |
| `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | Papago |
| `YANDEX_API_KEY` | Yandex |
| `DETECTLANGUAGE_API_KEY` | DetectLanguage |
| `MYMEMORY_DEV_API_KEY` | MyMemory.dev, the translation memory |
| `OPENAI_API_KEY` | ChatGPT, a [language model](#language-models) |
| `GEMINI_API_KEY` | Gemini, a language model |
| `ANTHROPIC_API_KEY` | Claude, a language model |
| `TABBY_API_KEY` | TabbyAPI, a [local engine](#local-engines). It shows the key when it starts |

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

## Translation services

`~/.config/shl/shl-policy-config.json` tells which services SHL uses and in what order.
SHL creates it on the first run and reads it again when it changes. You can edit it with
the [SHL Policy Editor](policy_editor.md).

```json
{
    "providers": {
        "Local": {
            "enabled": true,
            "priority": 1,
            "timeout": 5,
            "retry": 2,
            "retry_delay": 2.0,
            "requires_env": [],
            "allow": [],
            "deny": ["html", "honorific"]
        }
    }
}
```

| Setting | Description |
|---------|-------------|
| `enabled` | Use the service for translation |
| `priority` | Order, the smallest number first |
| `timeout` | A text is not tried again after this many seconds |
| `retry`, `retry_delay` | How many times a text is tried at most, and the seconds between the tries |
| `requires_env` | The keys that the service needs. SHL skips the service if one is missing |
| `allow`, `deny` | What the service may do. The router uses only `html`: if it is in `deny`, SHL sends the texts between the tags one by one |

[Testing](../development/testing.md) tells which services have been checked, and the
[guide](guide.md#which-provider-should-i-use) helps to choose one.

### Language models

A language model can translate too. It uses the [context](usage.md#context-of-a-text) of a
text, and it can also know a language that the translation services do not have. The
models have a section of their own, `language_models`, beside `providers`:

```json
"language_models": {
    "Gemini": {
        "enabled": true,
        "model": "gemini-flash-lite-latest",
        "priority": 10
    }
}
```

| Service | API key in `.env` | Where the texts go |
| --- | --- | --- |
| `Ollama` | none | They stay on this computer |
| `llama.cpp`, `LM Studio`, `vLLM`, `LocalAI`, `KoboldCpp`, `llamafile`, `SGLang` | none | They stay on this computer. See [Local engines](#local-engines) |
| `TabbyAPI` | `TABBY_API_KEY` | They stay on this computer |
| `ChatGPT` | `OPENAI_API_KEY` | To OpenAI. You pay for the tokens |
| `Gemini` | `GEMINI_API_KEY` | To Google. The price depends on your plan |
| `Claude` | `ANTHROPIC_API_KEY` | To Anthropic. You pay for the tokens |

Each one is turned on and off separately, and all are off by default. This section is only
for translating. [Detecting the language](#detecting-the-language) and the [audit](#audit) have
their own, so one can be on without the others.

| Setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | `false` | Use the model for translation |
| `model` | none | Name of the model, or a pattern. See [Choosing the model](#choosing-the-model) |
| `priority` | Ollama 10, ChatGPT 11, Gemini 12, Claude 13, local engines from 14 on | Order together with the services in `providers`, the smallest number first |
| `group_size` | 20 | How many texts are translated at once when a program is preloaded |
| `timeout` | Ollama and local engines 300, others 60 | Seconds to wait for an answer. `ui_text()` waits at most 30 |
| `retry`, `retry_delay` | 3, 10.0 | How many times a question is asked at most, and the seconds between |
| `requires_env` | see above | Name of the API key in `.env` |

- **Preload the texts.** [Preloading](usage.md#texts-translated-before-they-are-needed)
  sends them in groups. `ui_text()` sends one at a time, and a free plan may allow
  only a few requests in a minute. For Gemini it was 15 on 2026-12-29.
- **After the other services.** With the default priority a model gets only the texts that
  the translation services could not translate. Give it a smaller number to use it first.
- **When the service is busy,** SHL tries again and then stops. The next start of the program
  continues from the same place.
- **A broken answer is not used.** The placeholders, the HTML tags and the kept words of
  the glossary must be the same as in the text.
- **A model can be wrong,** above all in a small language. In a
  [measurement](../development/testing.md#how-well-a-language-model-translates) Gemini
  mixed Finnish into Northern Sami, and the models of Ollama wrote nonsense. SHL cannot notice
  it. Let someone who knows the language read the texts.
- It may address the user formally in one text and informally in another. The
  `formality` of a `TranslationRequest` is told to the model.
- See also [Costs](#costs) and [Privacy](#privacy). They are the same as in the audit.

### Local engines

These programs run a language model on your own computer, as Ollama does. They all have the same
interface, that of OpenAI, so SHL asks them in the same way. Turn one on with its name in
`language_models` for translating, or in `audit`:

```json
"language_models": {
    "llama.cpp": {
        "enabled": true,
        "model": "the name that shl audit --models llama.cpp shows"
    }
}
```

The address is in `~/.config/shl/shl-config.json`. It is needed only if the engine is not in its
usual address:

```json
"providers": {
    "llama_cpp": { "url": "http://localhost:8080" }
}
```

| Engine | Setting of the address | Default |
| --- | --- | --- |
| `llama.cpp` | `providers.llama_cpp.url` | `http://localhost:9931`. Older versions use port 8080 |
| `LM Studio` | `providers.lm_studio.url` | `http://localhost:1234` |
| `vLLM` | `providers.vllm.url` | `http://localhost:8000` |
| `LocalAI` | `providers.localai.url` | `http://localhost:8080` |
| `KoboldCpp` | `providers.koboldcpp.url` | `http://localhost:5001` |
| `llamafile` | `providers.llamafile.url` | `http://localhost:8080` |
| `SGLang` | `providers.sglang.url` | `http://localhost:30000` |
| `TabbyAPI` | `providers.tabbyapi.url` | `http://localhost:5000`, the same as that of LibreTranslate |

- SHL accepts only an address on this computer or in the internal network, and only the ports in
  the table, 11434, 80 and 443.
- If you have set a key for an engine, write its name to `requires_env`, such as
  `["MY_ENGINE_KEY"]`, and the key to `.env`.
- The model must be able to follow a JSON schema. SHL does not use an answer of another form.
- **A small model is not always good enough.** Qwen2.5 with 1.5 billion parameters left two of
  twelve texts untranslated in Finnish and translated some wrong: "Print" became *Kirjaudu*, which
  means "log in". A model of 4 billion parameters translated all twelve. SHL leaves out a broken
  answer, but it cannot notice a wrong word, so read the texts or use a larger model.
- SHL asks a model that thinks before its answer not to do so. If it still does, the answer may
  not fit in the limit, and the text stays untranslated.
- The engines do not tell how old a model is, so `model` must be an exact name.
- Only llama.cpp has been tried for real. The others follow their documentation and code. See
  [Testing](../development/testing.md#local-engines).

### Translation memory

The `memory` section of the same file is for MyMemory.dev, which is optional and off by
default. Set `enabled` of `private_mymemory` to `true` and put
`MYMEMORY_DEV_API_KEY` in `.env`. SHL creates the space on first use. See
[Usage](usage.md#translation-memory).

## Detecting the language

SHL detects a language when a service returns a text unchanged, to find out if the word is the
same in both languages. A program can also call
[`detect_language()`](../reference/api.md#language-detection). The services have a section of
their own, `language_detection`, in `shl-policy-config.json`:

```json
"language_detection": {
    "DetectLanguage": {
        "enabled": true,
        "priority": 1
    },
    "Gemini": {
        "enabled": true,
        "priority": 2,
        "model": "gemini-flash-lite-latest"
    }
}
```

It has only the services with which SHL can detect a language: `DetectLanguage`, `DeepL`, the same
[language models](#language-models) as in translating, and `Local`, `LibreTranslate` and
`LibreTranslateCommunity`. MyMemory, for example, has no detection. A service can detect languages without translating, or the other way round.

| Setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | `false` | Use the service. One that is off gets no texts, even if it has a key |
| `priority` | DetectLanguage 1, DeepL 2, language models from 3 on, then Local, LibreTranslate and LibreTranslateCommunity | Order, the smallest number first |
| `model` | none | For a language model: its name, or a pattern. See [Choosing the model](#choosing-the-model) |
| `min_score` | 20 | For Local, LibreTranslate and LibreTranslateCommunity: an answer with a lower score is not used. From 0 to 100 |
| `timeout` | DetectLanguage, Local and the LibreTranslate services 10, DeepL 15, Ollama and local engines 300, others 60 | Seconds to wait for an answer |
| `retry`, `retry_delay` | 2, 2.0 | How many times to try again, and the seconds between |
| `requires_env` | the key of the service | SHL skips the service if a key is missing |

- A service that does not have the target language is not asked, so it does not use the limits in
  vain. DetectLanguage, DeepL, Local and the LibreTranslate services tell their languages. A language model has no list, so it is
  always asked.
- All the services together have 30 seconds, also when `timeout` is longer. A large model on
  your own computer may need more than that when it starts. A program can give
  `detect_language()` a longer `total_timeout`.

**Files from version 0.7.0 or older** have no `language_detection` section. SHL then reads
`detection_enabled` and `detection_priority` of DetectLanguage and DeepL in `providers`, so the file
does not have to be changed. When the section exists, the old settings have no effect.

Local, LibreTranslate and LibreTranslateCommunity:

- They are the same program, and use the same addresses and keys as in translating. With `Local`
  detecting is free and has no limits, and the texts stay on your own computer.
- The server guesses a single word often wrong, and then usually gives it a small score. If the
  score is below `min_score`, SHL asks the next service. A larger `min_score` stops more
  wrong answers, but also correct ones. See the
  [measurement](../development/testing.md#how-well-libretranslate-detects-the-language).
- It gives some language even for a text in a language that it does not have. North Sami became
  Estonian with the score 100.
- LibreTranslateCommunity asks the next server only if one does not answer.
- Only the first 1,000 characters of a text are sent.

A language model:

- It gives one language, or at most three if the same text is correct in all of them, such as
  "Menu". It gives no score.
- The code is accepted only if [GLFM](https://github.com/lahtis/GLFM) has the language. Another
  script than the default one is added to it, such as in `zh-Hant`.
- Only the first 1,000 characters of a text are sent.
- The tokens of the paid services are counted in the [usage limits](#usage-limits).
- A small model makes mistakes. See the
  [measurement](../development/testing.md#how-well-a-language-model-detects-the-language).

## Usage limits

SHL counts how many characters each service translates, and stops at the limits of the
service. For ChatGPT, Gemini and Claude it counts [tokens](#costs). `shl usage` shows both:

```text
Service   Today       This month     Total  One text
deepl     1200        8400 / 500000  9100
mymemory  310 / 5000  2150           2150   max 500

According to deepl: 12400 / 1000000
```

A limit is for one day (`day`), one month (`month`), all time (`total`) or one text
(`text`, not for a language model). Set your own limits, for example to stay within a free plan, or remove a limit
with `none`:

```bash
shl usage limit deepl month 500000
```

```bash
shl usage limit mymemory day none
```

The same in Python:

```python
from shl import get_usage_stats, reset_usage, set_usage_limit

set_usage_limit("deepl", "month", 500000)
print(get_usage_stats()["deepl"]["month"])
# {'characters': 8400, 'requests': 210, 'limit': 500000}
```

### Limits of the services

SHL sets only the limits that are the same for everyone. The rest depend on your plan, so
set them yourself. Checked from the documentation of the services on 2026-12-29:

| Service | Set by SHL | Depends on your plan |
| --- | --- | --- |
| MyMemory | 5,000 characters a day, or 50,000 when `MYMEMORY_EMAIL` is in `.env`. 500 characters in one text | |
| DeepL | | The quota. `shl usage` shows it |
| Google | | 500,000 characters a month are free, and Google charges for the rest |
| Microsoft | 50,000 characters in one text | The free plan F0 has 2,000,000 characters a month, and the service refuses the rest. In the other plans you pay for what you use |
| Papago | 5,000 characters in one text | Not in the documentation. See the console of NAVER Cloud |
| Yandex | 10,000 characters in one text | You pay for what you use |
| LibreTranslate | | The server decides. libretranslate.com takes 2,000 characters in one text and has no monthly quota |
| LibreTranslate Community | | Each server decides |
| Local | | Your own server |

- With Google, a limit is worth setting, because Google does not stop when the free
  characters have been used: `shl usage limit google month 500000`
- If a service has a limit that SHL does not know, the service refuses the text, and SHL
  uses the next service at once.
- The [documentation of MyMemory](https://mymemory.translated.net/doc/spec.php) says 500
  bytes, but the service counts characters.
- Only DeepL tells the use of a key. For the others, see the web console of the service.

### Limits of DeepL

`According to deepl` is what DeepL itself tells about your key. It includes the use of the
key outside SHL, and the limit depends on your plan. `get_account_usage()` returns the
same.

When the quota of a free plan is full, DeepL refuses the texts and SHL uses the next
service, so you need no limit in SHL. In a paid plan DeepL may charge for the characters
that go over the quota. A limit in SHL stops before that:

```bash
shl usage limit deepl month 1000000
```

### How SHL counts

- When a text does not fit in a limit, SHL uses the next service. If no service is left,
  the text stays untranslated and is tried again later. With the limit `0` the service is
  not used.
- The day and the month change at midnight on your computer. The service may count them
  differently.
- A text that the service did not translate is not counted. Texts from the cache and the
  translation memory are not counted either, because they are not sent to a service.
- Only the translations of SHL are counted. If you use the same key elsewhere, or
  DetectLanguage, DeepL or LibreTranslate for detecting languages, the real use is larger. A paid
  language model is counted in both.
- `shl usage reset` starts the count from zero. The limits stay.

The limits and the counts are in `~/.config/shl/usages.sql`, a SQLite database that all
programs that use SHL share. If you delete it, SHL creates a new one with the limits of
the services.

## Audit

`shl audit` uses a language model. It has the same services as the
[translation](#language-models), but its own settings:

| Service | API key in `.env` | Where the texts go |
| --- | --- | --- |
| `Ollama` | none | They stay on this computer |
| `llama.cpp`, `LM Studio`, `vLLM`, `LocalAI`, `KoboldCpp`, `llamafile`, `SGLang` | none | They stay on this computer. See [Local engines](#local-engines) |
| `TabbyAPI` | `TABBY_API_KEY` | They stay on this computer |
| `ChatGPT` | `OPENAI_API_KEY` | To OpenAI. You pay for the tokens |
| `Gemini` | `GEMINI_API_KEY` | To Google. The price depends on your plan |
| `Claude` | `ANTHROPIC_API_KEY` | To Anthropic. You pay for the tokens |

Each one is turned on and off separately. All are off by default, and the audit never runs by
itself, only when you give the command. The settings are in the `audit` section of
`~/.config/shl/shl-policy-config.json`, beside `providers` and `memory`, and they have the same
structure as the providers:

```json
"audit": {
    "Gemini": {
        "enabled": true,
        "model": "gemini-flash-lite-latest",
        "priority": 1
    },
    "Ollama": {
        "enabled": false,
        "model": "gemma3:12b",
        "priority": 2
    }
}
```

If several services are on, the one with the smallest `priority` is used. One without its API
key is passed over. `shl audit --service Ollama` uses another one that is on. If the service
stops answering, SHL does not change to another one in the middle of an audit, because the
scores of two models cannot be compared.

| Setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | `false` | Is the service in use |
| `model` | none | Name of the model, or a pattern. See [Choosing the model](#choosing-the-model) |
| `min_score` | 80 | A translation with a lower score is flagged. From 0 to 100 |
| `group_size` | 20 | How many texts the model gets at once. It judges a text better when it sees the others |
| `sample_rate` | 1.0 | Share of the texts to audit. `0.2` audits a fifth, always the same texts |
| `suggest` | `false` | Is a correction asked for the flagged translations. `shl audit --accept` always asks for them |
| `timeout` | 300 | How many seconds to wait for the answer to one group. The first one is slow in Ollama, because it loads the model |
| `retry`, `retry_delay` | 2, 2.0 (Ollama and local engines)<br>3, 10.0 (others) | How many times to try again when the service does not answer, and the seconds between |
| `requires_env` | see above | Name of the API key in `.env` |
| `priority` | Ollama 1, ChatGPT 2, Gemini 3, Claude 4, local engines from 5 on | The smallest number is used if several services are on |

### Choosing the model

SHL has no list of models, because they change often. Ask the service what it has. This works
also before the service is on:

```bash
shl audit --models Claude
```

Then set `model` in one of two ways:

| `model` | What is used |
| --- | --- |
| An exact name | Always the same model. If the service removes it, the audit tells you and stops |
| A pattern with `*`, such as `claude-sonnet-*` | The newest model that matches. SHL asks the service at the start of every audit |

- A pattern works with ChatGPT and Claude, which tell when a model was published. Gemini, Ollama
  and the local engines do not tell it. Google has names of its own that always mean the newest model, such as
  `gemini-flash-lite-latest`.
- Use a pattern that matches only one family of models. A new model of another family can cost
  many times more. `shl audit --models` marks the model in use with `*`.
- When a pattern finds a new model, all texts are audited again, because the scores of two
  models cannot be compared. With an exact name you decide when that happens. A name such as
  `gemini-flash-lite-latest` stays the same, so the earlier scores stay too.

### Costs

`shl usage` shows the tokens of ChatGPT, Gemini and Claude, as the service has counted them. The
question, the answer and the thinking of the model are all included, both in translating and in
the audit. SHL sets no limit. Set your
own for `day`, `month` or `total`:

```bash
shl usage limit claude month 500000
```

When the limit is full, the audit stops, and translating continues with the next service. The tokens of a question are known only afterwards, so
the last one can go over the limit. SHL does not know the prices. For a hard limit in money, use
the settings of your account in the service.

### Privacy

The original texts and their contexts, and in an audit the translations, are sent to the service
that is used. Read its terms before you send texts that are not public. A
free plan can have other terms than a paid one. With Ollama and the local engines nothing leaves the computer.

### Accuracy

The model matters most. In a [measurement](../development/testing.md#how-well-the-audit-finds-errors)
a model of 30 billion parameters found 60 of 61 errors, and one of 12 billion 48 of 61.
`gemini-flash-lite-latest` found all of them. ChatGPT and Claude have not been measured.

### Files

The address of Ollama is `providers.ollama.url` in `shl-config.json`. By default it is
`http://localhost:11434`. Only an address on this computer or in the internal network is
accepted. The addresses of the other engines are in [Local engines](#local-engines).

The scores are in `~/.config/shl/audits.sql`. It has only a hash of each text and translation,
but the reasons and the suggestions of the model are saved as they are.

## Language data

The codes, names and relations of the languages come from [GLFM](https://github.com/lahtis/GLFM). Its data
comes with SHL, so nothing has to be installed. If you have GLFM, you can get newer data without waiting
for the next version of SHL:

```bash
glfm download --install
```

- SHL uses the file `languages_top20.json.gz` that GLFM has downloaded or built. It is in
  `~/.local/share/glfm/`, or in the folder that `XDG_DATA_HOME` or `GLFM_OUTPUT_DIR` tells.
- If the file is missing or damaged, or does not have all that SHL needs, SHL uses the data that came
  with it. The log tells the reason.
- Your own file is used also when a new version of SHL has newer data. Download it again, or remove it.
- The file is chosen when the program starts. `engine.reload_glfm()` chooses it again.
- If you have changed the folder in `config.toml` of GLFM, SHL does not find the file. Give the file to
  the engine with `glfm_path`.
- SHL does not download or build the data itself.

GLFM has two datasets:

| `dataset` | Languages |
| --- | --- |
| `consumer` | The living and constructed languages that are written. This is the default, and enough for most programs |
| `research` | All languages, also the extinct, historical and unwritten ones, such as Latin and Sanskrit |

To use the research dataset, download it and choose it in `~/.config/shl/shl-config.json`:

```bash
glfm download --install --tier research
```

```json
{
    "glfm": {
        "dataset": "research"
    }
}
```

The research dataset does not come with SHL. If it is missing or damaged, SHL uses the consumer dataset, and
the log tells it. That GLFM has a language does not mean that a translation service supports it.

## Language lists

SHL asks each service which languages it supports and saves the lists in `~/.cache/shl/`.
The lists are checked when the program starts:

- The lists for detecting a language are fetched when they are needed the first time, and only for
  a service that is on.
- A list that is missing is fetched at once. A service that needs a key is asked when the
  key has been set.
- A list that is older than 7 days is fetched again.
- If the service does not answer, the old list is used, and the service is asked again an
  hour later at the earliest.

To fetch all lists again, delete `languages_cache.json`, `language_detection_cache.json`
and `local_languages_cache.json`. The lists of Papago and MyMemory come
with SHL, because these services [do not tell their
languages](../development/service_languages.md).

## Cache

The `cache` section of `shl-config.json`:

| Setting | Description | Default |
|---------|-------------|---------|
| `cache_persist` | Keep the translations in a file between runs | true |
| `cache_persist_path` | The file | `~/.cache/shl/shl_cache.json` |
| `ttl` | How many seconds a translation is kept | 3600 |
| `max_size` | The largest number of translations | 10000 |

The `ttl` section has a time in seconds for each service. When a service refuses a
language pair, SHL does not ask it for that pair again until the time has passed, and uses
the next service instead. The default is 86400, which is one day.

- Local is avoided only after it has refused the pair three times.
- `0` means that the service is asked every time.
- SHL forgets the refused pairs when the program ends, or with
  `clear_unavailable_cache()`.
