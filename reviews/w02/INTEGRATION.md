# AI Agent Sandbox · W02 · Q3b ja VM-0a v3

13.12.2026 · Haara `integration/w02-v3-q3b` · [mittaustiedot](../../docs/results/w02-v3-q3b.json)

**Päätös.** Yhdistin molemmat toimitukset ja katselmoinnin korjaukset samaan Git-haaraan. Qwenin koe kelpaa luvan sulkemisen ja viestien diagnostiikkaan. Clauden malli kelpaa kertakäyttöisen keräyspyynnön simulointiin yhden sarjallisen ohjaimen alla. Kummankaan perusteella ei vielä voi vapauttaa tuotosta. Työntekijän ilmoitus ei yksin osoita työn loppumista. Levylle kirjoitettavan pyynnön turvallisuus katkon yli edellyttää erikseen säilyvää tilaa.

`master` jää kohtaan `7f46ec0`. Yhteisen haaran testit pitää toistaa puhtaassa Linux-kloonissa, jossa paikalliset Unix-pistokkeet toimivat. Tämä on seuraava päähaaran arviointipiste. Käyttöönottopäätös tehdään erikseen. VM, oikea agentti, malliliikenne ja vienti pysyvät suljettuina. Ei muutoksia turvakäytäntöön, julkaisun lukitukseen tai ydinkoodiin. Ei pushia tai uusia tageja.

## Mitä otettiin mukaan

| Aineisto | Tarkistus | Git-jälki |
|---|---|---|
| Aiempi yhteinen ehdokas | Q3 ja VM-0a v2 | `0a65e11` |
| Claude VM-0a v3 | Lähtöarkisto `bebdd7f`, kommentti ja viiden uuden tiedoston tiivisteet täsmäsivät. Alkuperäisiin tiedostoihin ei kirjoitettu. | Muuttamaton tuonti `290cb94`, korjaukset `78b49bf` ja `9a4027d`, yhdistäminen `b6e0cd1` |
| Qwen Q3b | Itsenäinen yhden haaran bundle, kolme committia, viisi muuttunutta tiedostoa. Paikallisen IDE-tiedoston tilaa ei voi todeta Git-bundlesta. | `0419dfe`, `f214944` ja `4e3c2de` yhteiseltä pohjalta, korjaus `1ffb896`, yhdistäminen `3300392` |
| Yhteinen katselmointi | Riippumaton koosteiden laskenta, prosessien vertailukoe, 20 uutta VM-testiä ja 22 uutta vertaiskokeen testiä | Tarkistin `519c8ce` ja vertailukoe `4245198` |

Alkuperäiset luovutukset ovat tiedostoissa `docs/handoffs/w02/claude-v3.md` ja `docs/handoffs/w02/qwen-q3b.md`. Niiden tulokset koskevat tekijöiden omia lähtökohtia. Yllä olevien toimitusten täydet tunnisteet ja SHA-256-tiivisteet on kirjattu [mittaustiedostoon](../../docs/results/w02-v3-q3b.json). Tiiviste sitoo tarkastuksen tiettyihin tavuihin. Se ei todista ajopaikkaa tai lähettäjää.

## Kolme lähetettyä tiedostoa

| Tiedosto | Mitä tarkistin | Mitä jäi avoimeksi |
|---|---|---|
| `evidence.json` | `lab.peer.summary/2`, 19 tapausta ja 10 yksittäistä toistoa täsmäsivät. Työstä havaintoon 12/19, havainnosta päätökseen 10/19, päätöksestä kuittiin 10/19 ja STOPista poistumiseen 1/19. | Vastaanottimen pysäytyspyyntö käsiteltiin viivekokeessa 1 511,393 ms lähetyksen jälkeen. Poistumiseen kului 1 522,267 ms. Yksi mittaus koskee vastaanotinta. |
| `summary.json` | 33 kiinteän Linux-kokeen ajoa. Tapausmäärät, päätökset ja käytännön tiiviste täsmäsivät paikalliseen uusintaan. | Käännetyn koeohjelman tiiviste, Linux-versio, bubblewrap ja viiveet erosivat. Koesarjoja ei yhdistetä yhdeksi suorituskykymittaukseksi. |
| `summary(1).json` | Pyydetty STOP-kooste `lab.peer.probe_summary/1`, SHA-256 `7e75f0d915f58e3385eeeda735c746980067a7bf6a13177b13cf8b546c0c4b41`. Kaikki viisi ryhmää ja kolme toistoa löytyivät. | V1 ei tallenna riittävää aikaikkunaa tai kaikkia myöntämisen ja vastaanoton tietoja. Yksittäistä sulkua ei voi mitata uudelleen tästä koosteesta. |

