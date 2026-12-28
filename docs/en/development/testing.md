# Testing

```bash
pytest
```

A plain `pytest` does not call real services. Two options allow it:

| Option | What it runs |
| --- | --- |
| `--live` | Tests that call a real service, such as DetectLanguage |
| `--live-write` | Tests that change the MyMemory.dev account of `MYMEMORY_DEV_API_KEY` |

Do not use `--live-write` with an account that is in production use. A test that
calls a service must have the marker `live` or `live_write`.

LibreTranslate, LibreTranslate Community and Local use the same interface, so
`--live` tests all three against the LibreTranslate on `http://localhost:5000`.

## What has been verified

Status on 2026-12-28. **A mocked or parity-only service is not verified for
production use.**

| Service | Status | What was checked |
| --- | --- | --- |
| DeepL | Live | Finnish, Norwegian, Chinese in both scripts, British English, HTML and placeholders |
| Local (LibreTranslate on this computer) | Live, without a required key | The same texts. The key was checked only against a mock server |
| MyMemory | Live | One text |
| MyMemory.dev memory | Live, reading | Search. Writing was not part of this check |
| DetectLanguage | Live | 14 languages |
| LibreTranslate | Live on a local server | The same texts. A remote server that requires a key was not tried |
| LibreTranslate Community | Live on a local server | The same texts. The two public default servers do not work: one requires a key, the other redirects the request |
| Google v2 | **Mocked / parity-only** | No key was available |
| Google v3 | **Mocked / parity-only** | Not used by the router |
| Microsoft | **Mocked / parity-only** | No key was available |
| Papago | **Mocked / parity-only** | No key was available |
| Yandex | **Mocked / parity-only** | No key was available |

LibreTranslate sometimes loses a placeholder, so a text such as `Welcome {name}!`
may get no translation. In Finnish it kept the placeholder in 1 of 20 tries, in
Swedish and German in all 20. SHL refuses a translation that lacks a placeholder.

- **Live**: the real service translated the text.
- **Mocked**: a test server or a made-up response took the place of the service.
- **Parity-only**: the code before and after the type and lint clean-up of
  2026-12-28 got the same made-up responses, about 7,700 cases over all the
  services. The requests and the results were identical. This shows that the
  clean-up changed nothing. It does not show that a service accepts the
  requests, or that the code was right before.

`tests/test_api_keys_over_http.py` checks where the key of each service goes: a
header, the address or the body. The rules of its server are written from the
code of SHL, not by the services.

## Before a service is called verified

Do this by hand, with a test account or a staging server:

1. Translate a text with the real key.
2. Translate a text with a wrong key. The error must tell about the key, and the
   log must not show it.
3. For LibreTranslate, use a remote server that requires a key.
4. Update the table and its date.
