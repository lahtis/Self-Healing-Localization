# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)  
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `AGENTS.md`: the first rule for coding agents is to read the documentation before anything else.
- Documentation: another user can fetch a glossary that is shared in mymemory.dev with a key of their own, but
  cannot add to it or delete it. Tested with a second user.
  The findings have been reported to the developer of the service.
- `ui_plural()` of `LocalizationEngine` shows a text in the plural form that a number needs, and translates all
  forms of the language, such as four in Polish when the code has two. The services get a real number, such as
  "22 files", because they give a wrong form for "{count} files". `preload()`, `shl translate`, `shl sync`,
  `shl-extract` and `shl audit` know the forms.
- SHL chooses the plural form that goes with a number by the rules of the language in GLFM, such as "few" for 3
  in Polish: `get_plural_form()` of `LocalizationEngine` and `LanguageValidator`.
- SHL writes a date and a time by the rules of the language in GLFM, such as 31.12.2026 in Finnish and
  2026-12-31 in Swedish: `format_date()` and `format_time()` of `LocalizationEngine` and `LanguageValidator`.
  A language without rules of its own gets the form of the main language of its region.
- A program can also take only the rule and write the date itself: `get_date_rule()` and `get_time_rule()`.
  The rule tells if it is borrowed from the main language of the region.
- `shl audit` tells about letters, quotation marks and dates that are not usual in the language, such as
  12/31/2026 in Finnish. They come from GLFM and not from the model, and the scores do not change. With
  `--json` they are in `remarks`.
- Programs get the GLFM data of a language from `LanguageValidator`: `get_alphabet()`, `get_date_formats()`,
  `get_time_formats()`, `get_quotation_marks()`, `get_punctuation_marks()`, `get_plural_rules()`,
  `get_native_name()`, `get_scripts()`, `get_script_properties()` and `get_region_language()`. The engine has
  the first four for the active language.
- The user can choose the research dataset of GLFM, which also has the extinct and historical languages such
  as Latin. The setting is `dataset` in the `glfm` section of `shl-config.json`.
- SHL uses the GLFM data of the user, if GLFM has downloaded or built it, so new data does not need a new
  version of SHL. If the data is missing, damaged or does not have all that SHL needs, SHL uses the data
  that comes with it.
- SHL tells whether a language is written from left to right or from right to left, so that a program does
  not need a list of its own: `get_direction()` of `LocalizationEngine` and `LanguageValidator`. The
  direction comes from the script in GLFM, so `az` and `az-Arab` have a different one.
- The guides tell that the program adds the names of the months and weekdays, and AM and PM, itself.
- The README, the guides and the man pages tell about the letters, dates and remarks that come from GLFM.
- The testing page tells that the question to the model did not get better with facts from GLFM, so the
  question did not change.
- The guides, also the Finnish one, tell about the language data and the writing direction.
- `AGENTS.md` tells coding agents to look up languages with `glfm` and not from memory, and the guide
  links to the instructions of GLFM for AI assistants.
- The guide and the man pages tell about the `glfm` command, which shows more about a language than
  `shl languages` if GLFM is installed.

### Changed

- The language data is GLFM 4.1.0. It has 5,816 languages. The languages that were left out have no
  code of two letters.
- The nearest languages come from `related_languages` of GLFM, because `nearest_languages` is not in it
  any more. They are closer to what is right: the old ones compared the structures of the languages, so
  Macedonian was near Finnish. Now the first ones are Meänkieli, Kven and Karelian.
- Norwegian and Norwegian Bokmål are matched with `region_language` of GLFM.
- All related languages of GLFM are used, and not only the first 20.
- `shl-extract check` reminds of `--strict` when it finds only stale keys or conflicting defaults and
  therefore passes. The guide and the man pages tell the same.

### Removed

- `LanguageValidator.max_nearest`, because the number of the related languages comes from GLFM. The
  argument `max_nearest` of `get_fallback_chain()` works as before.

### Fixed

- The guide and the man pages told wrongly what a conflicting default of `shl-extract check` is. It is a
  text that is not the same in the code and in the file of the base language.

## [0.8.1] - 2026-12-31

### Added

- The roadmap has a plan for telling whether a language is written from right to left.
- The guide tells to use the words of a text also in its context, because the audit can otherwise blame
  a right translation. The measurement is in the testing guide.
- The roadmap has a plan for finding terms that have been translated with different words.
- The README tells that the SHL Policy Editor is available only as a Debian package or from the PPA, and
  not on PyPI.
- The packaging guide tells how to build the package of PyPI without removing the Debian packages.
- Git ignores also other files with API keys, such as `.env.local`, and the files of a Debian build.
- The README tells how to install SHL from the PPA and from the Debian package in the releases on
  Codeberg, in English and in Finnish. The package is also for Linux Mint.
- A Debian package, `python3-shl`. `scripts/build-deb.sh` builds it, and `scripts/publish-ppa.sh`
  makes the source packages of four Ubuntu series and sends them to the same PPA as the SHL Policy
  Editor. The packages are in `dist/DEBIAN/` and `dist/PPA/`.

### Fixed

- `shl-extract check --base en` finds the texts that are missing from `eng.json`. The code was compared
  with the name of the file as it was, so the check always passed. The check also fails with the exit
  code 2 when the file of the base language does not exist or the language is unknown. Before this it
  told that there were no issues. It can now fail in a continuous integration where it passed in vain.
- When a usage limit stops a translation, the error tells which limit is full. It told that the services
  had failed or timed out.
- The usage guide tells that `audits.sql` also has the reasons and suggestions of an audit as text.
- `shl languages --help` tells that the command finds one name at a time, and that the name can have
  several words, such as Northern Sami.
- When the language of the original texts is missing, the error of `shl translate`, `shl sync` and
  `shl audit` also tells how to give it in `config.conf`.
- The translations of an installed program are saved for the user also on Windows, when the folder of the
  program cannot be written, such as in Program Files. SHL now tries to write to the folder, because
  Windows always says that it is allowed. It has been tested only by imitating Windows on Linux.
- The threads that watch the settings files are stopped when a program ends. Python could crash with
  "could not acquire lock" if one of them was writing to the log at that moment.
- The folder `prompts/` is no longer made for a program that has no prompt templates.

## [0.8.0] - 2026-12-30

### Added

- Manual pages of `shl`, `shl-extract` and `shl-gui` in English and in Finnish. They are installed
  with the library, and `man shl` opens the first one.
- `shl text` translates one text from the command line. With `--json` it also tells which service made
  the translation, for scripts and AI assistants. All errors and warnings are then JSON too.
- `shl translate` translates a program into one or more languages from the command line, and
  `shl sync` adds the new texts to all the languages that the program has. With `--json` the result,
  the errors and the warnings are JSON.
- `preload()` has the option `include_base_file`, which translates also the texts that are only in the
  file of the base language.
- Local, LibreTranslate and LibreTranslateCommunity can detect the language of a text. They are off by
  default, and use the same addresses and keys as in translating. An uncertain answer, with a
  score below `min_score`, is not used, and the next service is asked.
