# Languages of Papago and MyMemory

SHL asks the other services which languages they support. The languages of Papago and
MyMemory come from a file, `shl/data/papago_mymemory.json`. This page tells why, and how
well the file matches the services. Checked on 2026-12-29.

## Result

| | Papago | MyMemory |
| --- | --- | --- |
| Can the languages be asked from the API | No | No |
| Source of the comparison | The documentation. No key was available | The real service, with one word for each language |
| Codes in the file | 13 | 185 |
| Does the file match | Yes, all 13 | Partly. 17 codes are refused, and at least 38 languages are missing |

The file stays, because there is nothing to replace it with. It has not been changed yet.

## Papago

The [API overview](https://api.ncloud-docs.com/docs/en/ai-naver-papagonmt) has operations
for translating, detecting a language and glossaries. None of them lists the languages.
They are only in the
[documentation of the text translation](https://api.ncloud-docs.com/docs/en/ai-naver-papagonmt-translation).

Not every pair is possible. The documentation lists these, in both directions:

| Language | With |
| --- | --- |
| `ko` | All the other 12 |
| `en` | All the others except `it` |
| `ja` | `ko`, `en`, `zh-CN`, `zh-TW`, `vi`, `th`, `id`, `fr` |
| `zh-CN` | `ko`, `en`, `ja`, `zh-TW` |

The file has only the languages, not the pairs. For another pair the documentation gives
the error `N2MT06`. SHL then uses the next service and avoids the pair for the time that
`ttl.papago` tells.

## MyMemory

The [API](https://mymemory.translated.net/doc/spec.php) has the operations `get`, `set`,
`keygen`, `import`, `status` and `subjects`. None of them lists the languages, and
addresses such as `/languages` do not exist. The service itself says: "almost all
languages supported but some may have no content".

The 185 codes of the file:

| Answer | Codes |
| --- | --- |
| A text | 145 |
| Accepted, but no translation for the word | 23 |
| Refused as an invalid language | 17 |

A text does not mean that the translation is good: only one word was tried, and some
answers were the English word itself.

**Refused:** `ab`, `ae`, `av`, `cr`, `cu`, `ho`, `hz`, `ik`, `jv`, `kj`, `kv`, `lu`, `na`, `ng`,
`nv`, `rm`, `za`. Javanese is refused as `jv` but accepted as `jv-ID`.

**Accepted without a translation:** `aa`, `an`, `bh`, `bi`, `ce`, `ie`, `ii`, `io`, `iu`, `kl`, `kr`, `kw`, `la`, `nd`,
`ne`, `oj`, `os`, `pi`, `se`, `ty`, `ve`, `vo`, `wa`.

A refused code does little harm. SHL sends one text, gets the refusal, uses the next
service and avoids the pair for the time that `ttl.mymemory` tells.

**Missing from the file.** The language menu of the
[website](https://mymemory.translated.net/) has 151 languages, and 38 of them are
not in the file. Most of them have only a three-letter code, and the file has two-letter
codes. SHL never sends texts in these languages to MyMemory.

- The API gave a text for 24: `bah-BS`, `bem-ZM`, `ceb-PH`, `ckb-IQ`, `cop-EG`, `crs-SC`, `fn-FNG`, `haw-US`,
`kab-DZ`, `kea-CV`, `ku-TR`, `mfe-MU`, `niu-NU`, `pap-CW`, `pis-SB`, `pot-US`, `pov-GW`,
`ppk-ID`, `syc-TR`, `tet-TL`, `tkl-TK`, `tmh-DZ`, `tpi-PG`, `tvl-TV`.
- The API accepted these 14, but gave no translation: `acf-LC`, `aig-AG`, `bjs-BB`, `gcl-GD`, `grc-GR`, `gyn-GY`, `jam-JM`, `men-SL`,
`pau-PW`, `srn-SR`, `svc-VC`, `vic-US`, `wls-WF`, `zdj-KM`.

The menu is not used as a source in the code. It is a part of a web page and not of the
API, it can change without notice, and the API refuses one of its codes (`rm-RO`).

## Checking again

- **Papago:** compare the file with the table in the documentation.
- **MyMemory:** send a word with each code, such as
  `https://api.mymemory.translated.net/get?q=House&langpair=en|fi`. A refused language has
  `responseStatus` 403 in the answer. The free limit is 5,000 characters a day.
