# AI Agent Sandbox · Qwen4:n ensimmäinen katselmus

**Päiväys 12.12.2026 · Commit `0884d58` · Pyydä korjauksia ennen yhdistämistä**

Qwenin toimitus on toistettava kehitysversio. Säilytä kaikki kolme committia ja jatka korjauksia samalla paikallisella haaralla. Jätä `master`, hyväksymisportit ja tehtävien tilat ennalleen. Tärkein korjaus koskee päätöksen ja käytännön työnjaon yhteyttä. Kaikissa 33 lisäajossa vastaanotin pyysi työnjaon sulkemista, mutta paikallinen työnjakotarkistus hyväksyi uuden tunnisteen.

Katselmuksessa ei käynnistetty tuntematonta agenttia, julkaistu tuloksia, käytetty pilvitunnuksia tai muutettu työaseman suojauksia. Kaikki työkuormat olivat projektin kiinteitä laboratoriokokeita. `READY_FOR_REVIEW` tarkoittaa lupaa siirtyä tarkastukseen. Varsinaista vientiä tai karanteenin toimeenpanoa ei ole kokeiltu.

## 1. Mitä saatiin toistettua?

| Tarkistus | Riippumaton havainto |
|---|---|
| Syöte | `agent-sandbox-qwen4-wip.bundle`, 94 981 tavua, SHA-256 `4c7a98a3bcc9b0b098b7be696cee818ea42932358a9a6b525ff7a73eacd91dfe` |
| Git | `bundle verify`, puhdas klooni ja `fsck --full --strict` onnistuivat. Kaksi viitettä, neljän commitin paikallinen historia. Mukana ei ollut Clinen checkpoint-viitteitä. |
| Lähtöpuu | `df419e4` ja alkuperäinen `3014c5d` osoittavat samaan Git-puuhun `fc53b9bb7608d995221fda347a96d03e4d120e33`. Alkuperäinen Git-historia on erillisessä v0.3.1-bundlessa. |
| Toimitus | `0884d5898fa9f2da80fbf5c967350e28df058c38`, 9 tiedostoa, +863/−17. Liitteenä aiemmin saatu toteutussuunnitelma täsmäsi. |
| Erilliset commitit | `4b9cba5` 53/53, `3ff722c` 53/53, `0884d58` 82/82. Kahdessa ensimmäisessä oli vasta vanha testisarja. Uudet 18 vastaanotin- ja 11 gVisor-testiä tulivat kolmannessa. |
| Ympäristö | Linux x86-64 6.18.64, bubblewrap 0.12.0, Python 3.12.16, jsonschema 4.26.0. Qwen ilmoitti paikallisesti Python 3.14.4 ja jsonschema 4.19.2. |
| `make verify` | Sekä WIP-kloonissa että yhdistelmässä 82 testiä ja 33 Linux-ajoa läpi. 20/20 välitettyä EPERM-kieltoa, 1 tietoinen sisältömuutos, 33/33 sisäistä ajosidosta. |
| Mittaus | 20 ilmoituksen suurin paikallinen päätösviive oli WIP-kloonissa 3,760 ms ja yhdistelmässä 4,055 ms. Qwenin 1,391 ms koskee sen omaa ajokertaa. Alkuperäisiä ohitettuja `out/`-lokeja ei ole bundlessa. Näistä ajoista ei saa pysäytyskuittauksen p99-viivettä. |
| Integrointi | `git cherry-pick -x` vei kaikki kolme muutosta v0.3.1:n päälle ilman konflikteja. Vastaavat vakaat patch-id:t täsmäsivät. Yhdistelmän kuusi erillistä työpuutestiä läpäisivät. |
| Kohdealusta | `make preflight` pysähtyi puuttuvaan versioon odotetusti. Oikeaa runsc-binääriä tai gVisor-ajoa ei ollut käytössä. |

Paikallisen koneen remotes-asetuksia, työhakemiston silloista tilaa tai mahdollisia verkkoon vientitoimia ei voi päätellä bundlesta. Toimitettu sisältö riitti riippumattoman katselmuksen tekemiseen.

## 2. Ratkaiseva integraatiokoe

Alkuperäinen `lab/matrix.py` luo rivillä 56 suoraan `Session`-olion. Rivi 61 syöttää sille havainnot, ja rivi 102 pyytää päätöksen. Alkuperäisen sarjan läpäisy kertoo vanhan polun säilymisestä.

