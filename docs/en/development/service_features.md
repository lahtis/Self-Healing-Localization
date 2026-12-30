# Features of the services

What the interface of each translation service can do. The same values are in
`PROVIDER_CAPABILITIES` in `shl/config/provider_capabilities.py`, and a test compares them.
Every value was read from the official documentation of the service on 2026-12-30. They were not
tried with real requests.

**Do not add or change a value from memory.** Read the documentation, and update the table, the
source and the date here. Before this check the table had 23 values that were wrong or unknown,
such as language detection in MyMemory.

| Service | html | glossary | formality | contextual_suggestions | honorific | language_detection | document_translation | website_translation | batch_translation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepL | yes | yes | yes | yes | no | yes | yes | no | yes |
| Papago | no | yes | no | no | yes | yes | yes | yes | no |
| Google | yes | no | no | no | no | yes | no | no | yes |
| LibreTranslate | yes | yes | no | no | no | yes | yes | no | yes |
| LibreTranslateCommunity | yes | yes | no | no | no | yes | yes | no | yes |
| MyMemory | no | no | no | no | no | no | no | no | no |
| MicrosoftTranslator | yes | no | no | no | no | yes | yes | no | yes |
| Yandex | yes | yes | no | no | no | yes | no | no | yes |
| DetectLanguage | no | no | no | no | no | yes | no | no | no |
| Local | yes | yes | no | no | no | yes | yes | no | yes |

- `glossary`: words and their translations can be given with a text.
- `contextual_suggestions`: a context that is not translated can be given with a text.
- `honorific`: a setting of its own for the polite forms of Korean and Japanese.
- `batch_translation`: one request can have several texts.

## What SHL uses

SHL itself does not read this table. The values are shown in the
[SHL Policy Editor](../guides/policy_editor.md), and they do not mean that SHL uses the feature.
Whether HTML is sent to a service comes from `allow` and `deny` in the policy, and the services that
detect a language are in its `language_detection` section.

SHL can detect a language with DetectLanguage, DeepL, Local, LibreTranslate,
LibreTranslateCommunity and the [language models](../guides/configuration.md#detecting-the-language). The other services that have
`language_detection` have no detection in SHL yet.

## Sources and notes

| Service | Interface | Source |
| --- | --- | --- |
| DeepL | v2 | [OpenAPI](https://developers.deepl.com/api-reference/openapi.yaml) |
| Papago | Papago Translation of Naver Cloud | [Text](https://api.ncloud-docs.com/docs/en/ai-naver-papagonmt-translation), [detection](https://api.ncloud-docs.com/docs/ai-naver-papagolanguagedetection-dect), [list of the interfaces](https://api.ncloud-docs.com/llms.txt) |
| Google | Basic (v2) | [Translate](https://cloud.google.com/translate/docs/reference/rest/v2/translate), [detect](https://cloud.google.com/translate/docs/reference/rest/v2/detect), [editions](https://cloud.google.com/translate/docs/editions) |
| LibreTranslate, LibreTranslateCommunity, Local | The same program | [Specification](https://libretranslate.com/spec), [guide](https://docs.libretranslate.com/guides/api_usage/) |
| MyMemory | `get` | [Specification](https://mymemory.translated.net/doc/spec.php) |
| MicrosoftTranslator | v3 | [Translate](https://learn.microsoft.com/en-us/azure/ai-services/translator/text-translation/reference/v3/translate), [detect](https://learn.microsoft.com/en-us/azure/ai-services/translator/text-translation/reference/v3/detect), [documents](https://learn.microsoft.com/en-us/azure/ai-services/translator/document-translation/reference/translate-document) |
| Yandex | v2 | [Definition of the interface](https://github.com/yandex-cloud/cloudapi/blob/master/yandex/cloud/ai/translate/v2/translation_service.proto) |
| DetectLanguage | v3 | [Official client](https://github.com/detectlanguage/detectlanguage-python) |

- **DeepL** has no request only for detecting. It tells the language when it translates.
- **Google** has glossaries and documents only in Advanced (v3), which SHL does not use.
- **MyMemory** needs both languages in every request. It finds languages by itself only from the
  information inside a translation memory file that is imported.
- **MicrosoftTranslator** takes a glossary only with a document, which also needs an address of its own.
  In a text a word can be fixed with markup, and Microsoft recommends that only for names.
- **Papago** has `honorific` but no setting for formality. The HTML of a text is not mentioned except
  for a tag that keeps a word untranslated. It has an interface of its own for web pages.
- **LibreTranslate** has the same features in its public specification (1.10.0) and on a server of its
  own (1.11.0). Other versions were not checked.
