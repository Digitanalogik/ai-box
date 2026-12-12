# AI Agent Sandbox · riippumaton katselmus 4846e9c

**13.12.2026 · Qwen voi jatkaa nykyisellä haaralla. Pidä yhdistäminen masteriin ja oikean agentin käyttö vielä suljettuina.**

Qwen täytti edellisen katselmuksen mitattavat ehdot. Aiempi työnjakovirhe korjaantui kaikissa 33 kokeessa. Seuraava korjaus kohdistuu kahteen kysymykseen. Säilyykö kriittisen havainnon pysäytyspäätös ristiriitatilanteessa? Voiko jo pidätetty tai puutteellisesti dokumentoitu ajo päästä myöhemmin tarkastukseen? Löysin tapaukset, joissa pysäytys lieveni ja tarkastuslupa syntyi liian aikaisin. Yhdessäkään kokeessa ei viety tai julkaistu artefaktia.

## 1. Anna nämä tehtävät nyt

| Tekijä | Ensimmäinen toimitus | Milloin tulos tarkastetaan |
|---|---|---|
| Qwen4-35B-A3B | **Q1**. Korjaa päätösten pysyvyys, jonon kirjoitus ja palautus. Kolme pientä committia yhdelle nykyiselle haaralle. | Uusi nimetty Git-bundle heti Q1:n jälkeen. P5 jää tunnistetuksi Q2-työksi. |
| Claude Opus 5.5 | **C1**. Riippumaton 0.6-esikokeen testistö ja korjausehdotus, gVisorin VM-tunnisteet, viimeisen tapahtuman todennus ja koesuunnitelma. | Erillinen ZIP ja rajattu muutosehdotus. Saa aloittaa heti samasta versiosta. |
| Omistaja ja integraatiokatselmus | Arvioi Q1:n toistettavuus ja C1:n ehdotukset erillään. Varmista virtuaalikoneen ja hyväksytyn runsc-version saatavuus. | Ennen pysyvän isäntätilan yhdistämistä ja ennen ensimmäistä todellista näkyvyyskoetta. |

Q1, Q2 ja C1 ovat tämän katselmuksen työpaketteja. Git-projektin tunnisteet ja päätökset pysyvät samoina. Qwen on ainoa varsinaisen kehityshaaran kirjoittaja. Claude tekee työnsä omassa jäljennöksessään. Yhteistä etäpalvelua tai kolmea rinnakkaista työpuuta ei tarvita.

### Qwenin käynnistys

Tallenna `AI-Agent-Sandbox-4846e9c-Qwen.zip` projektin ylähakemistoon. Nämä komennot purkavat tarkistuspaketin Gitin ohittamaan hakemistoon. Ne eivät vaihda haaraa tai korvaa lähdetiedostoja.

```bash
(
  set -e
  cd ~/Code/AI/Sandbox/agent-sandbox-v0.3.0
  test "$(git branch --show-current)" = feature/qwen4-local-receiver
  test "$(git rev-parse HEAD)" = 4846e9cddc473de1a163016d86ddf611359873b3
  test ! -e out/review-4846e9c
  unzip -n ../AI-Agent-Sandbox-4846e9c-Qwen.zip -d out
  (cd out/review-4846e9c && sha256sum -c SHA256SUMS)
  git status --short --branch
)
```

Anna Qwenille tämä viesti.

> Read @out/review-4846e9c/QWEN_NEXT.md and complete Q1 on the current branch. Run the independent checks from the repository root. Deliver the local branch bundle and stop for review before Q2.

### Clauden käynnistys

Lähetä `AI-Agent-Sandbox-4846e9c-Claude.zip`. Se sisältää tarkastetun lähdepuun, esikokeen diagnostiikan ja oman ohjeen. Anna Claudelle tämä viesti.

> Read CLAUDE_NEXT.md and complete C1 in your own disposable copy. Return the independent tests, candidate patch, measured results and VM experiment card. Qwen is working on the receiver separately.

## 2. Mitä pystyin toistamaan?

