# AI Agent Sandbox · työohje

## W02 · katselmoinnin jatko

Voimassa ovat [Qwen Q3c](reviews/w02/QWEN_Q3C.md) ja [Claude C4](reviews/w02/CLAUDE_C4.md). Lue [katselmus](reviews/w02/INTEGRATION.md). Molemmat aloittavat samasta `integration/w02-v3-q3b`-versiosta. Qwen käyttää tuoretta Linux-kloonia ja Claude saman commitin lähdearkistoa. Pidä yhteiset tiedostot ennallaan. Aiemmat tehtäväkortit ovat historiaa. Omistaja hoitaa integraation.

## W02 · aiempi työjakso

Aloita [työnjaosta](docs/next.md) ja [rajauksista](SECURITY.md). Noudata omaa korttia. Qwenin [Q3](docs/next/QWEN.md) ja Clauden [VM-0a](docs/next/CLAUDE.md) käyttävät eri tiedostoja samasta lähtöversiosta. Kumpikaan ei tarvitse toisen keskeneräistä työtä. Aloita puhtaassa kloonissa omalla haaralla tai Clauden tapauksessa erillisessä lähdekopiossa. Pidä yhteiset tiedostot ennallaan. Käytä alla olevia yhteisiä rajoja. W01:n haaroja, työpuuapuria, luovutuspolkuja ja w01/base-viitettä ei käytetä W02:ssa. Aiemmat tehtäväkortit reviews-hakemistossa ovat historiallista aineistoa. Ei alkuperäisen vm0-kit-20261213.zip-paketin käynnistystä.

## W01 · aiempi työjakso

Seuraava haara- ja työvuoro-ohje koskee W01:tä. Tarkista työpuu ennen kirjoittamista.

```sh
git rev-parse --show-toplevel
git branch --show-current
git status --short --branch
git rev-parse HEAD
```

| Oma haara | Avaa tämä kortti | Ensimmäinen toimitus |
|---|---|---|
| `w01/sensor` | [Anturi](docs/parallel/sensor.md) | 0.6 ja 1.3, havaittavuuden esikoe |
| `w01/receiver` | [Vastaanotto](docs/parallel/receiver.md) | 1.6, paikallinen kestävä tapahtumajono |
| `w01/contracts` | [Sopimukset](docs/parallel/contracts.md) | 0.7, päätös ja toimeenpanon kuitti |

Jos sait W01-tehtävän ja haara on väärä, älä vaihda haaraa tai tee muutoksia. Ilmoita odotettu ja havaittu haara. Omistaja hoitaa päätyöpuun ja yhdistämisen [yhteisohjeen](docs/parallel.md) mukaan. Jos kyse on muusta työstä, noudata kyseisen tehtävän rajausta.

## Työvuoro W01

1. Lue oma kortti, [turvallisuusrajat](SECURITY.md), [työjono](docs/backlog.md) oman tehtäväsi osalta ja [luovutusohje](docs/parallel/handoff.md). Varmista, että `git merge-base --is-ancestor w01/base HEAD` onnistuu. Jos puussa on aiempaa työtä, tunnista sen tekijä ja sovittu jatkokohta ennen muokkauksia. Säilytä kaikki aiemmat muutokset.
2. Aja `make test` ja kirjaa lähtötilanne. Rajaa kirjoitukset korttisi luetteloon. Käytä oman työpuun `out/`-hakemistoa väliaikaisille tuloksille. Kirjoita ensin rajatapausta tai virhetilaa kuvaava testi. Käytä vain synteettistä aineistoa.
3. Työskentele samasta lähtöcommitista itsenäisesti. Älä ota toisen työhaaran koodia riippuvuudeksi. Jos tarvitset muutoksen yhteiseen tiedostoon, ilmoita omistajalle tiedosto, perustelu, ehdotettu rajapinta ja vaikutus. Jatka riippumattomia kokeita.
4. Aja omat testit ja `make test`. Täytä oma luovutusmuistio. Lisää Gitin indeksiin vain tarkistetut tiedostot nimeltä. Tarkista `git diff --cached --check` ja `git diff --cached` ennen committia. Pidä commitit pieninä ja käytä kortin tunnusta.
5. Ilmoita omistajalle haara, täysi HEAD-tiiviste, testitulokset, rajoitukset ja muutostarpeet. Pysäytä tämän haaran muokkaus katselmoinnin ajaksi. Jos syntyy uusi commit, luovuta uusi tiiviste tarkastettavaksi.

## Yhteiset rajat

- Vain oma työpuu ja haara. Älä muuta Git-asetuksia, viitteitä muissa haaroissa, hookeja, tunnuksia, muiden työpuita tai yhteisiä testejä. Omistaja hoitaa merge-, rebase-, stash-, push-, julkaisu- ja siivoustoimet.
- Älä tee `git add .`, `git reset --hard`, `git clean`, pakkopäivitystä tai automaattista konfliktin ratkaisua. Älä muokkaa yhteistä backlogia. Tee tilasuositus luovutusmuistioon.
- Työpuut jakavat Gitin tietoja ja käyttöjärjestelmän oikeuksia. Älä syötä työhön oikeita salaisuuksia, raakatelemetriaa tai tuotantoaineistoa. W01 ei tarvitse ulkoista API:a, klusteria, pääkäyttäjää tai uusia riippuvuuksia.
- Todellinen runsc-koe on erillisen laboratorioympäristön työ. Älä muuta suojauksia tai ohita puuttuvaa mittausta. Merkitse puute näkyvästi. Testin läpäisy ei vapauta agenttityötä eikä avaa vientiä.