- `shl glossary fetch` adds the words of a glossary that somebody shares in a public space of
  mymemory.dev, such as the first Sami words of the author. It asks first, checks the words and
  does not change your own translations. It needs a key of your own.
- A language model can detect the language of a text. All the services of the language models can be
  used, in the same queue with DetectLanguage and DeepL.

### Changed

- The roadmap tells what was found out about plural forms. They are left for later.
- The roadmap no longer has integrations for FastAPI and Django.
- The roadmap was checked against the code. It tells what is done and what is not in sharing glossaries,
  and no longer lists a release as a gap.
- The services that detect a language have a section of their own in `shl-policy-config.json`,
  `language_detection`. It has only the services that SHL can use for it. A file without the section
  works as before, with `detection_enabled` and `detection_priority` in `providers`.
- The language lists of the detection services are fetched when they are needed the first time, and
  only for a service that is on. They used to be fetched when a program started.
- The time for detecting a language is counted again for every try, so the tries stay
  better within `total_timeout`.
- The source package no longer takes the files of `locales/` and `prompts/`. They are made when
  SHL is used in the folder, and 0.7.0 had an empty `prompts/fi.json`.
- The `language_detection` section was tried with a file saved by the SHL Policy Editor 0.7.0. The
  result is in the testing guide.
- The roadmap no longer has proposals for the SHL Policy Editor, because they have been done.
- The guide of the SHL Policy Editor was compared with the documentation of its version 0.7.0. It has
  the present views and pictures, and tells correctly what the timeout and retry of a service mean.
- The guide has the space UUID of the public glossary of the author, with the first Sami words.
- The guide of the SHL Policy Editor tells about its Glossary and SHL settings views and about sharing
  a glossary. Fetching a shared glossary was tried with real Sami words, and the result is in the
  testing guide.
- The roadmap tells which services still have no language detection in SHL, and in which order to
  add it.
- The roadmap no longer lists the release of 0.7.0, because it is on PyPI.
- The window that a test opens with an error tells that the error is part of the test.
- `pytest --live` and `pytest --live-write` run only the tests of real services.

### Fixed

- `shl-gui --help` shows the help. It used to start translating the current folder.
- `shl-gui --cli` ends with an error code when texts are left without a translation, and tells how many.
  It used to say "Done." every time.
- `shl-gui` tells about an unknown option and a missing source folder. They used to be ignored.
- The guide said that DeepL has no free plan. It has, with a quota.
- The table of what each service can do, `provider_capabilities.py`, was checked against the official
  documentation, and 22 more values were corrected. For example, LibreTranslate has a glossary, and
  the Basic interface of Google has no formality. The sources are in `service_features.md`.
- MyMemory is no longer listed as a service that detects languages, because its API needs both
  languages. The detection settings that an old file has for it have no effect.
- A detection service that does not have the target language is not asked, so it does not use the
  limits in vain. The lists of languages were fetched but not used for this.
- A text is never sent for detecting its language to a service that is off.
  When all of them were off, SHL used the ones that had a key, such as DeepL.
- The tests stop the threads that watch the settings before they end. Otherwise a logging error
  could be shown after the results.
- The tests read the settings and the saved translations of the user, so eight of them failed if
  the language was set or a service was on. They now have an empty home folder of their own.
- The small window of `open_after_preload()` could close before the last status text was shown.

## [0.7.0] - 2026-12-30

### Added

- The configuration guide warns that a small language model can leave texts untranslated or
  translate them wrong.
- The language models of llama.cpp, LM Studio, vLLM, LocalAI, KoboldCpp, llamafile, SGLang and
  TabbyAPI can translate and audit, as those of Ollama. They are off by default. The address is
  in `shl-config.json`, such as `providers.llama_cpp.url`. Only llama.cpp has been tried with a
  real server.
- A warning tells if a service that is on in `language_models` is unknown to SHL. Earlier it was
  passed over in silence.
- The guides tell what works in a language that no translation service supports.
- `shl languages` finds the code of a language in GLFM by its English name, such as `smn` for
  Inari Sami. `LanguageValidator.search()` does the same in Python.
- `shl glossary` shows the names of the languages. If a language is unknown, it tells how to find
  the code.
- `shl glossary export` writes the words of the glossary to a JSON file that can be given to
  others, and `shl glossary import` adds the words of such a file. The import shows the new
  words and asks first, checks every row, and does not change the user's own choices.
- A language model gets the glossary translations of the words that are in a longer text, and
  inflects them. With "Vault" as "Holvi", "Move the file to the vault" becomes "Siirrä tiedosto
  holviin". In a measurement with Northern Sami this helped clearly. A new or changed word
  replaces the saved translations that a model made without it. The other translation services
  work as before.
- The testing guide tells whether words that people have translated help a language model to
  translate into Northern Sami. They helped clearly more than related languages. The
  measurement with Inari and Skolt Sami now has 702 texts.
- The testing guide tells whether related languages help a language model to translate into
  Northern Sami.
- Translation with a language model: Ollama, ChatGPT, Gemini or Claude. Each one is turned on
  separately in the new `language_models` section of `shl-policy-config.json`. By default a
  model gets the texts that the translation services could not translate. Preloading sends
  them in groups of 20. Gemini and Ollama have been measured with real texts, ChatGPT and Claude
  have not. See the testing guide.
- `shl audit` can also use ChatGPT, Gemini or Claude. Each one is turned on separately in the
  `audit` section of `shl-policy-config.json`, which has the structure of the providers. Gemini
  has been tested with a real key, ChatGPT and Claude only with simulated answers.
- `shl audit --models` shows the models of a service, and `model` can be a pattern, such as
  `claude-sonnet-*`, that means the newest model.
- The guides tell about the API keys, the privacy and the costs of the audit.
- `shl audit` tells why it tries again when a service does not answer.
- `shl usage` counts and limits the tokens of the audits.
- `shl audit --accept`: the model suggests corrections for the flagged translations, and the
  user accepts, edits or skips them one by one. An accepted one replaces the wrong translation
  also in the cache and in the translation memory.
- `shl audit`: a language model in Ollama gives scores to the translations and flags the ones
  that look wrong. It changes nothing by itself, and it is off until it is turned on in the new `audit`
  section of `shl-policy-config.json`. The address of Ollama is `providers.ollama.url` in
  `shl-config.json`. The model gets the texts in groups of 20 with their contexts. In a
  measurement with 158 translations the better model found 60 of 61 errors and flagged 2 of
  97 right translations in vain. See the testing guide.
- A new module, `shl.audit`. SHL remembers which service made each translation, and
  `get_translation_service()` of the module tells it. The information is in `~/.config/shl/audits.sql`, which has no texts, only a hash of
  each one. This is the first step of the audit in the roadmap.
- `ui_text()` and `ensure_ui_key()` have an optional `context`: a sentence that tells the
  meaning of a short text to DeepL, Microsoft and Local. `preload()` and `shl-gui` find it in
  the code. `TranslationRequest` has the same field. The translation cache and the
  translation memory keep the translations of different contexts apart.