Toimituksen tunniste on `4846e9cddc473de1a163016d86ddf611359873b3`. Tiedostokoko 105 793 tavua ja SHA-256 `8d49abaf65aaf0870efb6801d5baf09970f3eccfb5a1b7566176df2048e225cf` täsmäävät sekä konsolisi että Qwenin koko tiivisteeseen. Clauden raportin lyhennetty tiiviste täsmää näiltä osin. Bundlessa on yksi haaraviite, seitsemän committia ja täysi paikallinen historia. `git bundle verify`, puhdas klooni ja `git fsck --full --strict` onnistuivat.

| Commit | Projektin oma sarja | Edellisen katselmuksen samat 26 tarkistusta |
|---|---:|---:|
| `0884d58` | 82/82 | 9/26 |
| `315de56` | 94/94 | 19/26 |
| `38f35f7` | 99/99 | 22/26 |
| **`4846e9c`** | **106/106** | **26/26** |

Kolmen uuden commitin erotus on kolme tiedostoa ja +574/−30 riviä. Viimeisen commitin +231/−22 täsmää Qwenin raporttiin. Alkuperäiset 82 testiä säilyivät muuttumattomina ja menivät läpi erikseen uudella toteutuksella. Käytössä oli Linux x86-64 6.18.64, bubblewrap 0.12.0, Python 3.12.16 ja jsonschema 4.26.0 tavallisen käyttäjän oikeuksilla. Yksittäistä kehitysaikaista jumitusta tai alkuperäistä työasemaa ei voi todentaa bundlesta.

### Oikean vastaanotinkoodin ja tavallisen laboratorion ero

`make verify` käyttää kiinteää C-koetta ja suoraan `Session`-luokkaa. Erillinen `receiver_review_0884d58.py --lab` käyttää samaa koetta ja kytkee siihen `TrustedReceiver`-luokan, levykirjauksen ja oikean `HostGate.request`-kutsun. Kukin yritys saa oman simuloidun isännän. Uusi työ tarkistetaan pelkällä tunnisteella. Kaikki yritykset ilmoittavat tarkoituksella puutteellisesta havaintokyvystä.

| Vastaanottimen koesarja | `0884d58` | `4846e9c` | Alkuperäinen Git-historia + muutokset |
|---|---:|---:|---:|
| Tallennetut / tuotetut havainnot | 122/122 | 122/122 | 122/122 |
| Välitetyt EPERM-kiellot / muutokset | 20 / 1 | 20 / 1 | 20 / 1 |
| HOLD / STOP | 31 / 2 | 31 / 2 | 31 / 2 |
| Oikein sidotut yritykset | 33/33 | 33/33 | 33/33 |
| AS-090 ja sulkupyyntö | 33/33 | 33/33 | 33/33 |
| Portti tosiasiallisesti suljettu | 0/33 | **33/33** | **33/33** |
| Uusi tunniste hyväksytty | 33 | **0** | **0** |

Tavallisen laboratorion suurimmat ilmoituksesta paikalliseen päätökseen mitatut viiveet olivat 3,436 ms ja 15,108 ms kahdessa erillisessä ajossa. Niiden ero ei todista koodin suorituskykymuutosta. Toimeenpanijan estokuittaus, luonnollisen EROFS-paluuarvon tunnistus ja todellinen karanteeni puuttuvat edelleen. D6:n 250 ms:n p99-arvoa ei ole mitattu.

## 3. Miksi en vielä yhdistäisi muutoksia?

### Uudet rajatapaukset

Lisäsin 12 itsenäistä tarkistusta. Neljä vertailukoetta meni läpi ja kahdeksan vaatimustestiä epäonnistui. Kaksi kahdeksasta tarkentaa Clauden P3- ja P5-kokeita. Loput kuusi kohdistuvat viiteen uuteen havaintoon. Kaikki ajettiin myös yhdistelmäpuussa. Testit käyttävät väliaikaisia tiedostoja, omaa paikallisprosessia ja synteettisiä havaintoja. Nämä ovat tarkoituksella valittuja ääritapauksia. Niiden määrä ei mittaa palvelun yleistä virhetiheyttä.