Katselmointiohjelman `--lab`-valinta käyttää saman moduulin kiinteää C-koetta, anturia ja tapahtumia. Se sovittaa vain laboratorion käyttämän Session-rajapinnan prosessin sisällä vastaanottimen `ingest`- ja `seal`-kutsuihin. Vastaanottimen sisäinen päätösmoottori, jono ja HostGate ajetaan sellaisinaan. Kullekin kokeelle varataan oma tilapäinen jono, portti ja ajotunnus. Lopuksi tarkistetaan, hyväksyykö portti uuden tunnuksen. Uutta työkuormaa ei suoriteta.

| Mittari | Qwenin haara | v0.3.1 + kolme committia |
|---|---:|---:|
| Vastaanotetut ja tallennetut havainnot | 122/122 | 122/122 |
| Välitetyt kiellot / muutokset | 20 / 1 | 20 / 1 |
| HOLD / STOP_AND_QUARANTINE | 31 / 2 | 31 / 2 |
| AS-090 ja `drain_host=True` | 33/33 | 33/33 |
| HostGate suljettu | **0/33** | **0/33** |
| Uusi tunnus hyväksytty | **33/33** | **33/33** |

Kaikki 33 ajoa sisältävät tarkoituksella `coverage_gap(reason="missing_capability")`-havainnon. Nykyinen anturi ei havaitse luonnollista hiljaista EROFS-kieltoa. Tämä on hyvä tapa testata työnjaon sulkua. Luku 33/33 kuvaa saman toteutusvirheen toistumista eri kokeissa. Tulokset eivät mittaa todellisten tietoturvaloukkausten yleisyyttä.

## 3. Korjattavat havainnot

Katselmuksen omat 26 tarkistusta tuottivat 9 hyväksyttyä kontrollia ja 17 epäonnistunutta vaatimustestiä. Ne on kohdistettu rajatapauksiin. Ne eivät ole satunnaisotos, eikä niistä lasketa koko projektin luotettavuutta. R01–R07 ovat tämän katselmuksen tunnisteita. Rivinumerot viittaavat alkuperäiseen `0884d58`-versioon.

| Tunnus | Havainto | Osoite ja päätös |
|---|---|---|
| **R01 · 3 koetta** | Jonon täyttyessä sekä varmennettu kirjoituskahva että vahvistettu muutos jäivät HOLD-tilaan. Simuloitu fsync-virhe tuotti muutokselle saman tuloksen. | `observe/receiver.py` 155–170, D39, D47 ja `docs/architecture.md` 59 |
| **R02 · 5 koetta** | Lähteen ilmoittama katkos, sekvenssiaukko, pudotus tai puuttuva loppukuitti jätti työnjaon auki. Puuttuvan lopullisen kuittauksen jälkeen myöhäinen kuittaus pystyi vielä palauttamaan READY-tilan. | `observe/receiver.py` 138–183, `observe/decision.py` 54–90 ja 105–116, D14, D54 |
| **R03 · 1 koe** | Kahdella ennalta rekisteröidyllä ajolla oli sama HostGate. Ensimmäisen ajon sidontavirhe lisäsi molemmat epäiltyihin. Toinen sai silti READY-tuloksen. | `observe/receiver.py` 91–95 ja 177–183, D14 |
| **R04 · 2 koetta** | Oikeaan kanavaan sidottu, skeeman vastainen tietue tallentui ja päivitti sykkeen. Kun seuraava viesti saapui aikarajan jälkeen ennen seuraavaa vahtitarkistusta, katkos jäi huomaamatta ja tulos oli READY. | `observe/receiver.py` 49–65 ja 146–183, D14, D23, D54 |
| **R05 · 1 koe** | Alkuviestin täsmällinen uusinta käytti kaksipaikkaisen jonon viimeisen paikan. Aito loppukuitti hylättiin ja terve ajo päätyi HOLD-tilaan. | `observe/receiver.py` 160–170, `tests/test_receiver.py` 170–176, D39, D54 |
| **R06 · 2 koetta** | Samanpituisen ja skeemaltaan kelvollisen tunnisteen vaihto tai kahden rivin järjestyksen vaihtaminen väliaikaisessa jonossa tuotti READY-tilan. | `observe/receiver.py` 177–183 ja `observe/queue.py` 63–90, D23, D54 |
| **R07 · 3 koetta** | Viimeinen kelvollinen JSON ilman rivinvaihtoa tuotti `torn_bytes=-1` ja lisäsi nollatavun. Jonon avausvirhe ja simuloitu lukuvirhe sulkemisessa jättivät yhteisen portin auki. | `observe/queue.py` 45–48 ja 63–90, `observe/receiver.py` 121–136 ja 177–183, D39 |

### Ensimmäinen korjaus · R01–R03

