# SHL:n ohjeet suomeksi

SHL (Self-Healing Localization) on Python-kirjasto, joka etsii ohjelman puuttuvat
tekstit, kääntää ne ja tallentaa ne JSON-tiedostoihin. Tämä sivu kertoo perusasiat.
Tarkemmat ohjeet ovat [englanniksi](../en/README.md).

## Asennus

SHL tarvitsee Pythonin version 3.10 tai uudemman.

### Pipillä

```bash
python3 -m venv venv
source venv/bin/activate
pip install self-healing-localization
```

### PPA:sta

Ubuntu 24.04:ään, Linux Mint 22:een ja uudempiin. SHL Policy Editor on samassa PPA:ssa.

```bash
sudo add-apt-repository ppa:lahtis/shl-policy-editor
sudo apt update
sudo apt install python3-shl
```

### Debian-paketista

Linux Mintiin, Ubuntuun ja Debianiin, joissa on Python 3.10 tai uudempi, esimerkiksi Linux Mint
21:een ja uudempiin.

Lataa tiedosto `python3-shl_<versio>_all.deb`
[Codebergin julkaisusivulta](https://codeberg.org/lahtis/Self_Healing_Localization/releases) ja asenna se
kansiossa, johon tallensit sen:

```bash
sudo apt install ./python3-shl_*_all.deb
```

Tämä paketti ei päivity itsestään, toisin kuin PPA:sta asennettu.

PPA ja Debian-paketti asentavat SHL:n koko järjestelmään: kirjaston, komennot `shl`, `shl-extract` ja
`shl-gui` sekä niiden ohjesivut. Virtuaaliympäristö näkee ne vain, jos se on luotu valinnalla
`--system-site-packages`.

## Peruskäyttö

```python
from shl.engine import LocalizationEngine

engine = LocalizationEngine(
    base_lang="eng",
    lang_code="fin",
    config={"m_translation_enabled": True},
)

print(engine.ui_text("greeting", "Hello!"))
```

- `base_lang` on koodissa olevien tekstien kieli. Se voi olla mikä tahansa kieli, ja se on
  pakollinen: ilman sitä SHL ei käännä mitään.
- `lang_code` on kieli, jonka käyttäjä näkee.
- `m_translation_enabled` ottaa konekäännöksen käyttöön.

Uudessa asennuksessa kaikki käännöspalvelut ovat pois päältä. Ota jokin käyttöön
tiedostossa `~/.config/shl/shl-policy-config.json`: vaihda sen kohtaan `enabled` arvo
`true`. Kun ajat ohjelman uudelleen, käännös on tiedostossa `locales/fin.json`. Voit
muokata sitä vapaasti, sillä SHL ei kirjoita valmiiden tekstien päälle.

## Asetukset

| Tiedosto | Mihin |
| --- | --- |
| `config.conf` ohjelman käynnistyskansiossa | Yhden projektin kieli ja konekäännös |
| `~/.config/shl/shl-config.json` | Samat asetukset kaikille projekteille kohdassa `general`, kielidatan paketti, palvelimien osoitteet ja välimuisti |
| `~/.config/shl/shl-policy-config.json` | Käännöspalvelut ja niiden järjestys |
| `~/.config/shl/libretranslate_endpoints.json` | LibreTranslate Communityn palvelimet |
| `~/.config/shl/glossary.sql` | Oma sanasto |
| `~/.config/shl/audits.sql` | Tieto siitä, mikä palvelu teki käännöksen, ja auditoinnin pisteet |
| `~/.config/shl/.env` | API-avaimet |

Projektin asetus voittaa yhteisen asetuksen, ja tallennettu kieli voittaa järjestelmän
kielen.

## Kielidata

Kielten koodit, nimet ja sukulaisuudet tulevat [GLFM:stä](https://github.com/lahtis/GLFM). Data tulee
SHL:n mukana, joten mitään ei tarvitse asentaa. Jos sinulla on GLFM, saat uuden datan ilman SHL:n uutta
versiota:

```bash
glfm download --install
```

- SHL käyttää tiedostoa `~/.local/share/glfm/languages_top20.json.gz`, jos GLFM on ladannut tai
  rakentanut sen. Jos tiedosto on viallinen, SHL käyttää mukanaan tulevaa dataa ja kertoo syyn lokissa.
- Oma tiedostosi on käytössä myös silloin, kun SHL:n uudessa versiossa on uudempi data. Lataa se silloin
  uudelleen tai poista se.
- SHL ei lataa eikä rakenna dataa itse.

GLFM:llä on kaksi pakettia. Oletus on `consumer`, jossa ovat elävät ja keinotekoiset kielet, joita
kirjoitetaan. Paketissa `research` ovat kaikki kielet, myös historialliset, kuten latina ja sanskrit. Lataa
se ja valitse se tiedostossa `~/.config/shl/shl-config.json`:

```bash
glfm download --install --tier research
```

```json
"glfm": {
    "dataset": "research"
}
```

Lisää [oppaassa](../en/guides/configuration.md#language-data).

## Kirjoitussuunta

Joitakin kieliä, kuten arabiaa ja hepreaa, kirjoitetaan oikealta vasemmalle. SHL kertoo suunnan, ja
ohjelma kääntää ikkunansa sen mukaan:

```python
if engine.get_direction() == "rtl":
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
```

Tulos on `"ltr"`, `"rtl"` tai `None`, jos GLFM ei tiedä suuntaa. Lisää
[oppaassa](../en/guides/usage.md#writing-direction).

## Kirjaimet, päivämäärät ja muut kielen tiedot

Ohjelma saa SHL:ltä myös muut GLFM:n tiedot kielestä:

```python
engine.get_alphabet()["letters"]        # ["a", "b", "c", ... "å", "ä", "ö"]
engine.format_date(date(2026, 12, 31))  # "31.12.2026"
engine.format_time(time(14, 5))         # "14.05"
engine.get_quotation_marks()["start"]   # "”"
```

Päivämäärä ja kellonaika tulostetaan kielen omien sääntöjen mukaan. Jos GLFM ei tiedä
kielen sääntöä, SHL käyttää kielen alueen pääkielen muotoa: eteläsaame saa Ruotsin muodon 2026-12-31. Vastaus
on `None`, jos sitäkään ei tiedetä tai jos siihen tarvitaan sana, kuten kuukauden nimi, jota GLFM:ssä ei ole.

Ohjelma voi ottaa myös pelkän säännön ja rakentaa päivämäärän itse, esimerkiksi omilla kuukausien nimillä.
`engine.get_date_rule("long")` antaa säännön (`pattern`, suomessa `d. MMMM y`) ja kertoo, onko se lainattu
alueen pääkieleltä (`is_borrowed`). 

**Kuukausien ja viikonpäivien nimet sekä AM ja PM puuttuvat GLFM:stä, joten ohjelma lisää ne itse.** Oma sana
laitetaan kirjainten paikalle puolilainausmerkkeihin, ja SHL kirjoittaa numerot:

```python
from shl.date_format import format_pattern

rule = engine.get_date_rule("full")                     # "cccc d. MMMM y"
pattern = rule.pattern.replace("cccc", "'torstai'").replace("MMMM", "'joulukuuta'")

format_pattern(pattern, date(2026, 12, 31))             # "torstai 31. joulukuuta 2026"
```

Ilman omia sanoja `format_date()` ja `format_time()` palauttavat tällaisesta muodosta arvon `None`.

Kirjaimia ei lainata koskaan, koska juuri niistä lähikielet erottaa toisistaan.

Monikoille on oma funktio. Anna sille luku ja koodin kielen muodot:

```python
text = engine.ui_plural("files", count, one="{count} file", other="{count} files")
print(text.format(count=count))   # 1 tiedosto, 5 tiedostoa
```

SHL kääntää kaikki muodot, jotka käyttäjän kieli tarvitsee: suomeen kaksi, puolaan neljä. Palvelu saa oikean
luvun, esimerkiksi "5 files", koska merkinnästä `{count}` se ei tiedä oikeaa muotoa. Tarkista silti muodot
kielitiedostosta. Lisää [oppaassa](../en/guides/usage.md#plural-forms).

Luokka `LanguageValidator` antaa kaikki tiedot mistä tahansa kielestä, myös kielen oman nimen,
välimerkit, monikkosäännöt ja sukukielet. Tyhjä vastaus tarkoittaa, ettei GLFM tiedä asiaa. Lisää
[oppaassa](../en/guides/usage.md#letters-dates-and-other-language-data).

## Käyttäjä kääntää ohjelman omalle kielelleen

Jos ohjelma ei tue käyttäjän kieltä, käyttäjä voi kääntää sen itse:

1. Käyttäjä ottaa haluamansa käännöspalvelun käyttöön.
2. Hän käynnistää ohjelman kerran lipulla, jossa on kieli, esimerkiksi `--translate fi`.
   Latausikkuna näyttää edistymisen, ja sen jälkeen ohjelma avautuu käännettynä.
3. Seuraavilla kerroilla ohjelma avautuu käännettynä ilman lippua eikä ota yhteyttä
   palveluihin. Kieli muistetaan, vaikka järjestelmän kieli olisi toinen.

SHL tarvitsee kaksi kieltä: mistä kielestä ja mihin kieleen käännetään. Lähtökielen kertoo
ohjelma (`base_lang`), ja se voi olla mikä tahansa kieli, esimerkiksi suomi tai kiina.
Kohdekielen antaa käyttäjä lipulla. Ilman lähtökieltä SHL ei käännä mitään vaan ilmoittaa
virheestä.

Lippu tehdään ohjelmaan, ei SHL:ään. Lipun takana kutsutaan funktiota `open_after_preload()`.
Asennetun ohjelman käännökset tallennetaan kansioon `~/.config/<ohjelma>/locales/`. Käsin
korjatut tekstit säilyvät. Valmis esimerkki on
[oppaassa](../en/guides/usage.md#in-a-gtk-program).

## Tekstin konteksti

Lyhyellä tekstillä voi olla monta merkitystä. "Order" on joko tilaus tai järjestys. Kerro
merkitys palvelulle lauseella:

```python
engine.ui_text("sort", "Order", context="The order in which a list is sorted.")
```

Konteksti on vapaaehtoinen, eikä sitä näytetä käyttäjälle. DeepL, Microsoft, Local ja kielimallit saavat
sen. Lisätietoja on [oppaassa](../en/guides/usage.md#context-of-a-text).

## Kielimallit

Myös kielimalli voi kääntää ohjelman tekstit. Siitä on hyötyä, kun käännöspalvelu ei tue
kieltäsi. Valittavana ovat omalla koneella toimivat Ollama ja muut
[paikalliset moottorit](../en/guides/configuration.md#local-engines), kuten llama.cpp ja
LM Studio, sekä ChatGPT, Gemini ja Claude, joille tekstit lähetetään. Esimerkiksi Gemini otetaan käyttöön tiedostossa
`~/.config/shl/shl-policy-config.json`, `providers`-osion rinnalla:

```json
"language_models": {
    "Gemini": { "enabled": true, "model": "gemini-flash-lite-latest" }
}
```

Avain `GEMINI_API_KEY` kirjoitetaan `.env`-tiedostoon. Oletuksena kielimalli kääntää vain ne
tekstit, joita käännöspalvelut eivät osaa. Pienissä kielissä se voi erehtyä pahasti. Tarkempi
ohje on [asetuksissa](../en/guides/configuration.md#language-models).

## Käännösten auditointi

Kielimalli pisteyttää valmiit käännökset ja kertoo, mitkä näyttävät vääriltä:

```bash
shl audit locales/ --base-lang en --language fi --source src/
```

Valinnalla `--accept` malli ehdottaa myös korjauksia, ja hyväksyt ne yksi kerrallaan. Ilman sitä
mikään ei muutu. Auditoijaksi voi valita omalla koneella toimivan mallin tai maksullisen
ChatGPT:n, Geminin tai Clauden, joille tekstit lähetetään. Ota haluamasi ensin
käyttöön [asetuksissa](../en/guides/configuration.md#audit). Esimerkiksi Gemini, jonka
avain `GEMINI_API_KEY` on `.env`-tiedostossa, otetaan käyttöön näin tiedostossa
`~/.config/shl/shl-policy-config.json`:

```json
"audit": {
    "Gemini": { "enabled": true, "model": "gemini-flash-lite-latest" }
}
```

Komento huomauttaa myös kirjaimista, lainausmerkeistä ja päivämääristä, jotka eivät ole kielessä
tavallisia, esimerkiksi jos suomenkielisessä tekstissä lukee 12/31/2026 eikä 31.12.2026. Huomautus ei ole aina virhe, eikä
se muuta pisteitä.

Palvelun mallit näet komennolla `shl audit --models Gemini`. Komennon ohje on
[komentorivin oppaassa](../en/guides/command_line.md#shl-audit).

## Oma sanasto

Sana, jota ei käännetä, ja oma käännös koko tekstille:

```bash
shl glossary keep Signal
```

```bash
shl glossary add "Branch" "Haara" fi
```

- Sanasto on aina päällä ja yhteinen kaikille ohjelmille, jotka käyttävät SHL:ää. `ui_text()`
  käyttää sitä vain, kun konekäännös on päällä.
- SHL ei tunnista ohjelmien nimiä itse. Lisää jokainen nimi kerran ja täsmälleen samassa
  muodossa kuin teksteissä. Moniosainen nimi kirjoitetaan lainausmerkkeihin:
  `shl glossary keep "Visual Studio Code"`.
- Kielimalli saa oman käännöksen avuksi myös pidempään tekstiin ja taivuttaa sanan. Muut palvelut
  käyttävät sitä vain, kun koko teksti on sama.
- Varo nimiä, jotka ovat myös tavallisia sanoja. Jos lisäät sanan `Files`, myös painike
  "Files" jää kääntämättä.

Sanaston voi antaa muille tiedostona:

```bash
shl glossary export sanasto-fi.json fi --author "Nimesi" --license CC0-1.0
```

```bash
shl glossary import sanasto-fi.json
```

Tuonti näyttää uudet sanat ja kysyy, ennen kuin se lisää ne. Omat käännöksesi eivät muutu.

Kielen koodin löytää englanninkielisellä nimellä, esimerkiksi inarinsaame on `smn`:

```bash
shl languages sami
```

Jos GLFM on asennettu, `glfm show smn` kertoo kielestä enemmän.

`shl glossary` näyttää sanaston. Lisää [oppaassa](../en/guides/usage.md#glossary).

## Kieli, jota mikään palvelu ei tue

SHL tukee kaikkia GLFM:n kieliä, vaikka mikään käännöspalvelu ei osaisi niitä. Esimerkiksi
inarinsaamella (`smn`) toimivat ilman palveluja:

- **Kielitiedosto:** ihminen voi kirjoittaa tekstit tiedostoon `locales/smn.json`.
- **Oma sanasto:** omat käännökset ja sanat, joita ei käännetä, kun konekäännös on päällä
  asetuksissa.
- **Sanaston jakaminen:** yksi kieltä osaava voi auttaa kaikkia muita.

Kielimalli voi yrittää kääntää mille kielelle tahansa ja saa sanaston sanat avuksi. Se yrittää
kuitenkin myös kieltä, jota se osaa huonosti, eikä SHL pysty huomaamaan sitä. Siksi kieltä
osaavan ihmisen pitää lukea tekstit.

Kun käännöspalvelu alkaa tukea kieltä, SHL löytää sen palvelun kielilistasta ilman koodin
muutoksia. Papagon ja MyMemoryn listat ovat poikkeus, koska ne tulevat SHL:n mukana. Lisää
[oppaassa](../en/guides/usage.md#a-language-that-no-service-supports).

## Komentorivi

Ohjelman tai yksittäisen tekstin voi kääntää myös komentoriviltä:

```bash
shl translate locales/ fi --source src/ --base-lang en
```

```bash
shl text "Save the file" --from en --to fi
```

Kaikki `shl`-komennot ovat suomeksi ohjesivulla:

```bash
man shl
```

Myös komennoilla `shl-extract` ja `shl-gui` on omat ohjesivut. Sivut asentuvat kirjaston mukana. Jos SHL on asennettu lähdekoodista valinnalla `-e`, sivun saa auki
lähdekoodin kansiossa komennolla `man ./man/fi/shl.1`.

## SHL Policy Editor

Käännöspalvelut ja kielimallit voi valita myös graafisella ohjelmalla. Siinä on kahdeksan
näkymää: konekäännös, kielimallit, tunnistus, auditointi, muisti, sanasto, käyttötilastot ja SHL:n
asetukset. Osa niistä puuttuu editorin versiosta 0.6.1 ja sitä vanhemmista. Lisää
[oppaassa](../en/guides/policy_editor.md).

Editorin saa vain Debian-pakettina `shl-policy-editor` tai PPA:sta. Se ei ole PyPI:ssä, joten sitä ei
voi asentaa pipillä, eikä se tule SHL:n mukana. Ubuntu 24.04:ään, Linux Mint 22:een ja uudempiin sen
saa PPA:sta näin:

```bash
sudo add-apt-repository ppa:lahtis/shl-policy-editor
sudo apt update
sudo apt install shl-policy-editor
```

## Lisää ohjeita

- [Koko opas](../en/guides/guide.md)
- [Asetukset](../en/guides/configuration.md)
- [Komentorivi](../en/guides/command_line.md)
- [API-viite](../en/reference/api.md)
- [Suunnitelmat](../en/development/roadmap.md)