- A test tells that DeepL uses the context of a word. The testing guide has the measurement:
  36 of 54 translations were right without a context, and 54 of 54 with a sentence about it.

### Changed

- The guide of the SHL Policy Editor tells about all six views, with new pictures.
- The roadmap tells what SHL and the SHL Policy Editor still need from each other.
- The roadmap has an idea for small languages: a language model gets the words that a person has
  translated.
- The connections to the language models moved from `shl.audit` to
  `shl.engine.translation.language_models`.
- The roadmap has a plan for the audit of translations with a language model. It stays optional
  and never runs by itself.
- The roadmap no longer lists the release on PyPI, because 0.6.0 is there.

### Fixed

- A right translation of a language model, and a correction in the audit, was refused if it had an
  invisible character that the language needs, such as the joiner in Persian or the space that
  does not break the line in French. Control characters are still refused.
- `timeout`, `retry` and `retry_delay` of the translation services in `shl-policy-config.json`
  had no effect, because the router looked for them with a wrong name.
- `shl usage limit` did not accept the language models.
- A `--live` test called the router without the language of the text.

## [0.6.0] - 2026-12-29

### Added

- A user can translate a program into a language that it does not have, when the program has
  an option for it, such as `--translate fi`. The program calls `open_after_preload()` with
  `translate_to="fi"`, or `engine.translate_to()`. The language is remembered. The program
  must give `base_lang`, because its own texts can be in any language. Also the texts that were saved in the language
  of the code are then translated. Corrected texts are kept.
- `app_name` in `LocalizationEngine`: the files of an installed program are saved in
  `~/.config/<app_name>/` when the folders of the program cannot be written.
- `PreloadEvent.problem` tells why texts were left without a translation, for example because
  no service is on. `NoServiceEnabledError` tells the same.
- `open_after_preload()` in `shl.gui.startup` for GTK programs: it shows the progress in a
  small window, translates the missing texts in the background and then opens the window of
  the program.
- `preload()` stops translating when no service answers, so that the program starts soon
  also without a network. `NoServiceAnsweredError` tells it apart from a text that could not
  be translated.
- Glossary: words that are not translated, such as the names of programs, and translations
  of your own that are used when the whole text is the same. The command is `shl glossary`.
  In Python there are `keep_word()`, `add_translation()`, `remove_from_glossary()`,
  `get_glossary()` and `get_own_translation()`, and `keep_words` in `TranslationRequest`.
  The words are in `~/.config/shl/glossary.sql`. The guide tells how to add the names of
  programs.
- The API reference is made from the docstrings with `python tools/api_reference.py`. A test
  fails when it is old, or when a public function, method or parameter has no description.
  The missing docstrings were written. The old page said that `key`, `screen` and
  `component` of a `TranslationRequest` are not sent to the services, but DeepL, Microsoft
  and Local get them.
- `shl clean` finds the language files that older versions have left, such as `fi.json`. With
  `--delete` it deletes those whose texts are all in the new file.
- `docs/en/development/service_languages.md` tells why the languages of Papago and MyMemory
  come from a file, and how well the file matches the services.
- `shl-extract` and `preload()` read the contexts of `pgettext` and `npgettext`. The key of
  `pgettext("menu", "Open")` is `menu|Open`, and only `Open` is translated.
- Usage limits: SHL counts the characters that each service translates. A service can have a
  limit for a day, a month, all time and one text. When a text does not fit, the next
  service is used. The limits that are the same in every plan, such as those of MyMemory,
  are set from the beginning. The new command `shl usage` shows the use and sets the
  limits, and tells how much of the quota of the DeepL key has been used.
  In Python there are `get_usage_stats()`, `get_account_usage()`, `set_usage_limit()` and
  `reset_usage()`. The limits and counts are in `~/.config/shl/usages.sql`.
- `config.conf` is checked in the same way as `shl-config.json`. The application's own
  settings in the same section are not reported. A wrong value no longer hides the right
  one in `shl-config.json`.
- The names and values in `shl-config.json` are checked when the file is read. A misspelled
  name is reported with the name that was probably meant. A wrong value is reported and
  ignored. The file itself is not changed.
- New documents: an API reference for the current version, a guide to the command line
  and a page in Finnish.
- All plans, known gaps and decisions are in `docs/en/development/roadmap.md`. Items that
  were already done have been left out.
- When a language has no UI texts and cannot be translated, the engine shows the
  whole UI in the nearest related GLFM language that has texts. One language is
  chosen for the whole UI, so languages are never mixed text by text. Only
  languages with the same language group and script, and nearer than the base
  language, are used.
- `LanguageValidator.get_nearest_languages()` and `Localizer.has_texts()`.
- `MemoryManager.find_translations()` finds stored translations in MyMemory.dev by
  words or by meaning, optionally only for given languages. Each result has the
  texts, languages, style, glossary, UUID and similarity.
- `MemoryManager.delete_translation()` deletes the stored translations of a text
  from MyMemory.dev, and `PrivateMyMemoryBackend.delete_memory()` deletes one
  memory by UUID. On a free MyMemory.dev plan a deletion is permanent.
- `PrivateMyMemoryBackend.delete_space()` deletes an empty MyMemory.dev space. A
  space that has memories is refused.

### Changed

- **Breaking:** the language of the texts in the program must be given, because it can be
  any language. English is no longer assumed. Without `base_lang` in the code or in
  `config.conf`, nothing is translated or saved: the program shows its own texts, and an
  error is written to the log. `base_lang` in `shl-config.json` is not used for this.
  `translate_text()`, `translate_text_with_metadata()`, `add_translation()` and
  `get_own_translation()` require `source_lang`. `shl-gui` and `shl glossary add` end with
  an error if the language is not known.
- The language list of a service is fetched again when it is older than 7 days, so SHL
  notices the languages that a service adds. If the service does not answer, the old list
  is used and the service is asked again an hour later at the earliest.
- The guides to getting started, usage and configuration, and the description of the
  structure, are rewritten for the current code. The parts that were twice in the full
  guide are there once.
- The configuration guide tells why SHL does not read `config.toml`: two files are
  enough, and support for it would drop Python 3.10.
- The README starts with the installation and the basic use, and then leads to the
  guides in `docs/en`. It also tells how to install and use the SHL Policy Editor,
  which has a guide of its own, `docs/en/guides/policy_editor.md`, and a new
  screenshot.
- In a new policy file LibreTranslate requires `LIBRETRANSLATE_API_KEY`, and is
  skipped without it. For your own server without a key, use Local, or remove the
  name from `requires_env`. Existing policy files are not changed.
- In a new installation the address of LibreTranslate is
  `https://libretranslate.com`, which requires an API key. Local uses the
  LibreTranslate on this computer. Existing settings are not changed.
- The addresses of LibreTranslate are only in `~/.config/shl`, not in the code. If
  an address is missing, the provider is skipped and the log names the setting.
  LibreTranslate no longer falls back to `libretranslate.com`, and a new
  `libretranslate_endpoints.json` has no servers. Existing files are not changed.
