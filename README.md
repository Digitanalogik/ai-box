# AI Agent Sandbox 🧊

**W02 · yhdistetty katselmointiehdokas · 13.12.2026**

Aloita [uudesta katselmuksesta](reviews/w02/README.md) ja [työnjaosta](docs/next.md). Haara `integration/w02-review` odottaa IPC-kokeen uusintaa. Käytä lyhyttä, erillistä kloonia. Q3 vaatii oikeat paikalliset Unix-pistokkeet. [Mittausten yhteenveto](docs/results/w02-review.json) erittelee alkuperäisen toimituksen ja tarkistusympäristön.

Tavoitteena on ajaa autonomista koodausagenttia rajatussa työtilassa ja osoittaa alustan omista havainnoista, mitä tapahtui. Ajo saa valmistua itsenäisesti. Tulos voi poistua vain erillisen tarkastuksen kautta.

**Tämä versio on rajattu kiinteään Linux-kokeeseen ja synteettiseen aineistoon.** Kaikki 33 Linux-tapausta päättyvät päätökseen `HOLD` tai `STOP_AND_QUARANTINE`. Pysäytyksen toteutumista ei ole todennettu. Agentin, mallipalvelun ja viennin käynnistys on edelleen suljettu. Älä aja alkuperäisen VM-0-paketin isäntä- tai vieraskomentoja.

## Aloita tästä yhteisestä versiosta

- [Katselmus ja integraatio](docs/integration.md) kattaa Qwenin Q1–Q2:n, Clauden korjaukset ja C1:n, VM-0:n rajauksen ja toistetut kokeet. [Mittaustiedot](docs/results/integration.json) erottavat yhteisen version [lähtömittauksista](reviews/2e5c258/results.json).
- [Työnjako W02](docs/next.md) ohjaa Qwenin [Q3b-kokeeseen](reviews/w02/QWEN_NEXT.md) ja Clauden [VM-0a v3 -malliin](reviews/w02/CLAUDE_NEXT.md). Tee uudesta bundlesta oma tuore klooni. ZIPistä aloitettu Qwen-historia on jo sovitettu tähän alkuperäiseen Git-historiaan.
- Projektissa on 56 päätösaihetta, 58 tehtävää ja 49 vertailukoetta. [Aiempi työpuuohje](docs/parallel.md) ja `tools/worktrees.py` koskevat W01:tä. Tätä kierrosta varten riittää erillinen klooni tai lähdekopio.
- Käytä laboratoriota varten tuoretta yksityistä hakemistoa. Pysyvän isäntätilan muoto on v2. Älä korvaa vanhaa tilaa, jatka vanhoja ajoja tai kierrä selvittämätöntä lukitusta. [Turvallisuusrajat](SECURITY.md) kuvaavat käyttöehdot.

## Testikierros

```sh
make review
make compare-history
make verify
PYTHONPATH=. python3 -B reviews/4846e9c/receiver_review_0884d58.py --lab
```

Ensimmäinen komento ajaa nykyiset projektitestit, työpuuapurin testit ja erilliset katselmointitestit. Kaksi ulkoista eheystarkistusta P4 ja N4 jäävät avoimiksi. Toinen komento tarvitsee täydellisen Git-kloonin ja erittelee vanhojen sarjojen kolme muuttunutta versiotestiä. Kaksi viimeistä vaativat alla kuvatun Linux-ympäristön. `make preflight` estyy tietoisesti koodiin `PIN_EMPTY`. Sen ajo ei kuulu läpäisevään testiketjuun.

## Projektin dokumentit

| Tarve | Tiedosto |
|---|---|
| Ymmärrä tehdyt valinnat ja hyväksymisraja | [Arkkitehtuuri](docs/architecture.md) |
| Katso mistä ratkaisut tulivat | [Koko keskustelun tulkinta](docs/synthesis.md) |
| Tarkista rajat, vastuut ja palautuminen | [Toimintamalli](docs/operations.md) |
| Vertaa alkuperäisten kokeiden ehtoja | [Koematriisi](docs/validation.md) |
| Tarkista kolmas ehdotus ja sen lähteet | [Tekninen arvio](docs/verification.md) |
| Katso seuraavat toteutustyöt ja portit | [Backlog](docs/backlog.md) |
| Tarkista yksittäinen päätös ja sen peruste | [56 päätöstä](docs/decisions.md) |
| Tarkista laboratoriotulos ja rajat | [Koeraportti](docs/lab-results.md) |
| Lue koneelliset sopimukset | [Audit](contracts/audit_event.schema.json) · [Politiikka](policy/sandbox.json) · [Malliraja](contracts/harness.md) |
| Tarkista luottamusrajat ja virhetilanteet | [Turvallisuus](SECURITY.md) |

## Selattava työjono

