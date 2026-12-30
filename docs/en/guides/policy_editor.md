# SHL Policy Editor

[SHL Policy Editor](https://codeberg.org/lahtis/shl_policy_editor) is a graphical
program for the settings of the translation services and the language models. It edits
`~/.config/shl/shl-policy-config.json`, the file that SHL reads. The editor is a
separate program: SHL works without it.

![SHL Policy Editor showing the Translation view](../../img/ui-policy-editor.png)

## Installation

The editor needs Linux, GTK 4.10 or newer and Python 3.11 or newer. It is available only as a Debian
package or from the PPA, and not on PyPI.

### From the PPA

On Ubuntu 24.04 or newer and Linux Mint 22 or newer:

```bash
sudo add-apt-repository ppa:lahtis/shl-policy-editor
sudo apt update
sudo apt install shl-policy-editor
```

Start it from the menu or with `shl-policy-editor`.

### From the source code

Install GTK 4 and PyGObject from the packages of your system. On Debian and
Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0
```

Then install the editor:

```bash
git clone https://codeberg.org/lahtis/shl_policy_editor.git
cd shl_policy_editor
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
.venv/bin/shl-policy-editor
```

## Views

| View | What it is for |
| --- | --- |
| Translation | The services that translate texts, and their order |
| Language models | Ollama, ChatGPT, Gemini, Claude and [local engines](configuration.md#local-engines) as translators |
| Detection | The services that detect the language of a text, and their order |
| Audit | The language models that give scores to the finished translations |
| Memory | The optional translation memory at MyMemory.dev |
| Glossary | The [words](usage.md#glossary) that are not translated and your own translations |
| Usage statistics | How much SHL has used each service, and the limits |
| SHL settings | The cache, reloading and some other settings in `shl-config.json` |

This guide is about version 0.7.0 of the editor. Version 0.6.1 and older do not have the Language
models, Audit, Glossary, Usage statistics and SHL settings views. The settings need these versions
of SHL:

| Settings | Version of SHL |
| --- | --- |
| Language models, the audit and the local engines | 0.7.0 or newer |
| The Detection view, which uses [`language_detection`](configuration.md#detecting-the-language) | 0.8.0 or newer |
| The glossary and the usage limits | 0.6.0 or newer |

## Choosing the translation services

1. Open the Translation view and click a service.
2. Turn on **Enabled**.
3. Drag the services into order. SHL tries the topmost one first and moves on to the
   next one if it fails.
4. Save with Ctrl+S. SHL reads the file again without a restart.

| Setting | Meaning |
| --- | --- |
| Timeout | A text is not tried again after this many seconds |
| Retry | How many times a text is tried at most |
| Retry delay | How many seconds SHL waits between the tries |
| Requires env | The API keys that the service needs. Put them in `~/.config/shl/.env` |
| Allow / Deny | What the service can do and what the policy allows. Only shown |

SHL skips a service that is enabled but whose key is missing. The editor does not
ask for keys or save them. It reads the key of DeepL when you fetch its use, and the key of
mymemory.dev when you share or fetch a glossary.

## Language models

![The Language models view with the settings of Ollama](../../img/ui-policy-editor-language-models.png)

1. Open the Language models view and click a service.
2. Write the name of the model. With Ollama and the other local engines, **Fetch models** shows the
   models in a list. For the others, `shl audit --models ChatGPT` shows them.
3. Turn on **Enabled** and save with Ctrl+S.

The priority is common with the services of the Translation view, and the smallest number is
tried first. By default the models are last, so they get only the texts that the services could
not translate. The settings are explained in
[Configuration](configuration.md#language-models).

**Menu → Add → Add local engine…** takes a model on your own computer into use in one window, for
translating, detecting the language, the audit or all of them.
It has Ollama and the other [local engines](configuration.md#local-engines), such as llama.cpp and
LM Studio. SHL 0.6.0 and older have only Ollama.

## Audit

The Audit view has its own switches and settings for the same language models, so a model can be on
for the audit and off for translating. SHL uses the topmost one that is enabled and has its key. The
view only changes the settings. Run the audit with [`shl audit`](command_line.md#shl-audit).
The settings are explained in [Configuration](configuration.md#audit).

## Usage statistics

The view shows the characters, tokens and requests of each service today, this month and in
total, and how much of the limits has been used. It is empty until SHL has translated something. Your
own [limits](configuration.md#usage-limits) can be set in the view, or with `shl usage`.

For DeepL, choose your plan in the list. **Fetch use** then asks DeepL how much of the quota has been
used, also outside SHL, and updates the figures. **Reset use** starts the count from zero.

## Glossary

The view shows the words of `~/.config/shl/glossary.sql` in a table. You can search, add and remove
them, and write them to a file or add them from one. The changes are in use at once.

The whole glossary can also be shared in a **public space** of mymemory.dev:

1. Put your key in `MYMEMORY_DEV_API_KEY` in `~/.config/shl/.env`, and turn on the public space.
2. Share the glossary. Everybody who knows the space UUID can read all your words, so check that
   there is nothing secret in them. After a change, share it again.
3. Give the space UUID to others. They fetch the words with the UUID and a key of their own, see
   which ones are new, and add them. If a translation is not the same as their own, they
   choose whether to correct it.

The author of SHL shares a glossary in this public space:

| Space UUID | Languages on 2026-12-30 |
| --- | --- |
| `r96Z9qkUNa` | Inari Sami and Northern Sami, the first words |

The words can also be fetched without the editor, with
[`shl glossary fetch`](usage.md#fetching-a-shared-glossary).

SHL does not read the public space by itself. It uses the words after they have been added to the
glossary, and then without a connection. This helps most with languages that no service
[supports](usage.md#a-language-that-no-service-supports), such as Inari Sami.

## SHL settings

The view changes the cache, reloading, the time of the refused language pairs and the folder of
Yandex in `~/.config/shl/shl-config.json`. They are saved at once, and a program reads them when
it starts. The language and machine translation (`general`) are not in the view, because they belong
to the programs. See [Configuration](configuration.md#language-and-translation-settings).

## Server addresses

Local, Ollama and LibreTranslateCommunity have a card for the address of the server.

- **Local** uses a LibreTranslate on your own computer. Type the address and click
  **Save address**. It is saved to `providers.local.url` in
  `~/.config/shl/shl-config.json`.
- **Ollama** has the same card in the Language models, Detection and Audit views. The address is saved to
  `providers.ollama.url` in the same file. If it is empty, SHL uses `http://localhost:11434`.
  The other local engines have a card too, and their own
  [settings](configuration.md#local-engines) for the address.
- **LibreTranslateCommunity** can have several servers. SHL tries them in order.
  The list is empty at first, and SHL skips the service until you add a server. It is
  saved to `~/.config/shl/libretranslate_endpoints.json`.

These changes do not belong to the project, so Ctrl+S is not needed for them.

An address must be public and start with `https://`, or be on your own computer, such
as `http://localhost:5000`. Local, Ollama and the other local engines accept only the latter.

## Projects

A project is one policy file. SHL reads only
`~/.config/shl/shl-policy-config.json`, so save the settings there when you want SHL to
use them.

| Key | Action |
| --- | --- |
| Ctrl+N | New project |
| Ctrl+O | Open a project |
| Ctrl+S | Save |
| Ctrl+Shift+S | Save to another file |
| Ctrl+R | Read the file again |

A dot (●) in the title bar means that there are unsaved changes.

## Settings and help

The theme, font size and language of the editor are in its settings. The interface is
in English and Finnish. The program has its own help, which tells about every view.

## See also

- [Configuration](configuration.md): API keys and the settings files
- [SHL Guide](guide.md)