- The settings of a new installation are in `shl/data/default_config.json`.
- The README and the guides tell that every provider and machine translation are
  off in a new installation, and which providers have been tested.
- `pytest` calls real services only with `--live`, and changes a MyMemory.dev
  account only with `--live-write`.
- `docs/en/development/testing.md` tells which services have been verified live.
  Google, Microsoft, Papago and Yandex are mocked / parity-only.
- The code passes `ruff` and `mypy`, and `pyproject.toml` has their settings.
- `translate_text()` is declared to return `None` when a text cannot be
  translated, as it already did.
- `AGENTS.md` tells coding agents how SHL uses GLFM.
- The code has no fixed language codes or language lists, and a test keeps it so.
  The default language is in `shl/data/defaults.json`. The languages of Google
  and Yandex come from the services and need an API key. Google, Yandex, Papago
  and MyMemory decide themselves which language pairs they support.
- The language cache of an older version is completed when a provider is missing,
  and a provider that does not answer keeps its earlier languages.
- The Local provider does not need an API key.
- `sync()` copies missing texts only from the base language, so a text in a
  fallback language is never saved as a translation.
- Empty texts in a fallback language are skipped.
- Looking up a language by its ISO 639-3 code no longer scans the whole GLFM
  database.

### Removed

- `libretranslate_mirrors.py` and `local_translator_mirrors.py`, which nothing used.
- `shl/utils/config.py`, which nothing used. It read `config.json` instead of
  `shl-config.json`.
- The `glfm_lite` option of `LocalizationEngine`, which did nothing, and the choice between
  the Lite and Full databases in `LanguageValidator` (`use_lite`, `is_lite`). SHL uses
  GLFM Lite. `glfm_path` still loads another GLFM file. Code that gives `glfm_lite` or
  `use_lite` must leave it out.
- The documents of the versions 0.2.0–0.2.11, the separate lists of plans, the notes that
  other documents replace, and the images and archives that nothing used.
- The old Tkinter Policy Editor in `shl_policy_editor/` and its usage guide. The
  GTK4 Policy Editor is a project of its own: https://codeberg.org/lahtis/shl_policy_editor

### Fixed

- A word that is the same in both languages, such as `Radio`, is accepted as a translation
  when no service has another one. It was taken for a failure, so it was not saved and the
  services were asked again at every start. A text with HTML tags is still left untranslated.
- `ui_text()` no longer tries again the texts that `preload()` could not translate. When no
  service answered, the interface could stop for a long time after preloading. The next
  start of the program tries them again.
- `shl-gui` names the language file in the same way as the library, so `fi` is `fin.json`.
  Earlier it wrote `fi.json`, and the library did not see its new translations. The texts of
  the old file are copied when the new one is created. An unknown language is reported.
- `shl-gui` recognizes the base language in every form, such as `en`, `eng` and `en-GB`.
- The window of `shl-gui` lists all the texts, and not only the first 20.
- The texts of an old language file are found also when its name has capital letters or the
  default region, such as `fi-FI.json`.
- A service can no longer add HTML to a text. Before, an answer such as
  `<script>…</script>` was saved as the translation. Tags are removed when the original is
  not HTML, also when they are hidden in entities such as `&lt;`, and entities such as
  `&#39;` are turned into characters. When only markup is left, or the original is HTML, the
  answer is refused and the next service is used. Texts that have been saved are not
  changed.
- An answer of MyMemory that is the translation of another text is no longer saved. The
  match must be at least 0.85 instead of 0.1. When MyMemory has no translation, it is not
  asked again, but the next service is used at once.
- The languages of MyMemory: 17 codes that the service refuses are removed, and 11 languages
  that it translates are added, such as Cebuano, Hawaiian and Kurdish. Javanese has the
  code that the service accepts.
- The plural of `ngettext` is a text of its own. Before, it was saved as the text of the
  singular, and was not found itself. Language files that already have the wrong text are
  not corrected.
- When a service refuses a text that is too long, or the key, the next service is used at
  once. Before, the same request was sent again after a pause.
- Two programs that translated at the same time could fail with "All translation services
  failed", because they wrote the language lists through the same temporary file. All JSON
  files are now written the same safe way.
- Several programs can use the same translation cache at the same time, and they use each
  other's translations. Before, each of them removed the translations of the others.
- Translations made less than two seconds after the last save of the cache are now saved
  when the program ends.
- Several programs can use the same language files at the same time. Before, a program wrote
  the whole file from its own memory, and removed the texts that others had saved.
- Edits made by hand while a program is running are kept, and taken into use.
- Several threads can save texts and prompt templates in the same language file. Some of the
  saves failed before.
- When the language was changed while a text was being translated, the translation was saved
  in the file of the new language. It is no longer saved, and `preload()` stops.
- Several threads can translate at the same time. The refused language pairs, the search in
  GLFM, the saved translations and the language list of Local are protected with locks.
- When two threads used MyMemory.dev for the first time, the other one could save a
  translation without its space, or a second space could be created.
- Microsoft Translator is handled like the other services: SHL avoids a language pair that
  it refuses for the time in `ttl.microsoft_translator`. A network failure no longer
  leaves the whole service out, and an unexpected failure no longer stops the translation.
  In `get_unavailable_cache_stats()`, `blacklisted_microsoft_pairs` replaces
  `microsoft_unavailable`.
- The times in the `ttl` section work for Local, MyMemory, LibreTranslate, LibreTranslate
  Community, Google, Yandex and Papago. SHL now remembers the language pairs that they
  refuse. Before, most of them forgot the pair at once, and in MyMemory the time started
  again at every attempt.
- The messages with which LibreTranslate, Local, MyMemory, DeepL, Google and Yandex refuse
  a language are recognised. They were treated as other errors, and the same request was
  sent again.
- Saving a translation no longer fails when the `cache` section is missing from
  `shl-config.json`. The defaults are used.
- A missing language list is fetched at the next start. Before, a service whose key was
  added after the first start, such as DeepL, never got its list and refused every
  language.
- `reload_glfm()` reads the same GLFM file again. Before, it replaced the file given in
  `glfm_path` with the one that comes with SHL, and did not notice changes in the file.
  `preload()` had the same fault, because it reloads GLFM. If the file cannot be read, the
  data in use is kept.
- `LocalizationEngine` reads `language`, `base_lang`, `m_translation_enabled` and
  `fallback_to_base` from `config.conf` of the project and from `general` in
  `~/.config/shl/shl-config.json`, as the guides say. The project comes first, and a
  value given in the code comes before both. A saved language always comes before the
  language of the system. The engine had not read the files since 0.2.10.
- `Localizer` and `TemplateLocalizer` read the saved language from the same places in
  the same order. A comment at the end of a line in `config.conf` is not part of the
  value.
- The broken links of the documentation, and the headings, code blocks and tables of
  `docs/en/guides/guide.md`.
- HTML with punctuation or a number between tags is translated, such as
  `<p>Save <b>all</b>.</p>`. The Local provider refused the whole text.
- A label such as `Saved: {}` that a service returns unchanged is translated
  without the placeholder.
