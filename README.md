# AI Agent Sandbox 🧊

**v0.3.1 · Kolmen tekijän työjakso W01 · 12.12.2026**

Tavoitteena on ajaa autonomista koodausagenttia rajatussa työtilassa ja näyttää alustan omista havainnoista, mitä tapahtui. Ajo saa valmistua itsenäisesti. Muutos voi poistua vain erillisen tarkastuksen kautta.

**Tämän version käyttöraja on kiinteä Linux-koe synteettisellä aineistolla.** Tässä ei ole yleistä komentojen suorittajaa, toimivaa LLM-palvelua tai julkaisuvaltuuksia. Kaikki oikeat laboratorioajot jäävät tilaan `HOLD` tai `STOP_AND_QUARANTINE`. Jälkimmäinen on päätös. Toimeenpanija on kesken.

Koko aiempi suunnitteluketju on yhdistetty 56 päätösaiheeksi, 58 tehtäväksi ja 49 vertailukokeeksi. Vertailukokeet ovat suunnitelma. Ajettavan version erilliset tulokset ovat 53 paikallista testiä sekä 33 Linux-ajoa. Versionumero kuvaa projektin julkaisua. Aiemman tiekartan 0.3-mallivälittäjä on vielä toteutustyötä.

## Aloita rinnakkainen työ

Omistaja avaa [Git Worktree -ohjeen](docs/parallel.md). Projektin ensimmäisen rinnakkaisen työjakson perustaminen puhtaasta päätyöpuusta onnistuu seuraavasti.

```sh
python3 -B tools/worktrees.py plan
python3 -B tools/worktrees.py start
git worktree list
```

Avaa kullekin tekijälle oma sisarhakemisto. Tekijä aloittaa lukemalla [AGENTS.md](AGENTS.md). Työhaarat ovat `w01/sensor`, `w01/receiver` ja `w01/contracts`. Omistaja katselmoi luovutukset, yhdistää ne erillisellä haaralla ja siirtää hyväksytyn commitin päähaaraan. Uuden bundlen päähaara on `master`. Aiemmin käytetty `main` toimii myös paikallisen apurin kanssa.

V0.3.1 muuttaa kehitystyön järjestämistä. Ajettavan PoC:n politiikka ja aiempi koeaineisto pysyvät versiossa 0.3.0. Myös `make backlog` säilyttää alkuperäisen työjonon tiedostonimen. Työpuuapurilla on oma erillinen testisarjansa `python3 -B -m unittest -v tools.test_worktrees`.

## Aloita tästä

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

Aja `make backlog` ja avaa `out/AI-Agent-Sandbox-v0.3.0-backlog.html` paikallisesti. Näkymä toimii lataamatta ulkoisia resursseja. Työt, päätökset ja koeehdot linkittyvät toisiinsa. Muokkaa lähteenä olevia dokumentteja ja luo näkymä uudelleen. `make test` tarkistaa viitteet.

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

Valitun, jo varmennetun runsc-binäärin metadata voidaan tarkistaa komennolla `make preflight RUNSC_SHA256="$TRUSTED_RUNSC_SHA256"`. Vertailutiiviste pitää saada hyväksytystä julkaisutiedosta. Puuttuva binääri, väärä tiiviste, tuntematon muoto tai puuttuva kyvykkyys estää tarkistuksen läpäisyn. Onnistunut tulos sallii seuraavan integroidun kokeen. Se ei avaa vientiä.

## Mikä on jo ajettavissa?

- `controller/policy.py` lukee yhden politiikkatiedoston. Testin kirjoitettavat liitokset ja tavallisten kirjoitusten kohteet tuotetaan samasta listasta. Tunnisteisiin sidotaan tiedoston tarkka SHA-256.
- `lab/probe.c` ja `sensor/linux.py` erottavat välitetyn kiellon, kirjoitettavan tiedoston sulkemisen sekä havaittavan sisältömuutoksen. Koe ei luota työohjelman tulosteeseen.
- `observe/` validoi normalisoidut tapahtumat ja erottaa havainnon päätöksestä. `controller/review.py` mallintaa hyväksymisen, hylkäyksen ja kertakäytön yhden prosessin sisällä.
- `observe/queue.py` ja `observe/receiver.py` mallintavat todennetun vastaanottimen paikallisen osan: sidoksen ennen normalisointia, kestävä jono, hiljaisuus- ja levyvirhekokeet sekä työnjaon sulkeminen. Klusteritoimitus ja tuotannon vertaisvarmennus ovat avoimia (1.6).
- `gateway/contract.py` tarkistaa ensimmäisen synteettisen chat-pyynnön vain paikallisesti.
- `tools/runsc_preflight.py` vertaa runsc-binääriä kiinnitettyyn versioon ja tiivisteeseen (`sensor/gvisor/pinned.json`) ja tallentaa metadatatuloksen. Kiinnitys on tyhjä, joten polku sulkeutuu ennen luotettua runsc-binääriä (0.6). `lab/gvisor.py` valmistelee tavoiteruntimakoetta (1.2, 1.8) ja estää käynnistyksen, ennen kuin kytkentä on olemassa.

## Seuraava muutos

Etene järjestyksessä **0.6 → 1.6 → 1.2 → 1.8** valitulla gVisor-versiolla erillisessä testi-VM:ssä. Erota hiljainen luonnollinen EROFS-kielto tekemättä jätetystä avauksesta. Käytä jokaiselle tapahtumalle ulkopuolista yksilöivää todistetta. Älä korvaa puuttuvaa havaintoa testiohjelman kertomuksella.

Versiohallinnassa ovat koodi, päätökset, töiden tilat ja puhdistettu yhteenveto. Säilytä tuotantoaineistot ja raakatelemetria erillään Gitistä. Ulkoista julkaisua tai avoimen lähdekoodin lisenssiä ei ole valittu.
