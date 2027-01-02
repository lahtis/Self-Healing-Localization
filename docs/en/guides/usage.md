# Usage

More features of SHL. Start with [Getting started](getting_started.md) if you have not
used SHL before.

- [Texts translated before they are needed](#texts-translated-before-they-are-needed)
- [Context of a text](#context-of-a-text)
- [Synchronizing a language](#synchronizing-a-language)
- [Direct translation](#direct-translation)
- [Glossary](#glossary)
- [Which service made a translation](#which-service-made-a-translation)
- [Prompt templates](#prompt-templates)
- [Scripts and regions](#scripts-and-regions)
- [Writing direction](#writing-direction)
- [A language that no service supports](#a-language-that-no-service-supports)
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
    base_lang="eng",
    lang_code="fin",
    config={"m_translation_enabled": True},
)

for event in engine.preload(source_path=Path("src")):
    print(event.kind, event.message)
```

`preload()` is a generator: nothing happens until you go through the events. Use them
to show the progress. `event.phase_fraction` is the progress from 0.0 to 1.0.

After that `ui_text()` reads the texts from memory. It does not try again a text that could
not be translated, so the interface does not wait even if no service answers. The default
text is shown, and the next start of the program tries again. Only a text that `preload()`
does not find, such as one with a key made in the code, is translated when it is needed.

A word can be the same in both languages, such as `Radio`. SHL then asks also the other
services that are on, and saves the word if none of them has another translation. If one of
them did not answer, the word is tried again at the next start.

If two texts in a row get no answer from any service, the rest are not tried, so the start
does not take long without a network.

### In a GTK program

`open_after_preload()` shows a small window with the progress, translates the missing texts
in the background, and then opens the window of your program.

In this example the user translates the program into a language that it does not have, by
starting it once with `--translate fi`. The option belongs to the program and not to SHL. The
user must first turn on a [translation service](configuration.md).

```python
import argparse
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from shl.engine import LocalizationEngine
from shl.gui.startup import open_after_preload

FOLDER = Path(__file__).parent

# Language of the texts in this code. It can be any language, such as "fi" or "zh".
SOURCE_LANGUAGE = "en"

parser = argparse.ArgumentParser()
parser.add_argument(
    "--translate",
    metavar="LANGUAGE",
    help="translate the program into a language, such as fi",
)
options = parser.parse_args()


class Program(Gtk.Application):
    def do_activate(self):
        if options.translate:
            open_after_preload(
                self,
                create_engine=self.create_engine,
                open_window=self.open_window,
                source_path=FOLDER,
                title="My program",
                translate_to=options.translate,
            )
        else:
            self.open_window(self.create_engine())

    def create_engine(self):
        return LocalizationEngine(
            base_lang=SOURCE_LANGUAGE,
            ui_folder=str(FOLDER / "locales"),
            template_folder=str(FOLDER / "prompts"),
            config={"m_translation_enabled": False},
            app_name="my-program",
        )

    def open_window(self, engine):
        window = Gtk.ApplicationWindow(application=self, title="My program")
        window.set_child(Gtk.Label(label=engine.ui_text("open", "Open the file")))
        window.present()


Program(application_id="org.example.program").run()
```

- Without the option the program opens at once and calls no service. The option is needed
  again only when an update of the program brings new texts. The user must close the program
  first: GTK shows the window of a program that is already running, and ignores the option.
- SHL needs two languages: from which language and into which one it translates. The program
  gives the first in `base_lang`, because only it knows the language of its own texts. The
  user gives the second with the option. Without `base_lang` nothing is translated and an
  error is shown, because the texts of a Finnish program would otherwise be sent to the
  services as English.
- `translate_to` is the language, as any code that GLFM has: `fi`, `fin` or `fi-FI`. An
  unknown language is shown as an error, and the program ends. The language is remembered in
  `~/.config/my-program/`, so the program opens in it also when the language of the system
  is another one. To return to the language of the code, give it: `--translate en`.
- `translate_to` turns machine translation on for this run. It translates also the
  texts that were saved in the language of the code when the program was used without the
  option. Texts that somebody has translated or corrected are kept. If no service is on or
  none of them answers, the user is told so before the window opens.
- `app_name` is for an installed program, whose folder the user cannot write. The files are
  then saved in `~/.config/my-program/`. The languages that come with the program work as
  before, and an update adds its new texts to the files of the user.
- `create_engine` is called in a worker thread, so do not touch the widgets in it.
- `open_window` must open the window before it returns. A GTK program without windows ends.
- The progress is shown in English. To show it in another way, give `get_status`, a function
  that gets a [PreloadEvent](../reference/api.md#preloadevent) and returns a text.
- If the user closes the progress window, the program ends. The finished translations stay.

Without GTK, do the same with `engine.translate_to("fi", FOLDER)`. The engine needs
`base_lang` also here. It is a generator like
`preload()`. `problem` in the last event tells why texts were left without a translation.

## Context of a text

A short text can have several meanings: "Order" can be a purchase or the order of a list.
The service sees only the text, so tell the meaning in a sentence:

```python
engine.ui_text("sort", "Order", context="The order in which a list is sorted.")
engine.ui_text("buy", "Order", context="A button that buys the products in the cart.")
```

In Finnish DeepL translates the first as "Järjestys" and the second as "Tilaa".

- Use the words of the text also in the context. The audit blamed right translations of "Saved messages"
  when the context told only about "messages that guests have written", and not about saving. See the
  [measurement](../development/testing.md#a-context-that-misleads-the-audit).
- The context is optional, and a sentence works best. See the
  [measurement](../development/testing.md#what-a-context-does).
- It is written in the language of the texts in the code. It is not translated or shown.
- DeepL, Microsoft, Local and the [language models](configuration.md#language-models) get the
  context, and the other services only the text. DeepL, Gemini and Ollama have been tried with it. The LibreTranslate on this computer did not make use of it.
- `preload()` finds the context in the code, when it is a plain string and not a variable.
  `sync()` does not read the code, so it translates without the context.
- The same text in two contexts needs two keys. The translation cache and the translation
  memory also keep them apart.
- A text that is already in the language file is not translated again when a context is
  added. Remove the text from the file first.

## Synchronizing a language

`sync()` adds the texts of the base language that the active language does not have.
With machine translation on, it translates them. Otherwise it copies them.

```python
engine.sync()
```

It handles one language at a time. For several languages, call
`engine.set_language()` and `engine.sync()` for each. The command
[`shl sync`](command_line.md#shl-sync) does all the languages of a program at once.

## Direct translation

`translate_text()` translates one text without language files. It uses the same
services and the same order as the engine.

```python
from shl.engine.translation import translate_text

print(translate_text("Hello world", target_lang="fin", source_lang="eng"))
```

Both languages are required: into which language, and from which one. The command
[`shl text`](command_line.md#shl-text) does the same without any code.

It returns `None` when the text cannot be translated. To find out why, use
`translate_text_with_metadata()`. It raises an exception instead, and its result also
tells which service translated the text:

```python
from shl.engine.translation import TranslationError, translate_text_with_metadata

try:
    result = translate_text_with_metadata(
        "Hello world", target_lang="fin", source_lang="eng"
    )
    print(result.translated_text, result.source)
except TranslationError as error:
    print("Not translated:", error)
```

For a formal tone, a glossary or a context, give a
[TranslationRequest](../reference/api.md#translationrequest). Not every service
supports them.

## Glossary

The glossary has your own words. It is empty until you add something, and all programs
that use SHL share it. It has no switch: a word is in use as soon as it has been added,
also in the programs that are already running.

A word that is **not translated**, such as the name of a program:

```bash
shl glossary keep Signal
```

"Sign in to Signal" no longer becomes "Kirjaudu signaaliin" in Finnish. The word may be
inflected, as in "Slackiin", when the service recognizes the name. If the word is lost, SHL
translates the text again with the word protected. That uses the characters of the text
twice, and the protected word is not inflected.

SHL does not recognize the names of programs by itself, so add each name once:

- Write a name of several words in quotation marks: `shl glossary keep "Visual Studio Code"`.
- Write the name exactly as it is in the texts. `Word` does not protect "word", and it has no
  effect on "Password" or "WordPad".
- A text that has only the name stays as it is, and no service is called.
- Be careful with names that are also ordinary words. After `shl glossary keep Files` the
  button "Files" is not translated either.

An application can add its own name when it starts. Adding it again does no harm:

```python
import shl

shl.keep_word("My Application")
```

A **translation of your own**, used when the whole text is the same:

```bash
shl glossary add "Branch" "Haara" fi --from en
```

No service is called for such a text. In a longer text, such as "Create a new branch", SHL does
not replace the word, because it would not be inflected correctly. What happens depends on who
translates the text:

- A **language model** gets the words of the glossary that are in the text, and it inflects
  them. With "Vault" as "Holvi", the text "Move the file to the vault" becomes "Siirrä tiedosto
  holviin". This is meant especially for small languages: somebody who knows the language
  can translate the most important words. See the
  [measurement](../development/testing.md#do-translated-words-help-with-a-small-language).
- The other translation services do not get the words.

The model gets only the words that are in the text in the same form. "Branch" is found in "Create
a new branch" but not in "Delete the branches", so add also "Branches" if you need it. When you
add or change a word, the texts that a model has translated without it are translated again the
next time they are needed.

| Command | What it does |
| --- | --- |
| `shl glossary` | Shows the glossary. [`shl languages`](command_line.md#shl-languages) finds the code of a language |
| `shl glossary keep Signal fi` | Keeps the word only in Finnish |
| `shl glossary add "Branch" "Haara" fi --from en` | Adds a translation. `--from` is the language of the text. It can be left out if `base_lang` is in the settings |
| `shl glossary export words-fi.json fi` | Writes the words of a language [to a file](#sharing-a-glossary) |
| `shl glossary import words-fi.json` | Adds the words of a file |
| `shl glossary fetch r96Z9qkUNa` | Adds the words of a [shared glossary](#fetching-a-shared-glossary) |
| `shl glossary remove "Branch"` | Removes the word and its translations. Add a language to remove only that one |

- Upper and lower case are different also in your own translations, but not in the words that a
  language model gets.
- The glossary is used when a text is translated. In `ui_text()` and `preload()` machine
  translation must be on (`m_translation_enabled`), also for your own translations.
  `translate_text()` always uses the glossary. The prompt templates do not use it.
- It does not change the texts that are already in `locales/<lang>.json`. To translate such a text
  again, remove its key from the file.
- In Python there are [functions](../reference/api.md#glossary) for the same things.
- The glossary is in `~/.config/shl/glossary.sql`, a SQLite database.

### Sharing a glossary

Somebody who knows a language can translate the most important words and give them to others as
a file:

```bash
shl glossary export words-fi.json fi --author "Your name" --license CC0-1.0
```

The file is JSON. It has the translations of the language, and the words that are kept in it or in all
languages. Leave the language out to write everything. The author and the license are written only
if you give them, and nothing else about you or your computer is written. The command shows the
words, so check that others may see them. It does not replace an existing file.

The other person adds the words to their own glossary:

```bash
shl glossary import words-fi.json
```

- SHL shows the new words and asks before it adds them. With `--yes` it does not ask.
- Your own choices do not change. If you have translated a word in another way, or keep it as it
  is, the word in the file is not added.
- Every row is checked. A translation with the wrong placeholders or HTML tags, control
  characters or an unknown language is not added, and the command tells why.
- A word can have several meanings: "Order" is a purchase or a sequence. Share words that mean the
  same in all programs, and read the list before you add the words of others.
- Share only words that you have written yourself, or whose license allows it.

### Fetching a shared glossary

A glossary can also be in a public space of mymemory.dev. The author of SHL shares one there, with the
first words in Inari Sami and Northern Sami. Its space UUID is `r96Z9qkUNa`:

```bash
shl glossary fetch r96Z9qkUNa
```

- This has been [tested](../development/testing.md#another-user-fetches-the-glossary) with the key of another user.
  Others can read the glossary, but only its owner can change or delete it.
- You need a key of your own from mymemory.dev. Put it in `~/.config/shl/.env` as
  `MYMEMORY_DEV_API_KEY`.
- SHL shows the new words and asks before it adds them. The words are checked, and your own choices
  do not change, as when a file is added.
- To get the words that have been added later, fetch the glossary again. SHL never does it by itself.
- A translation that has been corrected is shown but not changed. Take it into use with
  `shl glossary add`, or fetch the words with the SHL Policy Editor, which asks.
- To share a glossary of your own, use the [SHL Policy Editor](policy_editor.md#glossary).

## Which service made a translation

The language file has only the texts. SHL remembers separately which service made each
translation:

```python
from shl.audit import get_translation_service

get_translation_service("Open", "Avaa", target_lang="fi", source_lang="en")  # "deepl"
```

- The answer is `None` when it is not known: the translation was written or corrected by
  hand, it came from the glossary or only from the translation memory, or it was made with
  SHL 0.6.0 or older.
- If several services have given the same translation, the last one is told.
- The information is in `~/.config/shl/audits.sql`, a SQLite database that all programs
  share. It has only a hash of each text, not the text. An [audit](configuration.md#files) also
  saves the reasons and suggestions of the model there, and they are saved as they are. If you
  delete the file, the services of the earlier translations and the scores of
  [`shl audit`](command_line.md#shl-audit) are lost, but nothing else changes.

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

## Writing direction

Some languages are written from right to left, such as Arabic and Hebrew. The engine tells the
direction of the active language, and your program turns its window by it:

```python
if engine.get_direction() == "rtl":
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
```

- The result is `"ltr"`, `"rtl"`, or `None` if GLFM does not know the direction.
- The script decides: `az` is written from left to right, and `az-Arab` from right to left.
- Ask again after `set_language()`, because the direction can change.
- It is the direction of the language, also when a text is missing and is shown in the base language.
- In a web page, the value can be used as such in the `dir` attribute.

Without an engine, use `LanguageValidator().get_direction("ar")`.

## Letters, dates and other language data

Your program can use the GLFM data of a language, for example to sort an address book under the right
letters or to show a date in the right order. The engine gives the most usual ones for the active language:

```python
engine.get_alphabet()["letters"]        # ["a", "b", "c", ... "å", "ä", "ö"]
engine.format_date(date(2026, 12, 31))  # "31.12.2026"
engine.format_time(time(14, 5))         # "14.05"
engine.get_quotation_marks()["start"]   # "”"
```

`LanguageValidator` gives everything, for any language and without an engine:

| Method | What it gives |
| --- | --- |
| `get_name()`, `get_native_name()` | The name in English, and in the language itself, such as "suomi" |
| `get_alphabet()` | `letters`, `other_letters` of foreign words and names, and `index_letters`, the headings of an alphabetical list |
| `format_date()`, `format_time()` | A [date or a time](#dates-and-times) as it is written in the language |
| `get_date_rule()`, `get_time_rule()` | The [rule](#write-the-date-yourself), if the program writes them itself |
| `get_date_formats()`, `get_time_formats()` | All own patterns of the language: `full`, `long`, `medium` and `short` |
| `get_quotation_marks()` | `start`, `end`, `inner_start` and `inner_end` |
| `get_punctuation_marks()` | The usual punctuation marks |
| `get_plural_form()` | The [plural form](#plural-forms) that goes with a number |
| `get_plural_rules()` | The rules of the plural forms, `cardinal` for amounts and `ordinal` for the order |
| `get_direction()` | The [writing direction](#writing-direction) |
| `get_scripts()`, `get_script_properties()` | The scripts, and for example whether the script has capital letters |
| `get_family()`, `get_nearest_languages()`, `get_region_language()` | The family, the relatives, and the main language of the region |
| `get_language_info()` | All fields of GLFM as they are, also those that have no method of their own |

- **An empty answer or `None` means that GLFM does not know.** It knows the letters of about 340 languages and
  the date rules of about 250. Your program must work without them.
- A region matters in the dates, and a script in the letters: `en-GB` and `en` are different, and so are
  `sr-Latn` and `sr`.
- The native name is in the default script of the language.

### Dates and times

GLFM has the rules for writing a date and a time, and SHL writes them by the rules:

```python
from datetime import date

from shl import LanguageValidator

languages = LanguageValidator()
day = date(2026, 12, 31)

languages.format_date(day, "fi")      # "31.12.2026"
languages.format_date(day, "sv")      # "2026-12-31"
languages.format_date(day, "en-GB")   # "31/12/2026"
languages.format_date(day, "en")      # "12/31/26"
```

- The third argument is `"short"`, `"medium"`, `"long"` or `"full"`. The short date has only numbers in every
  language that has a rule (in Hawaiian the month is in Roman numerals, so SHL does not write it), and the longer ones often need the name of a month.
- **A language without rules of its own gets those of the main language of its region**, because dates are
  more a custom of the country. About 4,900 of the 5,800 languages have a short date in this way. It is a
  guess, and `is_borrowed` of the [rule](#write-the-date-yourself) tells about it:

  | Language | Date | The rule is from |
  | --- | --- | --- |
  | Skolt Sami, `sms` | 31.12.2026 | Finland |
  | Southern Sami, `sma` | 2026-12-31 | Sweden |
  | Southern Sami, `sma-NO` | 31.12.2026 | Norway |

- A rule with words of another language, such as 年 in Japanese, is not borrowed. Letters are never borrowed,
  because they are what makes near languages different. `shl audit` does not blame a date by a borrowed rule.
- **The answer is `None` if SHL cannot write it.** GLFM does not know the rules of the region either, or the form
  needs a word that GLFM does not have: the name of a month or a weekday, or AM and PM of the 12-hour
  clock, as in English. Use then a form of your own, such as
  `engine.format_time(now) or now.strftime("%H:%M")`.
- The dates are in the Gregorian calendar, and the digits are 0 to 9 in every language.
- The engine uses the region of its language: with `lang_code="en-GB"` the date is 31/12/2026.

#### Write the date yourself

A program can also take only the rule and write the date itself, for example with names of months of its own:

```python
rule = languages.get_date_rule("sms", "long")

rule.pattern       # "d. MMMM y"
rule.language      # "fin"
rule.is_borrowed   # True: Skolt Sami has no rule of its own, so this is that of Finnish
```

`get_time_rule()` gives the rule of a time in the same way, and the engine has both for the active language.
The answer is `None` if no rule is known. These are the usual letters of a
[pattern](https://unicode.org/reports/tr35/tr35-dates.html#Date_Format_Patterns):

| Letter | Meaning |
| --- | --- |
| `d`, `dd` | The day: 1 or 01 |
| `M`, `MM` | The month: 2 or 02 |
| `MMM`, `MMMM` | The name of the month, short or whole |
| `y`, `yy` | The year: 2026 or 26 |
| `EEEE`, `cccc` | The name of the weekday |
| `H`, `HH` | The hour from 0 to 23 |
| `h`, `hh`, `a` | The hour from 1 to 12, and AM or PM |
| `mm`, `ss` | The minutes and the seconds |
| `'...'` | A text that is written as it is |

#### Names of the months and weekdays, AM and PM

**GLFM does not have the names of the months and the weekdays, or AM and PM, so the program adds them itself.**
Put your own word in the place of the letters, in single quotes, and let SHL write the numbers:

```python
from datetime import time

from shl.date_format import format_pattern

rule = languages.get_date_rule("fi", "full")            # "cccc d. MMMM y"
pattern = rule.pattern.replace("cccc", "'torstai'").replace("MMMM", "'joulukuuta'")
format_pattern(pattern, day)                            # "torstai 31. joulukuuta 2026"

rule = languages.get_time_rule("en")                    # "h:mm a"
pattern = rule.pattern.replace("a", "'PM'")
format_pattern(pattern, time(14, 5))                    # "2:05 PM"
```

- Without your words `format_date()` and `format_time()` return `None` for such a form.
- The words can be texts of your program, so that `ui_text()` translates them. Give them a
  [context](#context-of-a-text), because the name of a month can have another form in a date: in Finnish
  December is "joulukuu", but "joulukuuta" in a date.
- Write a quote inside a word twice: `'o''clock'`.

#### More about the rules

- `get_date_formats()` and `get_time_formats()` give all own patterns of the language at once, and never a
  borrowed one.
- `rule.numbers` is empty in nearly every language. In Hawaiian it is `M=romanlow`: the month is written in
  Roman numerals.

[`shl audit`](command_line.md#letters-quotation-marks-and-dates) uses the same data.

### Plural forms

English has two forms, "1 file" and "2 files", but Polish has four and Japanese one. Give `ui_plural()` the
number and the forms that the language of your code has:

```python
text = engine.ui_plural("files", count, one="{count} file", other="{count} files")
print(text.format(count=count))
```

SHL chooses the form, and translates the forms that the user's language needs. Each one is a text of its own in
the language file, here `locales/pol.json`:

```json
{
    "files.one": "{count} plik",
    "files.few": "{count} pliki",
    "files.many": "{count} plików",
    "files.other": "{count} pliku"
}
```

- **The services get a real number**, such as "22 files" for `few`, because they give a wrong form for "{count} files".
  SHL changes the number back to `{count}`. If the number is lost in the translation, SHL tries up to two other
  numbers, and a translation without the number is not saved.
- **Always write the number as `{count}`**, without a format such as `{count:,}`. The program fills it in, and can
  write the number as it wants. The text can also have other placeholders and a `context`, as in `ui_text()`.
- `other` is required. The others are `zero`, `one`, `two`, `few` and `many`. Give only those that the language of the
  code has.
- `one` can also be without the number, such as "One file". SHL uses it only for languages where the form means
  exactly one. In Russian the same form is used also for 21.
- Give a number with decimals as text, as it is shown: `"1.5"`. A `float` is an error, because 1 and 1.0
  can have different forms.
- If a form cannot be translated, SHL shows `other` of the same language, and then the text of the code.
- If GLFM does not know the rules of a language, SHL uses only `other`.
- `preload()`, `shl translate` and `shl sync` translate all forms beforehand. Each form is a text of its own for the
  services: Polish takes four, and Arabic six.
- **Read the forms.** A service can still be wrong. In a test with LibreTranslate the forms were mostly right in
  Finnish, Polish and Russian, but some were not. A corrected text is kept.

`get_plural_form()` tells only the name of the form, for a program that has its own texts:

```python
languages.get_plural_form(5, "fi")              # "other"
languages.get_plural_form(3, "pl")              # "few"
languages.get_plural_form(21, "ru")             # "one"
languages.get_plural_form(2, "en", "ordinal")   # "two": 2nd
```

With `ordinal` the form is for the order. The answer is `None` if GLFM does not know the rules.

## A language that no service supports

SHL supports every language in GLFM, also when no translation service does. Inari Sami (`smn`) is
an example. [`shl languages`](command_line.md#shl-languages) finds the code. These work without
any service:

- **The language file.** A person can write the texts to `locales/smn.json`, and the program uses
  them.
- **The [glossary](#glossary).** Your own translations and the kept words are used in `ui_text()`
  and `preload()`, when machine translation is on in the settings.
- **[Sharing the glossary](#sharing-a-glossary).** One person who knows the language can help all
  the others.

A [language model](configuration.md#language-models) can try any language. SHL tells it the name,
the script and the region from GLFM, and the words of the glossary that are in the text. The model
also tries a language that it knows badly, and SHL cannot notice that. In a small language the
glossary and a person who reads the texts are therefore important. In a
[measurement](../development/testing.md#do-translated-words-help-with-a-small-language) with
Northern Sami the glossary raised the score from 48.7 to 58.8, but it does not replace the reader.

The historical languages, such as Latin, are only in the research dataset of GLFM. See
[Language data](configuration.md#language-data).

When a translation service starts to support the language, SHL finds it in the
[language list](configuration.md#language-lists) of the service, and the code does not have to be
changed. The lists of Papago and MyMemory are an exception, because they come with SHL.

## Nearest language as a substitute

When the active language has no UI texts at all and cannot be translated, the
engine shows the whole UI in one related language instead. It picks the nearest
relative in GLFM (`related_languages`) that has texts in your `locales` folder. With only `est.json`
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

`LanguageValidator` reads the [GLFM data](configuration.md#language-data).

```python
from shl import LanguageValidator

languages = LanguageValidator()

print(languages.is_valid("fin"))
print(languages.get_name("fin"))
print(languages.get_bcp47("fin"))
print(languages.get_direction("fin"))
print(languages.get_native_name("fin"))
print(languages.get_date_formats("fin"))
print(languages.get_nearest_languages("fin"))
```

All methods are in [Letters, dates and other language data](#letters-dates-and-other-language-data).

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