| ID | Mitattu nykytila | Korjauksen hyväksymisehto |
|---|---|---|
| **R08** · kaksi koetta | Oikeaan yritykseen sidottu, skeemaltaan kelvollinen kriittinen tieto jakoi aiemman tapahtuman tunnisteen. Suora `Session` antoi STOP + AS-090 ja AS-004 tai AS-005. Vastaanotin antoi vain HOLD + AS-090. | Säilytä alkuperäinen tietue ja ristiriita. Välitä varmennettu kriittinen tieto samalle sääntömoottorille. Vieras lähde ei saa pysäyttää väärää ajoa. |
| **R09** | A:n katko lukitsi B:n. B sai ensin HOLD. Ajojen käsittely ja isännän uudelleenavaus muuttivat saman B:n seuraavassa `seal()`-kutsussa tilaan **READY_FOR_REVIEW**. | Isännän avaaminen sallii uusia töitä. Epävarman aikavälin vanha yritys säilyttää lukon. Tarkista myös tapaus, jossa B:n ensimmäinen sulkeminen tapahtuu vasta selvityksen jälkeen. |
| **R10** | Katkennut loppurivi johti suoraan suljettaessa HOLD-tilaan. Väliin sijoitettu `replay()` lyhensi tiedoston ja kadotti tiedon vauriosta. Sama sulkeminen antoi **READY_FOR_REVIEW**. | Uudelleenluku ei muuta tavuja. Vaurio säilyy todennettavana ja estää tarkastukseen hyväksymisen. |
| **R11** | Yhden tietueen jonossa ensimmäinen kirjoitus päättyi simuloituun fsync-virheeseen. Seuraava sai kuitin. Uudelleenluku palautti kaksi tietuetta. | Epävarma kirjoitus varaa tilan, kunnes turvallinen palautus on varmennettu. Fyysinen käyttö, pysyvä kuittaus ja päätöksessä huomiointi erotetaan. |
| **R12** | Nimetty lokitiedosto vaihtui hallitsemattoman lokikierron simulaatiossa. Vanha avoin tiedostokahva täsmäsi tiivisteeseen, rekisteröity polku osoitti tyhjään tiedostoon. Tulos oli **READY_FOR_REVIEW**. | Yhden tiedoston profiilissa varmista tarkastushetkellä myös nimetty aineisto. Odottamaton identiteetin vaihdos sulkee luvan. Tuettua lokikiertoa ei tarvitse rakentaa. |

**Vaikutuksen raja.** R09, R10 ja R12 kohdistuvat tarkastettavuuteen, kun kutsuja ilmoittaa kaikki kolme muuta ehtoa täytetyiksi. Ne eivät osoita hyväksynnän tai julkaisun toteutumista. R12 koskee paikallisen ylläpidon tai tallennuksen häiriötä. Koe ei väitä agentilla olevan oikeutta muuttaa lokitiedostoa.

**Koodikohdat versiossa 4846e9c.** R08 löytyy `observe/receiver.py`-tiedoston riveiltä 191–195 ja `observe/decision.py`-tiedoston riveiltä 74–94. R09 liittyy `HostGate.account`-, `resolve`- ja `_bind_to_gate`-metodeihin riveillä 87–115 ja 252–272. R10 koskee `observe/queue.py`-tiedoston rivejä 92–145 ja 182–193. R11 koskee saman tiedoston rivejä 156–180. R12 koskee avattua tiedostoa riveillä 60–69 ja vastaanottimen sulkemista riveillä 228–250.

### Clauden havainnot toistuivat

Clauden muuttumattomassa kuuden testin sarjassa oli viisi epäonnistumista ja yksi ohitettu tarkistus. Sama tulos tuli kummassakin tarkastetussa puussa.