Aja `make backlog` ja avaa `out/AI-Agent-Sandbox-W02-backlog.html` paikallisesti. Näkymä toimii lataamatta ulkoisia resursseja. Työt, päätökset ja koeehdot linkittyvät toisiinsa. Muokkaa lähteenä olevia dokumentteja ja luo näkymä uudelleen. `make test` tarkistaa viitteet.

## Käynnistys

`make test` ajaa sopimustestit ilman pääkäyttäjää, tunnuksia, verkkopalveluja tai konttimoottoria. Tarvitset Pythonin 3.11 tai uudemman sekä JSON Schema Draft 2020-12 -tuen. Testattu Python 3.12.16 + jsonschema 4.26.0 ja Python 3.13.5 + jakelun jsonschema 4.19.2. Käytä valmiiksi hyväksyttyä pakettia tai erillistä virtuaaliympäristöä. `requirements.txt` nimeää yhden testatun suoran riippuvuuden. Transitiivisia riippuvuuksia ei ole vielä lukittu.

```sh
make test
```

`make lab` vaatii Linux x86-64:n, tavallisen käyttäjän, C-kääntäjän ja staattisen libc:n, Linuxin kehitysotsakkeet, bubblewrapin, libseccomp.so.2:n, seccomp-ilmoitukset, inotify-tuen sekä sallitut käyttäjä- ja liitosnimiavaruudet. Käännöshakemiston tulee sallia testibinäärin suoritus. Koe keskeytyy puuttuvaan tukeen. Käytä erillistä soveltuvaa laboratorio-VM:ää, jos käyttöympäristö ei tue koetta.

```sh
make lab
```

Tulos kirjoitetaan omaan `out/<sarja>/`-hakemistoon. Jokainen tapaus saa uuden juuripuun ja yhden tiedoston alustatason havainnoille. `summary.json` syntyy vain kokonaan onnistuneesta sarjasta. `make verify` ajaa molemmat vaiheet. CI määrittelee sopimustestit. Linux-koe edellyttää erikseen valittua laboratoriota.

C1:n komentorivityökalu tarkistaa asetetun version, julkaisulähdeviitteen, tiedostotiivisteen ja pakolliset metatiedot. `RUNSC_SHA256` on mahdollinen lisävertailu. Se ei korvaa puuttuvaa kiinnitystä. `metadata_verified` kertoo rajatusta tarkistuksesta. Jakelun, ajon ja seurannan hyväksyntä pysyvät erillisinä. Ohje koskee vain omistajan hyväksymää laboratorioympäristöä.

## Mikä on jo ajettavissa?

- `controller/policy.py` lukee yhden politiikkatiedoston. Testin kirjoitettavat liitokset ja tavallisten kirjoitusten kohteet tuotetaan samasta listasta. Tunnisteisiin sidotaan tiedoston tarkka SHA-256.
- `lab/probe.c` ja `sensor/linux.py` erottavat välitetyn kiellon, kirjoitettavan tiedoston sulkemisen sekä havaittavan sisältömuutoksen. Koe ei luota työohjelman tulosteeseen.
- `observe/` validoi normalisoidut tapahtumat ja erottaa havainnon päätöksestä. `controller/review.py` mallintaa hyväksymisen, hylkäyksen ja kertakäytön yhden prosessin sisällä.
- `observe/queue.py` ja `observe/receiver.py` toteuttavat paikallisen jonon, sidoksen tarkistamisen ja työnjaon sulkemisen. `HostGate.open_state` säilyttää paikallisen tilan yritysten yli. Vertaisprosessin todentaminen ja riippumaton valvoja kuuluvat tehtävään 1.6.
- [VM-0:n havaintokoe](lab/vm0/README.md) tulkitsee synteettisiä kehyksiä. Käynnistintä ei ole mukana.
- `gateway/contract.py` tarkistaa ensimmäisen synteettisen chat-pyynnön vain paikallisesti.
- `tools/runsc_preflight.py` vertaa runsc-binääriä kiinnitettyyn versioon ja tiivisteeseen (`sensor/gvisor/pinned.json`) ja tallentaa metadatatuloksen. Kiinnitys on tyhjä, joten polku sulkeutuu ennen luotettua runsc-binääriä (0.6). `lab/gvisor.py` valmistelee tavoiteruntimakoetta (1.2, 1.8) ja estää käynnistyksen, ennen kuin kytkentä on olemassa.

## Seuraava muutos

Etene järjestyksessä **0.6 → 1.6 → 1.2 → 1.8** valitulla gVisor-versiolla erillisessä testi-VM:ssä. Erota hiljainen luonnollinen EROFS-kielto tekemättä jätetystä avauksesta. Käytä jokaiselle tapahtumalle ulkopuolista yksilöivää todistetta. Älä korvaa puuttuvaa havaintoa testiohjelman kertomuksella.

Versiohallinnassa ovat koodi, päätökset, töiden tilat ja puhdistettu yhteenveto. Säilytä tuotantoaineistot ja raakatelemetria erillään Gitistä. Ulkoista julkaisua tai avoimen lähdekoodin lisenssiä ei ole valittu.