- LibreTranslate loses placeholders less often. A protected placeholder is sent as
  `X768415` instead of `{768415}`.
- LibreTranslate and LibreTranslate Community get HTML as HTML. They got it as
  plain text, so attributes such as `title` were translated.
- LibreTranslate Community can use a server on this computer, such as
  `http://localhost:5000`.
- The languages of LibreTranslate come from the configured address, not always
  from `libretranslate.com`.
- The tests run without `MYMEMORY_DEV_API_KEY`.
- The messages about a missing API key name the right file,
  `~/.config/shl/.env`.
- `LOCAL_TRANSLATOR_API_KEY` is sent to the local service. The name of the field
  is `providers.local.request.api_key_field`, by default `api_key`.
- The Local provider works when the text field has another name than `q`.
- A failed backup of a broken template file is written to the log.
- The scripts of a language are no longer mixed, such as simplified and
  traditional Chinese or Cyrillic and Latin Serbian. A script that is not the
  GLFM default has its own UI text file (`zho-Hant.json`, `srp-Latn.json`), and
  MyMemory.dev translations are not used across scripts. A provider that lacks
  the script is skipped instead of being sent the wrong code. Existing files such
  as `zho.json` stay as the default script. Another script than the default one
  is given in the language code: `zh-Hant` or `zh-Hant-TW`. Without it the GLFM
  default is used, in every region of the language.
- The guide and the comments tell the right place of the settings files,
  `~/.config/shl`, and that providers are enabled in `shl-policy-config.json`.
- A language is searched for in the GLFM database once, not for every UI text.
- Norwegian works with the codes `no`, `nor`, `nb` and `nob` in every provider
  that has Norwegian. GLFM tells that they are the same written language. DeepL
  and LibreTranslate Community refused `no` and `nor`, and Yandex refused `nb`.
- Microsoft, Google and Yandex get their own language codes instead of ISO 639-3
  codes such as `fin`.
- The Local provider works: the language codes come from the running service.
  Before, it got no codes and every translation failed.
- LibreTranslate can be used on the same computer. Its address was refused.
- Placeholders survive LibreTranslate, which changed the tokens that protect them.
- Spaces around HTML tags are kept when the texts between them are translated.
- The languages of LibreTranslate come from the service instead of a fixed list,
  which refused languages such as Swahili.
- A local service that is not running is reported as unavailable.
- The guides no longer mention `LIBRETRANSLATE_URL`, which was never read.
- A translation from the translation memory is used only if its placeholders
  and HTML tags match the source text. Otherwise the text is translated again.
- Texts with several lines are read correctly from the translation memory. Only
  the first line of each text was read, so a cut or wrong translation could be
  returned.
- The translation memory checks up to 100 search results for an exact match
  instead of 10, and accepts responses of up to 2 MB, so that long texts do not
  make the search fail.
- `glossary_id` reaches DeepL. It was ignored, and only
  `glossary={"id": ...}` worked. If both are set, `glossary_id` is used.
- The translation cache and memory keep translations made with different
  glossaries apart. A translation made without the glossary could be reused.
- Placeholders such as `{name}` are protected and checked for providers that
  accept HTML too (by default DeepL, Google, LibreTranslate, Microsoft and
  Yandex). A translation with a changed or lost placeholder could be saved.
- `style` and `style_id` always reach the translation provider. They were
  dropped unless the policy allowed HTML for the provider, and DeepL style rules
  then had no effect.

### Security

- The address of a server is checked when the connection is opened, and SHL connects to
  that same address. Before, the host name was looked up again after the check, so a
  hostile DNS server could direct a request to the internal network (DNS rebinding).
- A request to a server on this computer never goes through a proxy.

## [0.5.0] - 2026-12-28

### Added

- `AGENTS.md` with rules for coding agents.
- Tests for the GUI preload (`tests/test_gui_preload.py`) and for how missing
  UI texts are translated (`tests/test_ui_text.py`).

### Changed

- Comments, docstrings and the messages printed by the `tools/` scripts are
  now in English.
- `sync()` translates missing UI texts when machine translation is enabled.
  It used to copy the base language text. This calls the providers once for
  every missing key.
- `ensure_ui_key()` follows the same rules as `ui_text()`.
- An unsupported language pair no longer switches the engine to the base
  language. Existing translations stay visible.
- `shl-gui` runs its preload in a worker thread and saves after each
  translated key.
- Updated the GLFM Lite language database (`languages_top20.json.gz`).
- README and the guide describe filesystem behavior, and README states the
  Python 3.10+ requirement.

### Fixed

- Locale files named by older versions (`fi.json`, `lang_fi.json`) are found
  again. They are migrated to the ISO 639-3 name (`fin.json`), and the old file
  is kept.
- `Localizer()` no longer crashes when the system locale is `C` or `POSIX`, or
  when the language code is empty. It uses the base language.
- A translation that repeats a placeholder, or loses one with a custom syntax,
  is rejected instead of saved.
- `preload()` reports an unsupported language pair in its progress events, and
  the final event has the real number of missing keys.
- The test suite passes without API keys or a network connection. Tests that
  call real services are skipped when the service is not configured.
- The `shl` command no longer crashes on start. `shl version` works, and
  `shl extract` does the same as `shl-extract extract`.
- SHL's own preload hook (`shl.preloaders`) registers its features instead of
  failing with a `NameError`.
- `ui_text()` and the GUI preload no longer save the source text as a finished
  translation when translation fails. The key stays missing and is retried on
  the next run.
- A key found in the base language file no longer prevents translation.
- `en` and `eng` are treated as the same language, so English is no longer
  translated into English.
- `fallback_to_base=False` is respected.
- Fallback lookups no longer create a new `Localizer` for every missing key,
  which leaked memory.
- `shl/gui/main.py` is tracked in git, so `shl-gui` works when installed from
  a clone.
- The GTK4 install hint and the `shl-gui --cli` argument order are correct.

## [0.3.6] - 2026-10-24 Clean up 

### `config.py`

- **Added** `providers.local.request` to the default config:
  - `text_field`, `source_field`, `target_field`, `format_field`, `format_value`.
- **Moved** config files to the correct location:
  - `~/.config/shl/shl-config.json`
  - `~/.config/shl/shl-policy-config.json`
  - `~/.config/shl/.env`
  - `~/.config/shl/libretranslate_endpoints.json`
- **Moved** cache files to the correct location:
  - `~/.cache/shl/languages_cache.json`
  - `~/.cache/shl/local_languages_cache.json`
  - `~/.cache/shl/shl_cache.json`
- **Removed** leftover project-directory files (`shl-config.json`, `shl-policy-config.json`).

### `shl/engine/preload.py`

- **Added** `PreloadEvent` dataclass (frozen) for progress reporting.
- **Added** event kinds: `KIND_SCAN`, `KIND_GLFM`, `KIND_LANGUAGE`, `KIND_TRANSLATE`, `KIND_READY`.
- **Added** properties `key_total`, `phase_fraction`, `key_fraction`.
- **Purpose**: provider-independent progress reporting for the preload generator.