| Havainto | Oma toisto ja rajaus |
|---|---|
| P1 · kahdesti | Osittaisen kirjoituksen jälkeen seuraava jo kuitattu tietue katosi. Erillisessä kokeessa STOP säilyi ja sen perusteena oleva havainto katosi jonosta. Tilapäisestä viasta pitää palautua. Jatkuvassa viassa on ilmoitettava kuittauksen puuttumisesta ja säilytettävä pysäytyspäätös. |
| P2 | Rikkinäinen kokonainen rivi keskellä tiedostoa lyhensi aineiston 286 tavusta 57 tavuun. Jälkimmäisten tietueiden alkuperäiset tavut on säilytettävä tutkintaan. |
| P3 | Toistin lisäksi toisen kirjoittajan avauksen aidosta erillisestä Python-prosessista. Avaus onnistui sekä ensimmäisen omistajan toimiessa että sen suljettua jonon. Jälkimmäinen onnistuminen on haluttu kontrolli. En mitannut Clauden erillisessä kokeessa ilmoittamaa kuuden tietueen häviämistä. |
| P4 | Testi on ohitettu. Prosessin aikainen SHA-256-tarkistus tunnistaa järjestysmuutoksen. Jonosta avauksen yhteydessä laskettu uusi perustiiviste ei todista aiempaa eheyttä. Riippumaton tarkistuspiste jää avoimeksi. |
| P5 | Erillinen prosessi vastaanotti alkutapahtuman, katkon ja kriittisen muutoksen. Kolme tallennusta, portti kiinni, STOP esikatselussa. Prosessi päättyi ilman sulkemista. Uusi prosessi avasi saman jonon, ei tunnistanut epäiltyä ja hyväksyi uuden tunnisteen. Koe ei simuloi virtakatkoa. |

### Kolme huomautusta jatkokehitykseen

1. **Kuittaus ja uusinta.** Diagnostiikassa ensimmäinen kirjoitus epäonnistui ennen ensimmäistä tavua. Identtisen uusinnan jälkeen `accepted=1`, `committed=0` ja uudelleenluvussa oli nolla tietuetta. Portti pysyi oikein kiinni. `accepted` on arviointiluku. Se ei ole kuitti pysyvästä tallennuksesta.
2. **Pysäytys ja hidas tallennus.** Synkronoinnin alussa tehty tilakysely näytti HOLD ja vasta `ingest`-kutsun jälkeen STOP. Nykyinen polku odottaa paikallista fsynciä ennen sääntömoottoria. Lisää 1.7:ään kontrolloitu hitaan tallennuksen koe. Mittaa myös toimeenpanijan kuitti. Pelkkä järjestyshavainto ei ole viivemittaus.
3. **Rajallisuus.** `recover()` lukee 64 KiB kerrallaan, mutta rivinvaihtoa odottava `pending` kasvaa yhden pitkän rivin mukana. `replay()` kokoaa koko tiedoston. Myös `_seen`, `health` ja istunnon tilataulut voivat kasvaa jonon täytyttyä. Rajaa rivit ja varaa erillinen kuormakoe ennen palveluksi siirtämistä. Tarkista samalla vahdin aktiivisen odotuksen kustannus.

## 4. Hyväksyminen ja seuraava työjärjestys

| Vaihe | Todiste ennen seuraavaa päätöstä |
|---|---|
| Q1, ensimmäinen commit | R08 ja R09 sekä aiemmat kontrollit läpi. Sama tunniste eri sisällöllä, oikea uusinta, vieras lähde ja uuden työn avaaminen vanhan lukon rinnalla. |
| Q1, toinen ja kolmas commit | P1–P3, R10–R12, alkuperäiset 106, nykyinen sarja, 26 tarkistusta ja molemmat 33 ajon sarjat läpi. Ulkoisesta uudesta sarjasta 11/11 soveltuvaa. Raportoi lisäksi kummankin täyden sarjan P5-tulos erikseen. |
| Q2 erillisen katselmuksen jälkeen | P5. Pysyvä isännän työnjakotila avataan ennen ensimmäistä uutta pyyntöä. Toista kahdessa prosessissa samalla ja uudella jonopolulla. Varmista 12/12 ja Clauden 5/5 ajettavaa. P4 säilyy näkyvänä avoimena kohtana. |
| C1 samaan aikaan Q1:n kanssa | Itsenäiset 0.6-testit, korjausehdotus, VM-tunnisteiden sopimus ja kokeen lyhyt ohje. Epäonnistuminen voidaan osoittaa ilman runsc:tä. Onnistunut esikoe edellyttää oikeaa versiota. |
| 0.6 ja 0.7 | Oikea versio, luotettu tiiviste ja metatietotulos erillisessä VM:ssä. Päätöksen, toimeenpanopyynnön ja vaikutuskuitin omat tunnisteet ja viitteet. |
| 1.6, 1.2 ja 1.8 | Erillinen vastaanotinprosessi, todennettu lähde, ulkoinen vahti ja loppukuittaus. Erota hiljainen luonnollinen EROFS, tekemättä jäänyt yritys, kirjoituskahva, toteutunut muutos ja havaintokatko. |
| 1.7, 1.10 ja 3.9 | Mittaa paikallinen estokuitti ja vaikutus. Vertaa myös ehdotettua D57-työkalulupaa kahteen aiempaan tilaan. Käytä v4:n kokeita vertailuun vasta luotettavan vaiherajan jälkeen. |

