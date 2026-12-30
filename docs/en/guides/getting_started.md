# Getting started

## 1. Install

```bash
python3 -m venv venv
source venv/bin/activate
pip install self-healing-localization
```

On Ubuntu, Linux Mint and Debian you can also use the PPA or a Debian package. See the
[README](../../../README.md#installation).

## 2. Write the texts

```python
from shl.engine import LocalizationEngine

engine = LocalizationEngine(
    base_lang="eng",
    lang_code="fin",
    config={"m_translation_enabled": True},
)

print(engine.ui_text("welcome", "Welcome!"))
```

`base_lang` is the language of the texts in your code, and `lang_code` is the language
that the user sees. The first run creates the settings files in `~/.config/shl`.

## 3. Enable a translation service

Every service is off in a new installation. Set `enabled` to `true` for one of them in
`~/.config/shl/shl-policy-config.json`, or use the
[SHL Policy Editor](policy_editor.md). [Which provider should I
use?](guide.md#which-provider-should-i-use) helps to choose one.

Run the program again. The translation is now in `locales/fin.json`, and you can edit it.

## 4. Move the settings out of the code

Create `config.conf` in the folder where you start the application:

```ini
[SETTINGS]
language = fin
base_lang = eng
m_translation_enabled = true
```

```python
engine = LocalizationEngine()
```

Settings for all your projects can be in `~/.config/shl/shl-config.json`. See
[Configuration](configuration.md#language-and-translation-settings).

## 5. Change the language while the program runs

```python
engine.set_language("swe")
print(engine.ui_text("welcome", "Welcome!"))
```

## Next

- [Usage](usage.md): preloading, direct translation, prompt templates
- [Command line](command_line.md): translate a whole program at once, and check that no text is missing