### Q3b:n 15/15 tarkoittaa alkuperäisten ehtojen täyttymistä

| Tapaus | Rivejä | Tarkennus |
|---|---:|---|
| `healthy_control` | 3 | Työntekijä ilmoittaa hiljentyneensä. STOP-aikaleimaa ei ole. |
| `independent_stop` | 3 | Valvoja lähettää STOPin vastaanottimelle ja uusintapyynnön kiellon työntekijälle. Eri kohteiden ajoista ei saa työntekijän pysäytysviivettä. |
| `lost_ack` | 3 | Yksi rivi kussakin jonossa, nolla lähetettyä ja vastaanotettua kuittia. Työntekijä päättyy virheeseen. Tapaus ei saa työlupaa, vaikka v1 laskee kolme sulkua. |
| `wrong_attempt` | 3 | Väärä yritys on havainnossa. Oikeaan havaintoon palautettava väärän yrityksen ACK vaatii oman kokeensa. |
| `critical_replay` | 3 | Ensimmäinen STOP-ennakkopäätös koskee järjestysnumeroa 2. Lähetyksestä ennakkopäätöksen vastaanottoon kului 0,638 / 0,630 / 0,626 ms. Vasta kolmas tapahtuma tallentui. |

Qwenin ilmoittamat 9 sulkua, 6 ilmoitusta ja vaikutusarvot 6 kyllä, 3 epäselvää, 6 ei ovat v1:n laskennan mukaisia. **Enintään kuusi ajoa koski jo myönnettyä lupaa.** Koosteesta ei voitu varmentaa riippumattomasti yhtään työntekijän pysähtymistä ennen tallennuksen jatkoa. Tämä jättää vaikutuksen tuntemattomaksi kaikissa 15 ajossa. Kriittisen päätöksen nopeus on hyödyllinen osamittaus. Järjestelmän D6-tavoite jää avoimeksi.

### Korjaukset ja vertailukoe

Kokeen vanha arviointi saattoi hyväksyä puuttuvia tai toistettuja rivejä, ristiriitaisen laskurin tai luvan sulun ilman lupaa. Ensimmäiset 17 katselmointitestiä osoittivat puutteita alkuperäisessä versiossa. Nyt 22 katselmointitestiä läpäisee. Uusi arviointi tarkistaa viestin kentät molempiin suuntiin, yrityksen tapahtumat, tallennusvastaukset, myönnetyn luvan, järjestyksen ja lapsiprosessien tilat. Virheellinen mittaus ei muutu nollaksi. Osittain saapuvan viestin lukemista rajaa yhteinen määräaika.

`lab.peer.probe_summary/2` erottaa ilmoituksen, pysyvän rivimäärän ja riippumattoman vaikutuksen. Uusinnan odotus on 15 riviä, 6 myönnetyn luvan sulkua, 6 omaa ilmoitusta ja 15 tuntematonta vaikutusta. Nämä ovat ennakkoon asetetut tarkistusehdot. Oikeaa v2-pistokekoetta ei saatu tässä ympäristössä käyntiin.

Tein erillisen putkilla toimivan vertailukokeen `python3 -B -m reviews.w02.barrier_control`. Se käynnistää valvotun työntekijän ja kirjoittajan. Kaikissa kuudessa ajossa työntekijä antoi saman ilmoituksen. Kolmessa työntekijä päättyi, minkä jälkeen valvoja salli odottaneen rivin tallennuksen. Kolmessa työntekijä jäi eloon, valvoja keskeytti tallennuksen ja rivejä jäi nolla. Toista työlupaa ei annettu. Sama tulos toistui Python-versioilla 3.12.16 ja 3.13.5. Koe erottaa ilmoituksen päättymisestä yhden lapsen osalta. Se ei osoita koko työkuorman pysähtymistä.