**Q2:n rajaus.** Ylläpidä yhden isännän pysyvää rekisteriä, joka tuntee avoimet yritykset, sulun, epäillyt ja selvityksen. Uusi työhakemisto ei saa nollata tilaa. Nykyinen resolve tarkistaa vain tiivisteen muodon ja rekisterin tilan. Se ei vielä todenna ihmisen valtuuksia tai selvityksen sisältöä. Epävarma käynnistys pysyy kiinni. Varmista myös normaali puhdas käynnistys ja se, että vanha epäilty pysyy lukittuna selvityksen jälkeen. Älä rakenna rinnakkaista SIEMiä tai yleistä lokimoottoria. Tehtävä 1.6 jää tämänkin jälkeen osittaiseksi, kunnes lähde ja ulkoinen seuranta on todennettu.

## 5. gVisor ratkaisee alustan valinnan

`make preflight` pysähtyi puuttuvaan hyväksyttyyn versioon. Tässä ympäristössä runsc puuttuu. `lab/gvisor.py` estää työkuorman myös kelvollisella tiivisteellä, sillä vastaanoton liitäntä puuttuu. Diagnostiikan `--preflight` palauttaa nollan myös virhehavaintojen tulostuessa. Sen syötteet ovat simuloituja.

| Havainto | Ratkaisu |
|---|---|
| Metatietojen onnistumisessa lukee `verified` ja `runtime_verified=false`. Aikakatkaisu, kaksoiskappale ja virheellinen merkistö jäivät poikkeuksiksi. Myös prosessin virhepaluusta puuttui tietue. | Erota `metadata_verified` ja ajonaikainen näyttö. Tallenna luotetulle ehdokkaalle rajattu virhesyy. Tallennusvian on näyttävä myös kutsujalle. |
| `tests/test_gvisor.py` vaatii toimitetun pin-tiedoston tyhjäksi. | Tee tyhjän syötteen koetapaus omasta testiaineistosta. Säilytä oikean manifestin erillinen tarkistus. |
| Erillisen VM:n `gvisor`-alkutapahtuma ilman Pod UID:tä hylättiin. Skeema ja `test_runtime_requires_pod` edellyttävät Podia. | Ensimmäinen raakaprotokollan koe voi jäädä hyväksymiskanavan ulkopuolelle. Ennen normalisointia määritellään versionhallittu erillisen VM:n tunnisteprofiili. Kubernetes-profiilissa vaaditaan oikea Pod UID. Kuvitteellista UID:tä ei anneta. |
| gVisorin remote-protokolla kuvaa kättelyn, yksisuuntaisen tapahtumavirran ja hävikkitietoa otsakkeissa. | Varmista, millä riippumattomalla todisteella viimeisen viestin katoaminen havaitaan. Pelkkä paikallinen sekvenssi tai hiljaisuus ei osoita täydellistä toimitusta. Jos todiste puuttuu, merkitse aukko ja estä tarkastus. |

