# Languages of Papago and MyMemory

SHL asks the other services which languages they support. The languages of Papago and
MyMemory come from a file, `shl/data/papago_mymemory.json`. This page tells why, and how
well the file matches the services. Checked on 2026-12-29.

## Result

| | Papago | MyMemory |
| --- | --- | --- |
| Can the languages be asked from the API | No | No |
| Source of the comparison | The documentation. No key was available | The real service |
| Codes in the file | 13 | 180 |
| Result | All 13 matched | 17 codes were refused and removed. 11 languages were added |

The file stays, because there is nothing to replace it with.

MyMemory also has Latin (`la`) and Pali (`pi`). SHL knows them only with the
[research dataset](../guides/configuration.md#language-data) of GLFM.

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

Each of the 185 codes that the file had was tried with one word:

| Answer | Codes | What was done |
| --- | --- | --- |
| A text | 145 | Kept |
| Accepted, but no translation for the word | 23 | Kept |
| Refused as an invalid language | 17 | Removed. Javanese works as `jv-id` instead of `jv` |

**Removed:** `ab`, `ae`, `av`, `cr`, `cu`, `ho`, `hz`, `ik`, `jv`, `kj`, `kv`, `lu`, `na`,
`ng`, `nv`, `rm`, `za`.

**Accepted without a translation:** `aa`, `an`, `bh`, `bi`, `ce`, `ie`, `ii`, `io`, `iu`,
`kl`, `kr`, `kw`, `la`, `nd`, `ne`, `oj`, `os`, `pi`, `se`, `ty`, `ve`, `vo`, `wa`.

A text does not mean that the translation is good. Only one word was tried, and some
answers were the English word itself.

The language menu of the [website](https://mymemory.translated.net/) has 151 languages,
and 38 of them were not in the file. The 24 that gave a text for the first word were tried
with five more texts, such as "Save" and "Cancel":

- **Added, because they translated the texts:** `bem`, `ceb`, `ckb`, `crs`, `haw`, `kab`,
  `kea`, `ku`, `pap`, `tet`, `tpi`.
- **Left out, because most texts had no answer or a sentence about something else:** `bah`,
  `cop`, `fn`, `mfe`, `niu`, `pis`, `pot`, `pov`, `ppk`, `syc`, `tkl`, `tmh`, `tvl`. One
  answer was an error message in the place of the translation.
- **Left out, because they gave no translation for the first word:** `acf`, `aig`, `bjs`,
  `gcl`, `grc`, `gyn`, `jam`, `men`, `pau`, `srn`, `svc`, `vic`, `wls`, `zdj`.

The menu is not used as a source in the code. It is a part of a web page and not of the
API, it can change without notice, and the API refuses one of its codes (`rm-RO`).

### How good a match must be

MyMemory gives a match from 0 to 1 with every answer. It was measured with short texts of
user interfaces, 90 of them through SHL in 12 languages, such as Finnish, German, Arabic
and Japanese, and 50 in 10 languages that have little or no machine translation:

| Match | What it was |
| --- | --- |
| 0.86–1 | A stored translation of the same text, or nearly the same |
| 0.85 | A machine translation. The match is always the same |
| Less than 0.85 | A stored translation of another text, such as "Save" for "Save changes" |

SHL accepts an answer from 0.85 up (`MIN_MATCH` in `mymemory.py`), and otherwise uses the
next service. The 90 answers in the 12 languages were all accepted. The limit does not
remove every wrong answer: in Nepali "Update available" got the translation of "No update
available." with the match 0.87, and in Cornish "Delete file" got that of "Delete" with
0.85.

## Checking again

- **Papago:** compare the file with the table in the documentation.
- **MyMemory:** send several words with each code, such as
  `https://api.mymemory.translated.net/get?q=House&langpair=en|fi`. A refused language has
  `responseStatus` 403 in the answer. The free limit is 5,000 characters a day.