Tekninen peruste löytyy Linuxin rajapinnoista. [SO_PEERCRED](https://man7.org/linux/man-pages/man7/unix.7.html) kertoo yhteyden osapuolen tunnistetietoja yhteyttä muodostettaessa. [pidfd](https://man7.org/linux/man-pages/man2/pidfd_open.2.html) mahdollistaa prosessin päättymisen seurannan. Vertailukoe käyttää valvojan säilyttämää lapsiprosessin kahvaa ja odottaa sen paluuarvoa. Pysäytyksen todentamiseen tarvitaan myöhemmin lisäksi koko eristetyn työkuorman tilahavainto.

## VM-0a v3 ja kertakäyttöinen pyyntö

Clauden v3 on hyödyllinen malli. Se erottaa valtuutuksen, kertakäytön ja kopiointikuitin. Toistin tilahaun alkuperäisellä 19 tapahtuman joukolla. Se kattoi 502 tilaa ja 9 538 siirtymää. Sarjallinen `step` ei antanut kahta pyyntöä näillä tapahtumilla. Alempaa `commit`-rajapintaa ja aiemmin valmisteltua ehdotusta yhdistävä koe toi esiin toisenlaisen polun.

| Havainto | Ratkaisu ja rajaus |
|---|---|
| Aiemmin valmisteltu ehdotus jäi talteen. Malli palautti kaatumisen jälkeen sekä jonon että ankkurin kulutusta edeltäneeseen tilaan. Vanha ehdotus saattoi palauttaa toisen synteettisen `COLLECT`-pyynnön. | Jo nähdyn sitoumuksen ankkuri säilyy erikseen, keskeytynyt historia suljetaan ja epäselvä tila ohjaa säilytykseen. Kahden aiemman testin odotusta muutettiin tiukemmaksi. |
| Palautettava toiminto tuli ehdotuksen kentästä. Sen kohde saattoi vaihtua tai kuittaus ja esto palauttaa uuden pyynnön. | Palautettava toiminto johdetaan tarkistetusta sitoumuksesta. Kuittaus ja esto eivät anna uutta lukupyyntöä. |
| Havainnoijan, kanavan, käynnistyskerran tai sidotun aineiston vaihdos saattoi jäädä huomaamatta eri vaiheiden välillä. | Luottamuskonteksti sidotaan sisäiseen perustietueeseen ja tarkistetaan kulutukseen ja kuittiin asti. Lopputarkastus laskee valtuutuksen uudelleen. Epäselvä järjestys, aikarajan ylivuoto ja ylimääräinen verkkopolku estävät pyynnön. |

Katselmoinnin 20 lisätestistä 18 osoitti poikkeaman ennen korjausta. Nyt kaikki 20 läpäisevät. Samalla tapahtumajoukolla korjattu malli käy läpi 488 tilaa ja 9 272 siirtymää. Eri tilamäärä seuraa muuttuneesta saavutettavuudesta. Haku kattaa vain malliin sisällytetyt tapahtumat.

**Sovittu tulkinta.** `prefix_gate` ja `vm0a-ownership/1` tarkistavat järjestyksen. `ownership.step` on sarjallisen simulaation päätöskohta. `ownership.appraise` tarkistaa lopputuloksen. Hyväksyin kahdeksan `ownership.*`-syykoodia paikalliseen diagnostiikkaan. Viiden sekunnin ikkuna ulottuu oikeuden käyttämiseen asti. Myöhemmin saapuva kuitti ei uusi oikeutta. Jos vastaus katoaa, uutta lukupyyntöä ei tehdä.

Malli sallii enintään yhden pyynnön yhden sarjallisen ohjaimen uusimmasta tilasta. Vanhan tilan kopiointi usealle kirjoittajalle rikkoisi oletuksen. Todellinen pysyvä kirjoitus, samanaikaisuus, ulkoinen ankkuri, havainnoijan aitous, aika, koeohjelman mittaus ja kopion sisältö odottavat omaa näyttöään. Yhdessä palautetut loki ja ankkuri ovat edelleen avoin P4/N4-kysymys. Kaikki v3:n VM-tulokset ovat synteettisiä.

## Toistettavuus ja rajat

| Tarkistus | Tulos tässä työtilassa |
|---|---|
| Clauden erillinen pohja, tuonti ja korjaus | 340/340 → 388/388 → 408/408. Tuonnissa ja korjauksessa `make review`, `make compare-history` ja `make verify` palauttivat 0. |
| Qwenin lähtöversio, toimitus ja yhdistetty ehdokas | 449/473 → 465/493 → 555/583. Qwen ilmoitti omalta koneeltaan 493/493. |
| Yhdistetyssä haarassa `make test`, `make review` ja `make verify` | Kaikki palauttivat 2. Testivaiheessa 28 eri testimetodia jäi läpäisemättä. Ne ovat samat kuin alkuperäisessä Q3b-toimituksessa tässä ympäristössä. Python raportoi osatesteineen 6 epäonnistumista ja 49 virhettä. |
| IPC | Paikallisen AF_UNIX-kuuntelupistokkeen käyttö estyi. `lab.peer` ja `lab.peer.stop_probe` palauttivat 2. Testejä ei ohitettu eikä ympäristön rajoja muutettu. Uusinta tarvitaan myös mahdollisten koodivirheiden löytämiseksi. |
| Erilliset tarkistukset | `make compare-history` palautti 0. Kolmen aiemman version tunnetut kolme pin-testiä erosivat odotetusti. Erikseen suoritetut kahdeksan lisäsarjaa tuottivat 86 hyväksyttyä ja kaksi tunnettua ohitusta P4 ja N4. |
| VM-osuus | 237/237 VM-testiä, 26/26 tapausta, 19/19 sidontatarkistusta ja 3 524/3 524 estettyä `bound_mutations`-muutosta. Vanhempi elinkaaritesti luokittelee samoista määristä 3 504 estetyksi ja 20 keskeneräiseksi. |
| Linux-labra ja vastaanotin erillisinä | 33/33 sidontaa, 122/122 tapahtumaa tallentui, 20 välitettyä kieltoa, yksi hallittu muutos, 31 HOLD ja 2 STOP. Kaikki 33 sulkivat isännän, 0 uutta ajoa hyväksyttiin. |
| `make preflight` | Paluukoodi 2, `PIN_EMPTY`. Ei runsc-ajoa. Luonnollinen EROFS, virran loppuhävikin toteaminen ja varsinainen karanteeni odottavat koetta. |

### Tarkista alkuperäiset koosteet paikallisesti

Alla olevat komennot suoritetaan projektin juuresta. Aseta `DATA` omaksi koosteiden hakemistoksi. Koosteita ei ole liitetty Git-historiaan. Tarkistimet laskevat näkyvien kenttien johdonmukaisuuden ilman ajo-oikeutta.

```sh
PYTHONPATH=. python3 -B reviews/w02/peer_check.py "$DATA/evidence.json"
PYTHONPATH=. python3 -B reviews/w02/probe_check.py "$DATA/summary(1).json"
python3 -B -m unittest -v reviews.w02.test_peer_check reviews.w02.test_probe_check
python3 -B -m reviews.w02.barrier_control
```

## Seuraavat päätökset

1. [Qwen Q3c](QWEN_Q3C.md) toistaa ensin tämän haaran Linuxissa. Sen jälkeen hän toteuttaa kokeen, jossa valvoja odottaa juuri oikean työntekijän päättymistä ennen tallennuksen jatkoa. Vastakokeen työntekijä jää eloon samasta ilmoituksesta huolimatta. Uutta ydinkoodin takaisinkutsua ei lisätä tässä vaiheessa. Laboratorion oma kirjoituskääre riittää seuraavaan mittaukseen.
2. [Claude C4](CLAUDE_C4.md) mittaa rinnalla vaarattomien paikallisten testitiedostojen todelliset tavut ja vertaa niitä riippumattomaan hyväksyntään. Jakelua tai koeohjelmaa ei käynnistetä. Tavoite on korvata yksi valmiina annettu havainto mitatulla tiedolla.
3. **Omistajan arviointi.** Vertaa saapuvan version tuloksia sen omaan lähtöversioon ja toista yhdistelmä tuoreessa kloonissa. Arvioi päähaara vasta kun koko testisarja ja molemmat IPC-koosteet on tarkistettu. Älä käytä v1:n yhdeksää sulkua uuden kokeen tavoitelukuna. Tehtävä 0.6 on estynyt ja 1.6–1.8 ovat osittain valmiita. Kohderuntimen hyväksyntä edellyttää edelleen erikseen hyväksyttyä jakelua, käynnistysnäyttöä ja rajattua VM-koetta.