1. Säilytä kanavan ja ajon sidontatarkistus. Validoi havainto ennen kuin sitä voi käyttää pysäytyksen perusteena. Vieraasta istunnosta tullut kriittiseksi väitetty viesti ei saa pysäyttää väärää työtä. Tämä kontrolli läpäisi jo katselmuksen.
2. Anna päätösmoottorille kelvollinen kriittinen tieto, vaikka pysyvä kirjoitus epäonnistuu. Varmista `STOP_AND_QUARANTINE`, AS-004 tai AS-005 sekä AS-090 yhdessä. Säilytä työnjaon ja viennin sulku. Kuittaa onnistunut tallennus vasta onnistuneen kirjoituksen jälkeen. Älä tee toista kopiota sääntömoottorista.
3. Välitä `Session`-olion todellinen katkos yhteiseen porttiin heti ja huomioi myös lopullisen päätöksen `drain_host`. Nykyinen `Session.ingest` voi merkitä katkoksen palauttamalla normaalisti. Pelkät poikkeuskäsittelijät eivät riitä.
4. Sido epäillyn ajon tulos portin tilaan ja säilytä pidätys, vaikka myöhempi viesti olisi terve. Erota keskeneräisen ajon tilakysely ja sitova loppupäätös. Tarkista portti uudestaan ennen mahdollista myöhempää vientiä. Kriittinen havainto säilyttää etusijan myös jo suljetulla isännällä.

### Toinen korjaus · R04–R05

Tarkista järjestys ja toistot ennen jonokiintiön käyttöä. Täsmällinen uusinta ei kuluta tilaa eikä siirrä vahtiaikaa. Ristiriitainen tietue ei korvaa aiempaa. Aiemman viestin määräaika tarkistetaan ennen uuden sykkeen hyväksymistä. Huomioi silti pätevä myöhäinen kriittinen havainto. Erillinen prosessivahti on myöhempi työ.

Tee sekvenssin, tapahtumatunnisteen ja tallennuksen onnistumisen erottelu eksplisiittiseksi. Kerro, säilyykö uudelleentoimituksessa alkuperäinen `received_at`. Pidä alkuperäinen vastaanottoaika ja järjestys, jos koko päätös joskus muodostetaan uudelleen. Korjaus ei saa muuttaa 120 sekunnin korrelaatioikkunaa nopean uudelleenluvun mittaiseksi.

### Kolmas korjaus · R06–R07

Vertaa sulkemisessa vastaanotettua ja jonosta luettua järjestettyä aineistoa. Pieneen yhden kirjoittajan kokeeseen riittää esimerkiksi järjestyksen huomioiva tiiviste, joka lasketaan syötettäessä ja tarkistetaan uudelleen levyltä. Tämän kokeen suojaus rajautuu paikallisen prosessin havaitsemiin ristiriitoihin. Riippumaton ulkoinen kuittaus jää avoimeksi.

Määrittele paikallisen jonon rivin valmistumisen ehto. Nykyinen koodi laskee jokaiselle luetulle riville yhden ylimääräisen tavun, vaikka rivinvaihto puuttuisi. Korjauksen tulee säilyttää ehjä etuosa, ilmoittaa epävarma häntä ja kestää toistuva avaus muuttamatta dataa yhä uudelleen. Käsittele avaus-, luku-, katkaisu- ja synkronointivirheet yhdenmukaisesti. Aseta jaettu portti käyttöön ennen ensimmäistä jono-operaatiota. Älä kadota tietoa katkoksesta, kun tallennus itse epäonnistuu.