### `shl/engine/core.py`

- **Added** `preload()` generator to `LocalizationEngine`:
  - Step 1: scan source files (`scan_tree`, `merge_keys`).
  - Step 2: load GLFM (`reload_glfm`).
  - Step 3: load locale file and populate `en.json` (`base_localizer.save()`).
  - Step 4: translate missing keys (optional).
  - Step 5: yield `KIND_READY`.
- **Added** `base_localizer.save()` in step 3 so `en.json` is persisted before UI reads it.

### `provider_cache.py`

- **Added** atomic write: `tmp` + `fsync` + `os.replace`.
- **Added** `last_updated` field (ISO 8601, UTC).
- **Added** timestamped backup and backup restore.
- **Improved** `load_cache`: validates the `providers` key, attempts to load a backup.
- **Added** `fetch_local()` that reads from `local_languages_cache.json` without a circular import.
- **Added** `LOCAL_CACHE_FILE` constant.

### `local_translator.py`

- **Added** `PlaceholderProtector` to protect `{}` and `{name}` before LibreTranslate.
- **Added** `protector.restore()` in `_call_api` to restore placeholders.
- **Changed** `format` to `"text"` (instead of `"html"`).
- **Added** `import re`.
- **Changed** `build_request` to read field names from `providers.local.request`:
  - `text_field`, `source_field`, `target_field`, `format_field`, `format_value`.

### `processor.py`

- **Added** `_placeholders_preserved` – checks that all original placeholders survived.
- **Changed** `_process_plain` – fallback when a placeholder is lost: retry without protection, verify placeholders, return the original if needed.
- **Changed** `_process_html` – same check for HTML nodes.
- **Added** `_DEFAULT_PLACEHOLDER_PATTERN = r"\{[^{}]*\}"`.

### `router.py`

- **Changed** the `local` branch to normalize `zho` → `zh-hans` via `language_parser.get_provider_code`.
- **Changed** the `mymemory` branch to pass `_mymemory_registry` to `MyMemoryAdapter`.
- **Changed** `_accept_unchanged_translation` to accept the original text when `TranslationProcessor` returned it.

### `mymemory.py`

- **Added** `registry` parameter to `__init__`.
- **Changed** `translate` to use `self.registry` instead of `_registry`.

### `mymemory_registry.py`

- **Added** `"zh"` to `STANDARD_ISO_CODES`.

### `language_parser.py`

- **Changed** `parse()`: `input_bcp47` keeps BCP-47 input (`en-US`), otherwise uses `info["bcp47"].split("-")[0]`.

### `data/papago_mymemory.json`

- **Added** `"zh-cn"` and `"zh-tw"` to the `mymemory_iso_639_1` list.

---

## [0.3.0] - 2026-10-10

### Added
- **`shl/utils/safe_http_common.py`** — shared constants,
  `SafeHTTPError`, and DNS/response helpers used by both HTTP paths.
- **`shl/utils/safe_http.py`** — safe outbound HTTP for public
  internet endpoints. Enforces HTTPS, validates every resolved IP
  against `is_global`, follows validated redirects only, and caps
  response size.
- **`shl/utils/safe_local_http.py`** — safe HTTP for localhost and
  internal network endpoints. Uses an explicit hostname and port
  allowlist, rejects any hostname that resolves to a public IP, and
  refuses to follow redirects.
- **`shl/_version.py`** — single source of truth for the package
  version.
- **`ConfigManager.validate_config()`** — returns warnings about
  missing provider configuration. Intended to be logged at startup so
  the user sees what to enable before the first call fails.
- **`libretranslate_endpoints.json`** — user-editable endpoint list
  for LibreTranslate Community, auto-created from library defaults on
  first run.
- **Tests** — 67 unit tests for the safe HTTP layer, plus a
  `SafeHTTPError.kind` protocol guard in
  `tests/engine/errors/test_kind_protocol.py`.

### Changed
- **All translation and language detection providers now route
  outbound HTTP through `safe_urlopen`** or `safe_local_urlopen`:
  `deepl`, `googlev2`, `googlev3` (parked), `libretranslate`,
  `libretranslate_mirrors`, `libretranslate_community`, `microsoft`,
  `mymemory`, `papago`, `yandex`, `local_translator`,
  `provider_cache`, `private_mymemory`.
- **`Detection router`** now:
  - reads `status_code` from `SafeHTTPError` (falls back to `code`);
  - honors policy `retry_delay` before retrying;
  - treats an empty result as definitive, not retryable;
  - raises a clear error when no detection providers are enabled.
- **`LocalTranslatorAdapter`** uses `safe_local_urlopen` instead of
  the outbound path, so the local endpoint passes the allowlist
  rather than being rejected by `is_global`.
- **`pyproject.toml`** reads the version dynamically from
  `shl/_version.py` and requires Python 3.10+.
- **Provider base classes** (translation and detection) use Python
  3.10+ type syntax and `@staticmethod _mask_credential`.
- **Provider defaults** — all translation and detection providers
  default to `enabled: false`. First run creates a config with
  everything off; the user opts in explicitly.

### Security
- Two distinct HTTP paths with distinct security models:
  - **Outbound**: HTTPS only, public-IP-only resolution, redirect
    validation, response size limits.
  - **Local**: explicit hostname and port allowlist, no public IPs,
    no redirects.
- `SafeHTTPError.kind` values are documented and guarded by a test
  against drift with `HTTP_EXCEPTION_CODES` in the error parser.

### Fixed
- `tests/test_parser.py` — two outdated tests corrected:
  - an empty body with a 2xx status is now accepted as valid;
  - `ConnectionError` maps to `NETWORK_ERROR`, not
    `SERVICE_UNAVAILABLE`.
- `provider_cache.py` — a single unreachable or misbehaving provider
  no longer breaks the whole cache generation. Each provider fetch is
  isolated and returns a safe empty result on failure.
- Removed dead public endpoints (`translate.mentality.rip`,
  `translate.astian.org`) from LibreTranslate Community defaults.
- `libretranslate_community.py` — endpoint list is loaded at
  construction time via `load_endpoints()`, honouring the user
  override file.

### Known limitations
- Translation providers still call `urllib.request.Request` directly
  to construct requests; only the transport (opening the connection)
  is routed through `safe_urlopen`. This is intentional: `Request`
  construction is not a security boundary.
- DNS rebinding is accepted as a non-issue for hard-coded endpoints.
  See `docs/reference/pinned_https.py` for a reference implementation
  if endpoints ever become configurable.

---

## [0.2.11] - 2026-09-16 Language Detect
- Added Language detect profider to prevented failed translations. (en -> message -> fr message = Null)
- Added Language detect language cache
- Added Language detect router

## [0.2.10] - 2026-09-06 HTML Handling & Placeholder Protection

### HTML Handling
- Added HTML-aware translation handling.
- HTML content is now processed separately from plain text.
- HTML tags are protected during translation to prevent translation providers from modifying or translating the markup.
- Text nodes inside HTML are translated while preserving the original HTML structure.
- HTML handling is integrated with provider policy routing, allowing providers without native HTML support to use the protected translation path.

