# SHL Policy Editor

[SHL Policy Editor](https://codeberg.org/lahtis/shl_policy_editor) is a graphical
program for the settings of the translation services. It edits
`~/.config/shl/shl-policy-config.json`, the file that SHL reads. The editor is a
separate program: SHL works without it.

![SHL Policy Editor showing the settings of the Local service](../../img/ui-policy-editor.png)

## Installation

The editor needs Linux, GTK 4.10 or newer and Python 3.11 or newer.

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
| Detection | The services that detect the language of a text, and their order |
| Memory | The optional translation memory at MyMemory.dev |

## Choosing the translation services

1. Open the Translation view and click a service.
2. Turn on **Enabled**.
3. Drag the services into order. SHL tries the topmost one first and moves on to the
   next one if it fails.
4. Save with Ctrl+S. SHL reads the file again without a restart.

| Setting | Meaning |
| --- | --- |
| Timeout | How many seconds SHL waits for an answer |
| Retry | How many times SHL tries again |
| Retry delay | How many seconds SHL waits between the tries |
| Requires env | The API keys that the service needs. Put them in `~/.config/shl/.env` |
| Allow / Deny | What the service can do and what the policy allows. Only shown |

SHL skips a service that is enabled but whose key is missing. The editor does not
ask for keys or save them.

## Server addresses

Local and LibreTranslateCommunity have a card for the address of the server.

- **Local** uses a LibreTranslate on your own computer. Type the address and click
  **Save address**. It is saved to `providers.local.url` in
  `~/.config/shl/shl-config.json`.
- **LibreTranslateCommunity** can have several servers. SHL tries them in order.
  The list is empty at first, and SHL skips the service until you add a server. It is
  saved to `~/.config/shl/libretranslate_endpoints.json`.

These changes do not belong to the project, so Ctrl+S is not needed for them.

An address must be public and start with `https://`, or be on your own computer, such
as `http://localhost:5000`. Local accepts only the latter.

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