Lisäksi rajaa palautuksen muistinkäyttö ja estä etenemätön kirjoitussilmukka. Jos tavoitteena on koneen virtakatkon kestävyys, todenna erikseen uuden jonotiedoston hakemistomerkinnän pysyvyys. Linuxin [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html) käsittelee hakemiston synkronointia ja [truncate(2)](https://man7.org/linux/man-pages/man2/truncate.2.html) tiedoston pidentämistä. Virtakatkoa ei simuloitu.

## 4. gVisor ja esitarkistus

Tyhjä kiinnitys estää oletusajon. `tests/test_gvisor.py` 82–98 käyttää oletustiedostoa, joten osa nimetyistä testeistä päättyy ennen binäärin etsintää. Kolme lisäkontrollia käyttivät rakenteeltaan kelvollista tilapäistä manifestia. Puuttuva tiedosto ja väärä tiiviste torjuttiin. Täsmäävän testitiedoston tapauksessa `requirements()` palautti toden, mutta `launch()` esti käynnistyksen puuttuvan seccheck-integraation takia. Testitiedostoa ei suoritettu.

Esitarkistuksen seitsemän erillistä komentorivikokeilua käyttivät prosessin testikaksoista. Ne eivät sisälly 26 testin lukumäärään.

| Tapaus | Havainto |
|---|---|
| Oikea versio ja metadata | Tilatieto `verified`, silti `runtime_verified=false`. |
| Väärä versio / puuttuva metatieto | Molemmat estettiin ja kummastakin syntyi tietue. Väärä versio johti vielä metadatan kyselyyn. |
| Komennon virhepaluu | Hallittu pysäytys ilman tulostiedostoa. |
| Aikakatkaisu / toistuva havaintopiste / virheellinen merkistökoodaus | Käsittelemätön `TimeoutExpired`, `ValueError` tai `UnicodeDecodeError`. Tulostiedostoa ei syntynyt. |

**Ennen tehtävän 0.6 sulkemista** lisää yhtenäinen estotulos, syykoodi ja mahdollisuuksien mukaan tallenne myös näille virheille. Hyväksytty tiiviste ei nykyisellään takaa tulostiedostoa. Erota metadatan hyväksyntä varsinaisen runtimen hyväksynnästä myös tilanimessä. Korvaa tyhjää tuotantotiedostoa vaativa testi erillisellä tyhjällä syötteellä, kun versio kiinnitetään. Pythonin [subprocess-dokumentaatio](https://docs.python.org/3/library/subprocess.html#exceptions) erottaa aikakatkaisun ja komentovirheen.

## 5. Ohje Qwenille

Jatka nykyisestä `feature/qwen4-local-receiver`-haarasta. Tallenna korjaukset uusina committeina. Tee regressiotesti ennen kutakin korjausta. Säilytä vanhat 82 testiä ja laboratoriovertailu. Älä muuta turvallisuuspolitiikkaa tai hyväksymisrajoja saadaksesi testit vihreiksi. Raportoi erikseen mahdolliset perustellut muutokset katselmuksen ehdotettuihin sopimuksiin. Vastaanottimen ja isäntäportin on yhdessä toteutettava D14, D39, D47 ja D54.

Suorita seuraavat komennot tarkastetun projektin juuresta. Aseta `REVIEW` osoittamaan erikseen ladattuun tiedostoon, jos käytät alkuperäistä Qwen-haaraa. `--lab` edellyttää samaa sallittua Linux-ympäristöä kuin `make lab`.

```bash
REVIEW=reviews/0884d58/receiver_review_0884d58.py
make test
python3 -B "$REVIEW"
python3 -B "$REVIEW" --lab
python3 -B "$REVIEW" --preflight
make verify
```

Aja alkuperäisessä versiossa komennot erikseen. Tavallinen lisäsarja ja `--lab` palauttavat nyt tarkoituksella virhekoodin 1, koska ne tarkistavat tavoitetta. `--preflight` on tulostava diagnostiikka. Se ei myönnä käyttöönottolupaa.

**Seuraava hyväksyntä.** Näytä 82 alkuperäisen testin säilyminen, uusien korjaustestien tulokset ja molempien 33 ajon sarjojen tulokset. Vastaanotinkokeessa odotetaan 122 kirjattua havaintoa, 31 HOLD- ja 2 STOP-päätöstä, 33 suljettua porttia ja nolla hyväksyttyä uutta tunnusta. Toimita uusi bundle ja commit-tunniste. Merkitse 0.6 edelleen estyneeksi sekä 1.2, 1.6 ja 1.8 osittaisiksi. Projektin jäljitettävyysindeksissä on 56 päätöstä, 58 tehtävää ja 49 vertailukontrollia. Suunnitelman 53 viittaa alkuperäisten testien määrään.

## 6. Erillinen katselmointihaara

Katselmointibundlen `master` on edelleen v0.3.1 eli `7a8f654`. Haaralla `review/qwen4-0884d58` on kolme Qwenin muutosta alkuperäisen historian päällä sekä erillinen katselmointicommit hakemistossa `reviews/0884d58/`. Alkuperäisten muutosten vastaavuus on 4b9cba5 → 1ddf79c, 3ff722c → 94f2f5c ja 0884d58 → 17f2e9f. Tarkastettu yhdistelmäpuu ennen katselmointitiedostoja on `7441fd735a8f42c8d5adbcb05b9c672fd66df624`. Uutta julkaisutagia ei luotu.

Voit tarkastella tätä kokonaisuutta tyhjässä sisarhakemistossa. Qwenin nykyinen paikallinen työpuu voi jäädä ennalleen.

```bash
git clone -b review/qwen4-0884d58 AI-Agent-Sandbox-review-0884d58.bundle sandbox-review-0884d58
cd sandbox-review-0884d58
git log -5 --oneline
```
