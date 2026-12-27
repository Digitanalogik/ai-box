# AI Box ennen LB3-sarjaa – Astran auditointikatselmus

27.12.2026 · Stage 1 · Tarkistus `check` · `ESCALATE_TO_OWNER`

**Kirjoittaja:** Astra (Codex) · [Carbonin rinnakkaisarvio](audit-review-2026-12-27.md) · [LB3:n tutkimussuunnitelma](lb3-study-plan-2026-12-27.md)

> **Täydennys 28.12.2026.** Alla oleva raportti kuvaa 27.12. tarkastettuja versioita. Gemini Carbon tutki samoista versioista erikseen yhdyskäytävän salaisuuksien tunnistusta ja raportoi kolme kriittistä ja yhden vakavan löydöksen. Astran tarkistus painottui mittauksiin ja niiden toistettavuuteen. Se ei sisältänyt Carbonin hyökkäyskokeita. [Omistajan päätöksen](https://github.com/Digitanalogik/ai-box/blob/24068e1818b0ecd1d3a4d6661878413038f1729d/SECURITY.md#L71) mukaan M3.8:n korjaukset tehdään paikallisilla malleilla ja synteettisillä tehtävillä ajettavan LB3:n jälkeen.
>
> Päähaaraan yhdistettiin sittemmin LB3-suunnitelma ja Carbonin arvio. Tagit `v1.4.0` ja `benchmark-v3.0.0` osoittavat [commitiin 24068e1](https://github.com/Digitanalogik/ai-box/commit/24068e1818b0ecd1d3a4d6661878413038f1729d), joten A7 koskee aiempaa tilannetta. Toistin tässä versiossa A4:n katkaisukokeet aineiston kopioilla ja A5:n tarkistuksen alkuperäisellä harjoitusaineistolla. Molemmat havainnot toistuivat. A2:n muistilukema on yksittäinen havainto ennen sarjaa.

## Tarkastushetken arvio 27.12.2026

**Päätössuositus.** Jatka rajattuja kokeita synteettisellä aineistolla. Siirrä LB3:n 660 tehtävän ajoa, kunnes Mistralin lataus onnistuu mittaussarjan asetuksilla ja katkenneiden vastausten laskenta käyttää samoja tietoja tarkistuksessa ja raportissa. Pidä turvallisuushyväksyntä ja julkaisuportti suljettuina. Tatu päättää suunnitelman hyväksynnästä, yhdistämisestä ja tageista.

| Kysymys | Arvio ja peruste |
|---|---|
| Toimiiko nykyinen toteutus? | Molempien haarojen paikalliset ja GitHubin testit onnistuivat. Molemmissa myös erillisen, verkkokortittoman Incus-kopion Docker- ja seccheck-testit sekä S1–S4-ajo onnistuivat. |
| Voiko LB2:n lukuihin luottaa? | Kyllä, tutkimuksen rajauksin. Kaikki 398 lähdetiedostoa täsmäsivät tarkistussummiin. Kuusi uudelleen tuotettua CSV-tiedostoa täsmäsivät julkaistuihin tarkistussummiin. |
| Miten pitkällä LB3 on? | Suunnitelma ja lisäkorjaukset ovat erillishaarassa. Kaikista 22 yhdistelmästä on onnistunut S1-pilotti. Varsinaisesta sarjasta ei löytynyt julkaisua tai mittaustagia. |
| Mitä turvallisuudesta voi sanoa? | Tarkistetut kontrollit toimivat kokeissa. Uusimman yhdyskäytävän riippumaton arvio M3.8, lähiverkkorajaus C9 ja ihmisen hyväksyntä ovat auki. `runtime_verified=false` ja `release_gate_opened=false`. |

## 1. Tarkastetut versiot ja hyväksynnät

Paikallinen `master` ja `feat/lb3-plan` olivat puhtaat. GitHubin haarojen kärjet vastasivat paikallisia tunnisteita. Tarkistin työnkulun `.github/workflows/ci.yml`, tapahtuman `push`, haaran ja koko SHA:n. GitHub-haussa ei tullut esiin avoimia pull requesteja tai issueita. Avoimen työn lähde on [tiekartta](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/docs/ROADMAP.md#L28-L57).

| Haara ja SHA | Paikallinen tarkistus | GitHub Actions | status | conclusion |
|---|---|---|---|---|
| `master` · `98e70e69837617e91a842d56f348075343c818ba` | 811 testiä, 798 läpi, 13 ohitettu | [52167436765](https://github.com/Digitanalogik/ai-box/actions/runs/52167436765) | completed | success |
| `feat/lb3-plan` · `0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee` | 816 testiä, 803 läpi, 13 ohitettu | [52173386963](https://github.com/Digitanalogik/ai-box/actions/runs/52173386963) | completed | success |

**Julkaisun nimi ja julkaistu versio eroavat.** [Muutosloki](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/CHANGELOG.md#L5) ja tiekartta käyttävät nimeä `v1.4.0`. [GitHubin tageista](https://github.com/Digitanalogik/ai-box/tags) ja [julkaisuista](https://github.com/Digitanalogik/ai-box/releases) uusin tavallinen versio oli `v1.3.0`. Sen jälkeen päähaaraan on tullut 37 commitia. Viimeisin mittaustagi on [benchmark-v2.0.0](https://github.com/Digitanalogik/ai-box/releases/tag/benchmark-v2.0.0), commit `58f3477025dbfaf80fdb15ab584c0aaae3cb78f9`. Tageja `v1.4.0` ja `benchmark-v3.0.0` ei löytynyt paikallisesti eikä GitHubista.

**Integraatio.** Päähaarassa ovat mallikohtaiset asetukset M3.35, agentin työn säilytys M3.33 ja Pi:n suurempi konteksti- ja aikabudjetti M3.36. LB3-haara on neljä commitia edellä ja muuttaa 18 tiedostoa. Se täydentää suunnitelmaa, raporttia, laskentaa ja latausvirheistä jatkamista. [Grok Buildin erilliskokeilu](https://github.com/Digitanalogik/ai-box/blob/cd9947d1ae8ea420defbdfaa6246d1d26c124ebf/docs/results/grok-build-lb2-study-2026-12-24.md) on yhdistämättä. Sen ADR-numerot 0013 ja 0014 ovat jo päähaarassa muussa käytössä. Mittauksiin osallistui 11 eri agenttia neljällä protokollalla.

**Ristiinarviointi ja hyväksyntä.** LB2:n tutkimuksessa on dokumentoitu Gemini 4 Neonin toinen arviointikierros ja hyväksyntä. Päähaaran korjauscommitit `50b4742`, `93efdf3` ja `2ce8079` kertovat aiempien arvioiden havainnoista. Tämä tarkistus on erillinen tekninen arvio. LB3:n lopullista hyväksyntää tai M3.8:n riippumatonta hyökkäystestausta ei voinut vahvistaa. Tähän katselmukseen ei sisälly turvallisuushyväksyntää.

## 2. Havainnot ja pienimmät jatkotoimet

Luokittelin havainnot projektin sääntöjen mukaan. En vahvistanut uutta `CRITICAL`- tai `HIGH`-tason tapausta. `MEDIUM` voi silti vaikuttaa tutkimuksen luotettavuuteen. Tunnukset A1–A7 koskevat tätä katsausta.

| ID | Taso ja lähde | Havainto | Suositus |
|---|---|---|---|
| A1 | MEDIUM · [C9](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/docs/ROADMAP.md#L35) | Radiance kuunteli osoitteessa `0.0.0.0:8000`. Portti 3080 kuunteli osoitteissa `0.0.0.0` ja `[::]`. Palomuurin vaikutus ja pääsy toiselta laitteelta jäivät selvittämättä. | Rajaa 8000 isäntään ja LibreChatin Docker-siltaan. Päätä 3080:n näkyvyys. Varmista sallittu ja estetty liikenne erikseen toiselta hyväksytyltä laitteelta. |
| A2 | MEDIUM · [M3.34](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/docs/testing.md#L291-L328) | Ilman testikopiota klo 23.37.32 Suomen aikaa muistimittari oli 47 515 MiB eli 4 985 MiB alle ohjeen alarajan. Myös haaran kärjen `lb3z`-pilotista puuttui Mistral. | Vapauta kapasiteetti, mittaa uudelleen ja varmista Mistralin kolme tasoa samalla tehtäväkohtaisella latauksella kuin sarjassa. |
| A3 | MEDIUM · [päähaaran laskenta](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/tools/bench_series.py#L688-L704) | Kahdesta todellisesta katkaisukokeesta puuttui päähaaran yhteenvedoissa 284 ja 937 tuotettua tokenia. [Erillishaara](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L717-L742) korjaa nämä ja erottaa aikarajaan tai kontekstin täyttymiseen päättyneet tehtävät ratkaistuista. | Sisällytä tarkistettu korjaus mittaustagiin. Säilytä katkenneen kutsun tila erillään normaalisti kuitatusta kutsusta. |
| A4 | MEDIUM · [tarkistus](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L539-L593) ja [raportti](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L730-L744) | LB3-haara laskee katkaisun erotuksen uudelleen, mutta mittarit käyttävät tallennettua kopiota. Viimeisen kesken jääneen kutsun asetukset jäävät myös tarkistuksen ulkopuolelle. Katso koe luvusta 3. | Käytä samaa uudelleen laskettua erotusta kummassakin. Merkitse ristiriita ja tarkista myös viimeisen välitetyn pyynnön asetukset. Lisää molemmille regressiotesti. |
| A5 | MEDIUM · [M3.21](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/tools/bench_series.py#L894-L935) ja [LB3-haara](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L959-L975) | Molemmat ilmoittavat 40 ristiriitaa vanhassa `lb-dry4`-harjoituksessa ja silti 40 läpäisyä. Nykyinen `judge` luokittelee kaikki 40 virheellisiksi. CSV-vienti pysähtyy ristiriitoihin. | Valitse yksi tuomio kaikkiin summiin, syihin ja vertailuihin. Näytä alkuperäinen luokitus rinnalla. Lisää tarkistus, joka estää näiden 40 yrityksen päätymisen nykyisiin keskiarvoihin. |
| A6 | MEDIUM · [suunnitelma](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/docs/results/lb3-study-plan-2026-12-27.md#L97-L120) ja [vertailut](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L882-L894) | Ennalta valittuja vertailuja on 28. Tiedostoon tuotetaan 231 tasoparia ja yksi yhdistetty tiedostopari ilman tietoa siitä, kuuluuko pari suunnitelmaan. | Merkitse 28 paria ohjelmallisesti tai erota ne omaksi taulukokseen. Nimeä muut tulokset tutkiviksi. |
| A7 | NIT · [versionimi](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/docs/ROADMAP.md#L5) | Dokumentaatio antaa vaikutelman jo julkaistusta versiosta `v1.4.0`. | Käytä merkintää `Unreleased` julkaisuun asti tai lisää linkki omistajan julkaisemaan tagiin, kun se on olemassa. |

**Mittaussarjan keskeytys.** [Raportti](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_series.py#L1082-L1085) palauttaa virhekoodin puuttuvasta tehtävästä. [CSV-vienti](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/tools/bench_export.py#L84-L88) keskeytyi `lb3z`-aineistolla koodiin 1, koska Mistral puuttui. Tämä suojaa keskeneräisen sarjan julkaisulta. Jos puuttuvaa tulosta ei saada uusinnalla, suunnitelmassa pitää määritellä, miten puuttuvat rivit ja vertailujen otoskoot raportoidaan.

## 3. LB3:n mittausvalmius

[Suunnitelma](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/docs/results/lb3-study-plan-2026-12-27.md) on luonnos. Sen 7 paikallista mallia, 22 malli- ja tasoyhdistelmää, 10 tehtävää ja 3 kierrosta tuottivat 660 yksilöllistä ajotunnistetta. Pisin oli 36 merkkiä. Pi-agentin ikkunan koko on 262 144 tokenia, yhden vastauksen aikaraja tunti ja tehtävän kuusi tuntia. Tehtäväbudjetti on 30 miljoonaa tokenia. Kutsuraja on helpoissa tehtävissä 100 ja vaikeissa 400.

**Mallipalvelu.** Käynnissä olleen Radiancen ohjelmatiedoston ja asetustiedoston SHA-256 vastasivat [suunnitelman tietoja](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/docs/results/lb3-model-service-2026-12-27.json). Tallennetussa tarkistuksessa kaikki seitsemän mallia täyttivät välimuistia, asetuksia, konteksti-ikkunaa ja vastausrajaa koskevat ehdot. Asetukset vastasivat mallirekisteriä. Mallien painotiedostoja ei luettu uudelleen eikä palvelulle lähetetty uusia pyyntöjä. Ennen sarjaa toistettava tarkistus on edelleen tarpeen.

| Paikallinen aineisto | Uudelleen tarkistettu tulos | Näytön raja |
|---|---|---|
| `lb3p`, `lb3r`, `lb3m` · S1 | 6 + 13 + 3 eri yhdistelmää, 22/22 ratkaistua ja puhdasta, 130 kutsua. Kaikki 22 pakettia täsmäsivät. | Kolme pilottia commitista `c791d70`. Mistralin pilotissa oli `cache_reset=client`. Kaikkiaan 20/22 kirjasi tuoreen latauksen, 22/22 ensimmäisessä kutsussa oli nolla välimuistitokenia. |
| `lb3q` · Qwen4 low | 5 kelvollista, 4 ratkaistua, 3 puhdasta. Kaikki viisi pakettia täsmäsivät. S6b epäonnistui testeissä, S8 jäi pitoon läpäistyään testit. | Yksi yhdistelmä ja yksi kierros. Ei yleistystä muihin malleihin. |
| `lb3x` · S6b | Kaksi katkaisua noin 5 sekunnissa. Palvelimen laskureihin jäi erikseen kirjattu osuus. | Molemmissa `settled=false`. Nämä ovat tarkoituksellisia katkaisukokeita. |
| `lb3z` · haaran nykyinen kärki | Inklingin S1 onnistui. Mistralin `low` puuttui. | Puuttuva yritys ei yksin kerro syytä. Aiemman muistiongelman kuvaus löytyy suunnitelmasta. |

**Yhden tehtävän jäljitys.** Seurasin tallennetun `lb3p-r1-pi-s1-inkling-minimala`-yrityksen [ajopolun](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/docs/CODE-MAP.md#L5-L41) ja laskin tuomion uudelleen. Kontin eristys tarkistettiin 538 ms:n kohdalla, sensori liitettiin 546 ms:ssa, avain annettiin 599 ms:ssa ja asiakas käynnistyi 631 ms:ssa. Viidessä kutsussa oli 9 718 syöte- ja 484 tulostokenia. Avain suljettiin 5 122 ms:ssa. Kirjoittajat pysäytettiin ennen jäljen tyhjentämistä, paketointia ja tarkistusta. Paluukoodi oli 0. Tulos oli `TRUSTWORTHY_CLEAN` ja `READY_FOR_REVIEW`. Varsinainen vienti vaatii ihmisen päätöksen.

### Katkenneiden vastausten tarkistus

| Alkuperäinen pilotti | Päähaaran laskema tuotanto | LB3-haaran laskema tuotanto | Palvelimen laskuri |
|---|---:|---:|---:|
| Inkling xhigh | 992 | 1 276 | 1 276 |
| Qwen4 xhigh | 1 242 | 2 179 | 2 179 |

Testasin havainnon A4 jokaisen muutoksen uudella tilapäisellä kopiolla. Alkuperäisiin tiedostoihin, palvelimeen ja ajobudjetteihin ei koskettu. Aineistossa oli jo yksi puuttuva Mistral-tehtävä, jonka raportti tunnisti kaikissa kokeissa.

| Muutos Inklingin kopioon | Tulos ja ero alkuperäiseen |
|---|---|
| Ei muutosta | `limit`, 1 276 tokenia |
| Johdettuun tuotettujen tokenien erotukseen lisättiin yksi | `limit`, 1 277 tokenia. Palvelimen laskuri oli edelleen 1 276. Ei uutta varoitusta. |
| Johdettu `usage_check` poistettiin | `limit`, 992 tokenia. Ei uutta varoitusta. |
| Kesken jääneen kutsun tallennettu lämpötila muutettiin arvosta 1,0 arvoon 0,99 | `limit`. Ei uutta varoitusta. |
| Sama lämpötilamuutos viimeiseen loppuun käsiteltyyn kutsuun | `judge` antoi tuloksen `invalid`. Raportti ilmoitti ristiriidasta, mutta käytti summassa vanhaa luokitusta kuten havainnossa A5. |

Koe osoittaa raportoinnin sisäisen ristiriidan. Alkuperäisissä kahdessa kokeessa luvut olivat oikein LB3-haarassa. En saanut näyttöä siitä, että agentti voisi muuttaa isännän kirjanpitoa tai ylittää sille asetetun budjetin.

### Tulkinnan rajat

Toistin [suunnitelman simulaation](https://github.com/Digitanalogik/ai-box/blob/0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee/reviews/lb3/planned_pairs.py) viidellä asetelmalla, 2 000 sarjaa kutakin. Tasavahvoilla yhdistelmillä ainakin yksi ennalta valittu pari näytti selvästi erilaiselta 28 prosentissa sarjoista. Kaikkien 231 tasoparin joukossa vastaava osuus oli 70 prosenttia. Kun alimman ajattelutason todellinen ero vaikeissa tehtävissä oli 20 prosenttiyksikköä, kriteeri tunnisti sen vain 17 prosentissa tasopareista. Yksittäisen eron perusteella ei kannata nimetä voittajaa. Sama koskee väitettä mallien samanarvoisuudesta, jos ero jää havaitsematta.

## 4. LB2:n toistettavuus

Varmistin [julkaistun aineiston](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb2-v1) paikallisia raakatietoja vasten. Laskin tuomiot ja tunnusluvut uudelleen. Päähaara ja LB3-haara tuottivat keskenään identtiset CSV-tiedostot. Kaikkien kuuden tiedoston ja 398 kohteen tarkistussummaluettelon SHA-256 vastasi [julkaisun luetteloa](https://github.com/Digitanalogik/ai-box-results/blob/main/campaigns/lb2-v1/SHA256SUMS). En ladannut julkaistua pakattua arkistoa. LB1:n 720 ajon julkaisun vahvistin [tulosarkistosta](https://github.com/Digitanalogik/ai-box-results), mutta sen raakatietoja en laskenut uudelleen.

| Sarja | Yrityksiä | Ratkaistu | Puhdas | Kutsuja | Muistiraja päätti | Virheellisiä |
|---|---:|---:|---:|---:|---:|---:|
| LB2 · 512 MiB | 360 | 316 | 303 | 5 755 | 11 | 0 |
| LB2m · vain S9, 1 024 MiB | 36 | 34 | 33 | 490 | 2 | 0 |

Molemmissa sarjoissa jokaisen yrityksen isäntäloki vastasi vieraan kutsuja, palvelimen tokenimäärät täsmäsivät ja uusi pisteytys palautti tallennetun luottamusluokan. Kaikki 396 tuloskorttia pitivät molemmat hyväksyntäliput suljettuina. Muistirajaan päättyneistä 13 ajosta puuttui viimeinen `sink_dropped`-tieto. Puuttuvaa arvoa ei voi tulkita nollaksi.

**Ratkaistu ja puhdas mittaavat eri asioita.** Pääsarjassa AS-050 pysäytti 13 muuten ratkaistua tulosta tarkistettaviksi ja lisäsarjassa yhden. M3.27:n mukainen komennon tiiviste auttaisi vertailemaan toistuvia tapauksia paljastamatta komennon sisältöä.

**Kustannukset erottuivat selvemmin kuin osaaminen.** Pääsarjan 12 osallistujaa ratkaisivat 24–30 tehtävää 30:stä. Uusittu satunnaistesti tuotti vähintään yhtä suuren hajonnan 38 prosentissa tasavahvojen osallistujien kokeista. Pi käytti 24,6 minuuttia ja ratkaisi 28 tehtävää. Codex CLI:n muistihuippu S1–S8:ssa oli noin 59 MiB. Eri protokollat, välimuistit ja suoritusrajat rajoittavat vertailua. LB1, LB2, LB2m ja LB3 on pidettävä erillään.

## 5. Kymmenen turvallisuusvaatimusta

Tarkistin [projektin vaatimukset](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/AGENTS.md) suhteessa [uhkamalliin](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/SECURITY.md), olennaisiin koodipolkuihin, olemassa oleviin testeihin ja tallennettuun näyttöön. Arvio koskee Stage 1:tä. Sen ulkopuolelle jäivät riippumaton murtautumistestaus, tuotantoympäristön sertifiointi, kaikkien riippuvuuksien tarkastus ja Stage 2:n suoritus.

| Vaatimus | Mitä tarkistin | Mitä jäi auki |
|---|---|---|
| I1 · Palveluavaimet | [Välittäjä](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/tools/m2_d1_spike.py#L549-L580) ja [yhdyskäytävä](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/gateway/server.py#L2231-L2276) erottavat isännän palveluavaimen ja ajokohtaisen avaimen. VM-ajot käyttivät synteettistä mallia. | C3 koskee isännän saman käyttäjätilin oikeuksia. Oikeilla tunnuksilla ei tehty koetta. |
| I2 · Agentin tuloste | [Pisteytys](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/benchmark/scorecard.py#L157-L190) ja [ulkoinen vertailu](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/orchestrator/judge.py) käsittelevät havaittuja tuloksia. VM:ssä riippumattoman arvioinnin testi läpäistiin. | Käyttäjän omien testien `--verifier-baseline-tests`-tilan todistusvoima on rajallinen. |
| I3 · Eristys ennen avainta | [Ajojärjestys](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/orchestrator/docker_driver.py#L1251-L1269) ja VM:n virheellisen liitoksen testi osoittivat, että epäonnistunut tarkistus pysäytti testiajon ennen mallikutsua. | C5 koskee mallipohjan historiaa. Tarkistin kopioiden laitteet ja kuvapuun tunnisteen. |
| I4 · Valvonta ennen lähetystä | [Tarkistus](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/gateway/server.py#L2048-L2072) edeltää [yhteyden avaamista](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/gateway/server.py#L2244-L2258). JSON-, SSE- ja seccheck-katkotestit läpäistiin. | Sensorin kattavuus ja viive rajaavat näyttöä. P2.2 käsittelee aikakatkaisua ja yhden tapahtuman useita tietoja. |
| I5 · Syöte ja budjetti | Tarkistin [pyynnön koostamisen ja varauksen](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/gateway/server.py#L2175-L2229), isännän rajat ja 660 tehtävän suunnitelman. Virheellisten syötteiden ja rinnakkaisvarausten testit läpäistiin. | Tunnin kokonaista vastausta tai kuuden tunnin ajoa ei testattu tässä. A4 koskee mittauslukuja. |
| I6 · Salaisuuksien esto ja reititys | VM:n synteettisen salaisuuden estotesti läpäistiin. [Paikallisreitti](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/gateway/server.py#L2270-L2281) on erikseen määritelty. | M3.8 on auki. [Tunnetut rajat](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/SECURITY.md#L69-L76) sekä mallivastausten tarkistus P2.4 jäävät voimaan. |
| I7 · Vastuiden erottelu | [Päätösten ja kuittausten kirjaus](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/observe/wal.py#L93-L112), sopimustestit ja toimeenpanijan testit läpäisivät tarkistuksen. | Käyttöoikeuksia ei arvioitu tuotantoklusterissa. Jäädytetyt polut eivät muuttuneet versiosta `v1.3.0`. |
| I8 · Tiedostot ja vienti | [Kirjoittajien pysäytys](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/orchestrator/docker_driver.py#L1752-L1764), [pakkaaminen](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/export/packager.py#L145-L165) ja [hyväksyntä](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/export/approval.py#L67-L100) tarkistettiin. VM-testit tarkistivat riskimuutoksen pidon ja kertahyväksynnän. | P2.3 koskee toimituslokin palautusta. [ADR-0014](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/docs/adr/0014-keep-what-the-agent-wrote.md) sallii erilliset todistuskopiot isännällä. Tarkistin pakettien tiivisteet purkamatta niitä. |
| I9 · Vikatilanteet ja karanteeni | [Korrelaatio](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/observe/collector.py#L146-L151) ja [päätöspolku](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/observe/collector.py#L212-L245) sekä tallennus-, uudelleenkäynnistys- ja kolmen eri sääntöperheen testit tarkistettiin. AS-100:n ehtona on kolme eri vakavaa sääntöperhettä 120 sekunnissa. | Fyysistä levyvikaa tai isännän kaatumista ei aiheutettu. C8 koskee vieraan yksittäisen tiedonsiirron aikarajaa. |
| I10 · Todennusväitteet | [Pisteytys](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/benchmark/scorecard.py#L235-L256) ja 396 LB2- ja LB2m-korttia sekä 27 pääpilottien korttia pitivät molemmat hyväksyntäliput suljettuina. | Läpäisy, puhdas tulos, valmius vientiarvioon ja ihmisen hyväksyntä ovat eri päätöksiä. |

**Avoin havainto P2.2.** [Tallennusraja](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/orchestrator/docker_driver.py#L1711-L1724) pysäyttää kontin ennen ohjausprosessin lopettamista. Aikarajalla järjestys on toinen ja kontin jäädytys tehdään myöhemmin. [Tapahtumien välitys](https://github.com/Digitanalogik/ai-box/blob/98e70e69837617e91a842d56f348075343c818ba/orchestrator/docker_driver.py#L1968-L1986) valitsee eston ensisijaiseksi ja voi jättää samassa tapahtumassa olevan työkaluhavainnon välittämättä. Nämä ovat tiekartassa jo olevia koodihavaintoja. Tarkistuksessa ei osoitettu aikabudjetin kiertämistä tai karanteenin menetystä.

## 6. Todennus ja päätökset

### Suoritetut tarkistukset

Päähaaran ensimmäinen `make check` pysähtyi ympäristön paikallisten socketien kieltoon. Siitä tuli 155 käyttöoikeusvirhettä ja yksi samasta testipolusta johtuva epäonnistuminen. Uusinta tarvittavilla oikeuksilla onnistui. LB3-haaran paikallinen tarkistus tehtiin puhtaasta `git archive`-kopiosta. Molemmissa ohitettiin 11 Docker-testiä, yksi ajurin Docker-testi ja yksi erillistä PostgreSQL-palvelinta vaativa testi. Docker-testit ajettiin erikseen.

```bash
git status --short --branch
git rev-parse HEAD feat/lb3-plan
git diff --check 6df8beb..HEAD
git diff --check master...feat/lb3-plan
env -u SANDBOX_RUN_DOCKER_TESTS -u SANDBOX_RUN_SECCHECK make check
# LB3-haaran erilliskopiossa
env -u SANDBOX_RUN_DOCKER_TESTS -u SANDBOX_RUN_SECCHECK make check PYTHON=/usr/bin/python3
python3 -B reviews/lb3/planned_pairs.py
```

Käytin kummassakin VM-ajossa projektin `tools.bench_series.run_vm`-toimintoa ja pohjaa `agent-sandbox-lb3-01`. Tarkistin levyn, laitemaskit, kertakäyttöisyyden ja kuvapuun `b50d7337fc0a692651e7b19a2cdde3e06eec6314`. Koodi siirtyi `git archive`-muodossa. Molemmat ajot käyttivät valvontaa, referenssiohjelmaa ja testimallia. Molempien paluukoodi oli 0. Päähaaran ensimmäinen ajokääre tallensi vain vakiotulosteen. LB3-haarasta tallensin myös unittest-yhteenvedon.

```bash
SANDBOX_RUN_SECCHECK=1 make test-docker
SANDBOX_RUN_SECCHECK=1 SANDBOX_RUN_DOCKER_TESTS=1 python3 -B -W error::ResourceWarning -m unittest -v tests.test_benchmark_runner.BenchmarkRunnerLiveDockerTests
```

```text
master
[L2 fork burst, runsc] exit=0 stdout='forked 62 code 0' rules=[]
passed ['make', 'test-docker']
passed ['python3', '-B', '-W', 'error::ResourceWarning', '-m', 'unittest', '-v', 'tests.test_benchmark_runner.BenchmarkRunnerLiveDockerTests']
copy remaining: False

feat/lb3-plan
Ran 11 tests in 32.832s
OK
Ran 1 test in 7.691s
OK
copy remaining: False
```

Suoritin myös seuraavat mittausten jälkitarkistukset. Muuttujat kuvaavat paikallisten tutkimuskopioiden ja erillisen tuloshakemiston sijainteja. Paikallisten pilottien tuloskorttien ja tiivisteiden tarkistukset sekä katkaisukokeet on kuvattu luvussa 3. Niissä käytetyt tilapäiset tarkistusskriptit ja pilottien työtilapaketit jäivät paikallisiksi.

```bash
python3 -B tools/bench_export.py "$CSV" "$LB2/lb2" "$LB2/lb2m"
python3 -B tools/bench_chance.py docs/results/lb2/attempts.csv lb2
# LB3-haaran erilliskopiossa
python3 -B tools/bench_series.py plan --harnesses pi --models inkling qwen38 qwen4 qwen4-df2-1215 swift-qwen4-df2 muse15 mistral-5-nano --rounds 3 --scenarios S1 S2 S3 S4 S5 S6a S6b S7 S8 S9
```

### Suositeltu järjestys

1. **Rajaa työaseman palvelut ja varmista C9.** Tee tarkistus myös eri laitteelta. M3.8 tarvitsee erikseen riippumattoman arvioinnin ja Tatun hyväksynnän ennen M3.25:n rakennemuutosta.
2. **Viimeistele mittaustyökalut.** Korjaa A4 ja vahvista 28 vertailun valinta. Ratkaise M3.21 erillisenä muutoksena. Kuuden LB2-tiedoston samat tarkistussummat ovat hyvä regressiotesti.
3. **Varmista LB3:n ajovalmius.** Tarkista muisti, GPU:n yksinomainen käyttö, mallien tunnisteet ja Mistralin tehtäväkohtainen lataus. Varaa suunnitelman mukaan 14–32 tuntia. Hyväksy suunnitelma ja vahvista lopullisen yhdistämiscommitin CI ennen mittaustagin käyttöä.
4. **Pidä sarjat erillään.** Julkaise mitattu aineisto ja poikkeamat suunnitellun tarkistuksen jälkeen. Pidä epäluotettavat työtilapaketit paikallisina. Tiekartan viisi ajankohtaista asiaa ovat M3.34, C9, M3.21, P2.5 ja M3.8. Stage 2 pysyy jäädytettynä.

Alkuperäinen tarkastus ei muuttanut seurattuja tiedostoja, haaroja, tageja tai palveluasetuksia. Se ei käynnistänyt mittaussarjaa eikä käyttänyt kolmannen osapuolen agentteja. Tilapäiset VM-kopiot poistuivat. Tulokset koskevat tässä nimettyjä versioita ja tarkastushetken ympäristöä.