Käynnistä seuranta ennen kiinteää koetta. Mittaa puuttuva vastaanotin, puuttuva seurantapiste, normaali ulkoinen paluuarvo ja katkos ajon aikana. Älä siirrä nykyisen yhteistyöhaluisen C-kokeen EPERM-lukua gVisor-tulokseksi. Jos valittu alusta ei pysty todistamaan vaadittua näkyvyyttä, käynnistetään D1:n toinen alustavertailu. Automaattista siirtymistä heikompaan profiiliin ei tehdä.

**Tilarajaus.** 0.6 estynyt. 0.7 avoin. 1.2, 1.6, 1.7 ja 1.8 osittain. D57 pysyy ehdotuksena. Näillä tuloksilla ei muokata politiikkaa, 56 päätöstä, 58 tehtävän tiloja tai alkuperäisiä mittausnäytteitä. Qwenin README:n 53 testiä kuvaa v0.3.0-julkaisua. Päivitä kehityshaaran tilannekuva erikseen seuraavan hyväksytyn toimituksen yhteydessä.

## 6. Toisto ja Git-historia

Säilytin Qwenin toimituksen sellaisenaan. Tein toiseen klooniin haaran `review/qwen4-4846e9c` aiemman katselmoinnin `262a4e7` päälle. Alkuperäisen historian `master` pysyy kohdassa `7a8f654`. Vastaavuudet ovat `315de56 → da9e94e`, `38f35f7 → 72329e1` ja `4846e9c → 6a9cf71`. Kaikki kolme vakaata patch-id:tä täsmäsivät. Tarkastettujen toteutusten, testien ja sopimusten sisällöt täsmäsivät. Historiassa on lisäksi alkuperäiset yhteistyöohjeet, työpuutyökalut ja katselmoinnit. Kuusi erillistä työpuutestiä meni läpi.

Katselmointibundle on valinnainen arkisto alkuperäiselle historialle. Qwenin työpuuhun ei tarvitse tuoda sitä. Erillisessä kloonissa tarkistukset voi toistaa seuraavasti.

```bash
git clone -b review/qwen4-4846e9c AI-Agent-Sandbox-review-4846e9c.bundle review-sandbox-4846e9c
cd review-sandbox-4846e9c
KIT=reviews/4846e9c
python3 -B "$KIT/checks.py" --stage q1 --lab
python3 -B "$KIT/durability_review.py"
python3 -B "$KIT/receiver_review_4846e9c.py"
python3 -B "$KIT/diagnostics.py"
python3 -B "$KIT/receiver_review_0884d58.py" --preflight
```

Aja sarjat erikseen. Tässä lähtöversiossa ensimmäiset kolme komentoa palauttavat tarkoituksella virhekoodin 1. `diagnostics.py` ja `--preflight` ovat havaintoraportteja. `checks.py` ajaa lähtöversion testit tilapäisestä hakemistosta nykyistä toteutusta vasten. Se tunnistaa molemmat Git-historiat. Q2:n laajennettu valinta on `--stage q2 --lab`. Koneluettavat tarkistustulokset ovat tiedostossa `results.json`. Julkaisuvaltuuksia ei myönnetä näillä ohjelmilla.

### Tekninen lähdepohja

- [gVisor seccheck](https://github.com/gvisor/gvisor/blob/master/pkg/sentry/seccheck/README.md) kuvaa metatietojen muodon, käytössä olevat kentät, käynnistysasetukset ja toimituksen hävikkiä. [Remote-protokolla](https://github.com/gvisor/gvisor/blob/master/pkg/sentry/seccheck/sinks/remote/README.md) kuvaa kättelyn, otsakkeen ja sanomat. Nämä ovat yleisiä lähteitä. Tarkista vielä valitun julkaisun toteutus.
- [Linux open(2)](https://man7.org/linux/man-pages/man2/open.2.html) käsittelee avattua tiedostoa ja myöhempää polun vaihtumista. [flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html) kuvaa yhteistoimintaan perustuvan lukon. [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html) erottaa tiedoston ja sitä sisältävän hakemiston pysyvyyden.
- Kaikki tässä ilmoitetut projektin testiluvut perustuvat paikallisiin uusinta-ajoihin. Mittauksia ei tehty tuotantoympäristössä.
