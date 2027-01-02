# Structure

```text
shl/
├── engine/
│   ├── core.py                  LocalizationEngine
│   ├── localizer.py             Texts of the interface, one JSON file per language
│   ├── template_localizer.py    Prompt templates
│   ├── preload.py               Progress events of preload()
│   ├── errors/                  Turns the errors of the services into common ones
│   ├── language_detection/      Detects the language of a text
│   └── translation/
│       ├── router.py            Chooses the service and moves on when one fails
│       ├── processor.py         Sends a text to a service
│       ├── html.py              Keeps the HTML tags
│       ├── placeholder.py       Keeps placeholders such as {name}
│       ├── cache.py             Saved translations
│       ├── provider_cache.py    Languages that the services support
│       ├── glossary.py          Words that are not translated, and own translations
│       ├── glossary_file.py     The glossary as a file for others
│       ├── shared_glossary.py   A glossary that is shared in mymemory.dev
│       ├── usage_tracker.py     Counts the characters and stops at the limits
│       ├── groups.py            Translates several texts at once in preloading
│       ├── checks.py            Has a translation kept the placeholders and the tags
│       ├── memory/              Translation memory in MyMemory.dev
│       ├── language_models/     Used for translating and for the audit
│       │   ├── translator.py    The question to the model, and its answer
│       │   ├── services.py      The services, and asking about a group of texts
│       │   ├── ollama.py        Asks a model in Ollama
│       │   ├── local_engine.py  Asks llama.cpp, LM Studio, vLLM and other local engines
│       │   ├── cloud.py         Asks ChatGPT, Gemini or Claude, and counts the tokens
│       │   ├── models.py        Finds the newest model that matches a pattern
│       │   └── settings.py      The settings that every service needs
│       └── providers/           One module for each service
├── config/
│   ├── settings.py              config.conf and "general" of shl-config.json
│   ├── config.py                shl-config.json
│   ├── config_check.py          Checks the names and values in both files
│   ├── policy_manager.py        shl-policy-config.json
│   └── provider_capabilities.py What each service can do
├── audit/                       Audit of the translations
│   ├── origins.py               Which service made a translation
│   ├── texts.py                 Collects the translations and their contexts
│   ├── scoring.py               The question to the language model, and its answer
│   ├── remarks.py               Letters, quotation marks and dates that are not usual in the language
│   ├── suggestions.py           Asks for corrections and checks them
│   ├── corrections.py           Saves a correction that the user has accepted
│   ├── auditor.py               Audits the translations in groups
│   ├── settings.py              "audit" of shl-policy-config.json
│   ├── results.py               The saved scores
│   └── database.py              The database of the services and the scores
├── extract/                     shl-extract: finds the texts in the source code
├── gui/                         shl-gui: GTK 4 window
│   └── startup.py               Loads the texts before a GTK program opens its window
├── utils/                       Language codes, .env, safe HTTP connections
│   ├── language_lists.py        When the language lists of the services are fetched
│   ├── safe_http.py             Connections to public servers
│   ├── safe_local_http.py       Connections to servers on this computer
│   ├── checked_connection.py    Connects only to an address that was checked
│   ├── glfm_load_database.py    Chooses and reads the GLFM data of the user or of SHL
│   ├── user_folder.py           Folder for the files of an installed program
│   └── language_file.py         Lets several programs save the same language file
├── data/                        GLFM database, names of its datasets and default settings
├── json_output.py               The option --json of shl text, shl translate and shl sync
├── json_file.py                 Writes a JSON file at once, never a part of it
├── date_format.py               Writes a date or a time by a pattern of CLDR
├── plurals.py                   Translates the plural forms with a real number
├── plural_rules.py              Chooses the plural form of a number by the rules of CLDR
├── language_parser.py           Resolves a language code with GLFM
├── language_validator.py        Language information from GLFM
├── logging_config.py            Logging
├── manager.py                   Preloaders of applications
├── cli.py                       shl
├── audit_cli.py                 shl audit
├── clean_cli.py                 shl clean
├── glossary_cli.py              shl glossary
├── languages_cli.py             shl languages
├── text_cli.py                  shl text
├── translate_cli.py             shl translate and shl sync
└── usage_cli.py                 shl usage
debian/                          Debian package python3-shl
scripts/                         Building the Debian package and sending it to the PPA
man/                             Manual pages of the commands, in English and in fi/ in Finnish
tests/                           pytest
docs/                            Documentation
```

## What happens in `ui_text()`

1. `LocalizationEngine` looks for the key in the file of the language.
2. If the key is missing and machine translation is on, the engine asks the router for
   a translation.
3. The router looks in the glossary, in the cache and in the translation memory, if it is on. Then it
   tries the enabled services in the order of the policy.
4. The processor protects the placeholders and the HTML, and sends the text. If a word of
   the glossary is lost, it sends the text again with the word protected.
   A language model gets the text as it is, and the answer is not used if it has lost any
   of them.
5. The translation is saved to the file of the language. If every service failed,
   nothing is saved and the user sees the default text.

The files of the languages, `locales/<lang>.json` and `prompts/<lang>.json`, are created
in the application, not in the library. `prompts/` is created only when the application uses a
prompt template.