### Placeholder Protection
- Reworked placeholder protection to use provider-safe tokens.
- Replaced the previous private-use Unicode token format with a `{session_id_index_random}` format.
- Added reliable preservation of both named placeholders such as `{name}` and empty placeholders such as `{}`.
- Protected placeholders are restored to their exact original form after translation.
- Prevented provider-side changes such as inserted spaces or modified placeholder contents from causing validation failures.

### Cache
- Prevented failed translations (`None`) from being stored in the translation cache.
- Cache loading now ignores invalid `null` translation entries.
- Normal cache write logging was changed from warning level to informational level.

### Documentation
- Added placeholder handling guidance to the API description.
- Documented that named placeholders are recommended when possible, while empty `{}` placeholders are also supported.
- Documented that placeholders must remain unchanged during translation.

### Verification
- Verified placeholder preservation with MyMemory.
- Verified:
  - `Saved: {}` → `Gespeichert: {}`
  - `Clear the {} database` → `Löschen der {} Datenbank`
- Confirmed that the restored translation, rather than the internal protection token, is stored in the cache.



## [0.2.10] - 2026-09-05 Router Error Handling
- Updated the translation router to work with the new provider error-code handling.
- Provider adapters now normalize service-specific error responses, while the router is responsible for interpreting those errors and deciding the next action.

The router will use the error type to determine whether to:

- retry the provider,
- fall back to another translation provider,
- temporarily mark a language pair as unavailable,
- or stop immediately for permanent errors.

This keeps provider-specific error handling inside the adapters and routing decisions centralized in the router.
No changes were made to the existing provider error-code implementations.

## [v0.2.5]- no date

- Repair router provider cache, add a new policy manager and config.

## [0.2.0] - 2026-08-08 - dev log

### Added
- **GLFM (Global Language Family Mapper) integration** via `LanguageValidator` class
  - 7,900+ language database with BCP-47 tags, fallback chains, and validation
  - **GLFM Lite mode** (default): ~428 KB, 20 nearest languages for fallback
  - **Full GLFM mode**: ~925 MB, all 7,900+ languages for research and AI
- **Smart translation routing**: Automatically selects the best translation service (MyMemory or LibreTranslate) based on language pair support
- **Automatic provider fallback**: If primary service fails (rate limit, downtime, etc.), falls back to secondary service
- **LibreTranslate mirror support**: Automatic failover between multiple LibreTranslate instances
- **Comprehensive error classification**:
  - `RateLimitExceededError` - quota or rate limit exceeded
  - `ServiceUnavailableError` - service down or unreachable
  - `LanguageNotSupportedError` - language not supported by service
  - `ProviderAccessError` - access denied (banned, invalid API key)
  - `InvalidRequestError` - bad request parameters
  - `TranslationError` - base exception for all translation errors
- **Translation metadata**: `TranslationRequest` and `TranslationResult` dataclasses for future AI providers (DeepL, Google Cloud)
- **Translation cache**: MD5-based with TTL and size limit
- **Static fallback language lists** from JSON files (`data/languages/mymemory_fallback.json` and `libretranslate_fallback.json`)
- **Atomic file saves** with `.tmp` → `os.replace()` pattern
- **Dirty flag with batch saves** to reduce disk I/O
- **Language file caching** for performance
- **`ai_translation_enabled` config option** (default: `False`) to control AI translation behavior
- **`get_all_supported_languages()`** function for querying supported languages from both services
- **`get_best_provider()`** function for provider selection logic
- **`get_libretranslate_mirror_stats()`** for monitoring mirror health
- **`reload_glfm()`** method for switching between GLFM Lite and Full modes at runtime

### Changed
- **Complete architectural overhaul**: `ai_translation.py` replaced with modular `translation/` package
- **Modular provider architecture**: MyMemory and LibreTranslate as separate adapters
- **LibreTranslate default URL** changed to `https://libretranslate.com` (official instance)
- **MyMemory `/languages` endpoint removed** - replaced with static fallback list + learning from errors
- **Translation error handling** now uses specific exception types instead of generic `Exception`
- **`translate_text()`** now supports `smart_routing` parameter (default: `True`) and `max_retries`/`retry_delay` for resilience
- **`AITranslator`** is now **deprecated** - use `translate_text()` directly
- **`base_lang` parameter** changed to `Optional[str] = None` to distinguish from config.conf
- **`get_stats()`** now returns copies (not references) to prevent mutation
- **`_get_text_with_fallback()`** and **`_get_template_with_fallback()`** merged into generic `_get_with_fallback()`
- **Unified language detection** across all modules (config.conf → SHL_LANGUAGE → LANG)
- **Unified key validation** across all modules
- **Consistent None vs "" handling** across all modules
- **`LanguageValidator._find_language()`** optimized from O(n) to O(1) with ISO 639-1 index
- **Legacy file migration** (`lang_xx.json` → `xx.json`) now preserves legacy files as backups
- **Version** updated to 0.2.0

### Fixed
- GLFM fallback now properly stored as `self.glfm_fallback_chain` and used in full fallback chain
- LibreTranslate HTTP error responses now include detailed error classification
- MyMemory rate limit and quota detection now checks both HTTP status codes and response messages
- Language code normalization now uses centralized `lang_utils.py` across all modules
- Removed duplicate `_validate_key()` and `_detect_language()` implementations (DRY principle)
- Thread-safety documentation added (file locking not supported)
- `__del__` replaced with `atexit` for more reliable cleanup
- `_dirty` flag no longer reset on failed saves
- `set_language()` now saves pending changes before switching
- Translation cache now properly distinguishes between `None` (missing/empty) and `{}` (valid empty file)

### Security
- API keys are now masked in all log messages
- `.env` file loading with secure key handling

### Removed
- `ai_translation.py` (replaced with `translation/` package)
- `_normalize_lang_code()` from `ai_translation.py` (replaced with `base_language()` from `lang_utils.py`)
- `_validate_key()` duplicates from `core.py`, `localizer.py`, and `template_localizer.py`
- `_detect_language()` duplicates from `core.py`, `localizer.py`, and `template_localizer.py`
- `get_mymemory_languages()` function (replaced with static fallback list)
- Automatic legacy file deletion (files are now preserved as backups)


## [0.2.0] - 2026-07-30 - dev log

### Added
- **Smart translation routing**: Automatically selects the best translation service (MyMemory or LibreTranslate) based on language pair support
- **Automatic provider fallback**: If primary service fails (rate limit, downtime, etc.), falls back to secondary service
- **Comprehensive error classification**:
  - `RateLimitExceededError` - quota or rate limit exceeded
  - `ServiceUnavailableError` - service down or unreachable
  - `LanguageNotSupportedError` - language not supported by service
  - `ProviderAccessError` - access denied (banned, invalid API key)
  - `InvalidRequestError` - bad request parameters
  - `TranslationError` - base exception for all translation errors
- **Static fallback language lists** from JSON files (`data/languages/mymemory_fallback.json` and `libretranslate_fallback.json`)
- **MyMemory language support detection** via test translation with 24-hour cache
- **`ai_translation_enabled` config option** (default: `False`) to control AI translation behavior
- **`get_all_supported_languages()`** function for querying supported languages from both services
- **`get_best_provider()`** function for provider selection logic
- **`ProviderAccessError`** and **`InvalidRequestError`** exception classes
- **`get_mymemory_languages()`** function removed (replaced with test-based detection)

### Changed
- **LibreTranslate default URL** changed to `https://libretranslate.com` (official instance)
- **MyMemory `/languages` endpoint removed** - replaced with test-based language support detection
- **Translation error handling** now uses specific exception types instead of generic `Exception`
- **`translate_text()`** now supports `smart_routing` parameter (default: `True`) and `max_retries`/`retry_delay` for resilience
- **`AITranslator`** now uses 24-hour cache for language support detection
- **`get_supported_languages()`** now falls back to static JSON list if LibreTranslate API is unavailable
- **`ai_translation_enabled`** default changed from implicit to explicit `False`
- **`ui_text()`** now only attempts AI translation when `ai_translation_enabled=True`
- **`get_stats()`** now includes `ai_translation_enabled` status
- **Version** updated to 0.2.0

### Fixed
- GLFM fallback now properly stored as `self.glfm_fallback` and used in fallback chain
- LibreTranslate HTTP error responses now include detailed error classification
- MyMemory rate limit and quota detection now checks both HTTP status codes and response messages
- Language code normalization now uses centralized `lang_utils.py` across all modules
- Removed 6 duplicate `_validate_lang_code()` implementations (DRY principle)

### Removed
- `_normalize_lang_code()` from `ai_translation.py` (replaced with `base_language()` from `lang_utils.py`)
- `_validate_lang_code()` from `core.py`, `localizer.py`, and `template_localizer.py`
- `get_mymemory_languages()` function (replaced with test-based detection)
- `mymemory_languages` cache key (replaced with `_mymemory_support_cache`)

### Security
- API keys are now masked in all log messages
- `.env` file loading with secure key handling

---

## [0.1.7] - 2026-07-28 - Test PyPI Preview

### Added
- GLFM (Global Language Family Mapper) integration via `LanguageValidator` class
- 7,900+ language database with BCP-47 tags, fallback chains, and validation
- Region subtag support: `zh-TW`, `pt-BR` get their own files (`zh-tw.json`, `pt-br.json`)
- Dynamic language list fetching from LibreTranslate `/languages` API with 24h cache
- Environment variable support via `.env` file (no external dependencies)
- Optional MyMemory email parameter (`de`) for 30k words/day limit
- LibreTranslate `api_key` and `base_url` as optional parameters
- Detailed error messages for HTTP 403 (Forbidden) and 429 (Rate Limited)
- API key masking in logs for security
- Language code normalization: `en-US` → `en` for LibreTranslate compatibility
- `get_supported_languages()` function for querying available languages
- 11 new unit tests for language validator (106 total)

### Changed
- `_validate_lang_code()` preserves region subtags for file naming in both Localizer and TemplateLocalizer
- `_detect_language()` converts `LANG` env var to proper format (`zh_TW` → `zh-TW`)
- `translate_text()` accepts optional `libretranslate_url`, `libretranslate_api_key`, `mymemory_email`
- `AITranslator` class accepts optional configuration parameters
- Translation cache enforces max size (10,000 entries) to prevent memory issues
- All hardcoded language mappings replaced with dynamic LibreTranslate API queries
- `_normalize_lang_code()` handles Chinese subtags and region stripping
- `get_stats()` now includes `glfm_loaded` key

### Fixed
- LibreTranslate HTTP error responses now include detailed debug logging
- Language code compatibility between MyMemory (5-char) and LibreTranslate (2-char)
- `LANG` environment variable parsing for region-specific locales

---

## [0.1.6] - 2026-07-26 - Test PyPI Preview

### Added
- AI translations via MyMemory API with LibreTranslate fallback system
- Translation cache (MD5-based, configurable TTL) to reduce API calls
- Corrupted JSON file protection with automatic .bak backup creation
- Unified logging configuration (`logging_config.py`) with console and rotating file handlers
- Dynamic language switching via `set_language()` method
- Key validation: type checking, emptiness detection, whitespace normalization
- Comprehensive pytest unit tests for all core components
- `get_stats()` method for engine diagnostics and monitoring
- Automatic migration from legacy file format (`lang_xx.json` → `xx.json`)

### Changed
- File naming format changed from `lang_xx.json` to `xx.json`
- `sync()` now calls `ui_text()` for self-healing during synchronization
- `template()` now supports self-healing with default parameter and `**kwargs` variable substitution
- Base language fallback made persistent across all lookup paths
- Consistent None vs "" handling across all four core files
- `LocalizationEngine.__init__`: `lang_code` now defaults to `None` with automatic detection
- Config file support at engine level via `config` parameter
- All log messages and comments changed to English

### Fixed
- MyMemory `responseStatus` validation to detect failed translations
- Corrupted JSON handling: exceptions now logged instead of crashing

---

## [0.1.5] - 2026-01-19

### Fixed
- Fixed incorrect constructor argument usage in core engine. Internal fix, no API change.

---

## [0.1.5] - 2026-01-10

### Notes
This version focuses on stabilizing the original implementation before the architectural overhaul in 0.2.0.

- Initial release of the **Self‑Healing Localization Layer (SHL)**.
- `localizer.py`:  
  - Automatic creation of missing UI language files.  
  - Automatic creation of missing UI keys.  
  - Fallback to base language (`en`).  
  - Self‑healing behavior for all UI text lookups.

- `template_localizer.py`:  
  - Automatic creation of missing prompt template language files.  
  - Automatic copying of base template (`en.json`) when a language is missing.  
  - Automatic creation of missing template keys.  
  - Self‑healing behavior for all template lookups.

- `engine.py`:  
  - Unified high‑level interface for UI and template localization.  
  - `ensure_language()` for creating all required files for a new language.  
  - `sync()` for synchronizing all languages with the base language.  
  - Clean API for retrieving UI text and templates.

### Notes
- This version focuses on core functionality and stability.  

---

## [0.1.4] - 2026-01-18

- Project focus returned to concrete solutions to localization problems.
- The library translates the provided texts, for example from English to another language.
- Basic automatic translation engine (e.g., English -> Finnish, or any supported language)

---

## [0.1.1] - 2026-01-10

### Added
- Initial release of the Self‑Healing Localization Layer (SHL)
- `localizer.py`: Automatic creation of missing UI language files, missing UI keys, fallback to base language, self‑healing behavior
- `template_localizer.py`: Automatic creation of missing prompt template files, base template copying, missing template key creation, self‑healing behavior
- `engine.py`: Unified high‑level interface, `ensure_language()`, `sync()`, clean API for UI text and templates

### Notes
This version focuses on stabilizing the original implementation before the architectural overhaul in 0.2.0.

---

## [0.1.0] - Initial Release

### Added
- Initial release version. Basic structure existed but system was incomplete and partially broken.
