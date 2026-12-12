# Luovutus omistajalle

Jokainen tekijä luo oman tiedoston `docs/handoffs/w01/<rooli>.md`. Korvaa rooli sanalla `sensor`, `receiver` tai `contracts`. Luo hakemisto tarvittaessa. Tämä mallipohja pysyy muuttumattomana.

## Kopioitava muistio

```markdown
# W01 · rooli ja tehtävätunnukset

- Työhaara ja lähtöcommit
- Tekijä tai agenttitunnus
- Tila, esimerkiksi valmis katselmoitavaksi, osatoimitus tai estynyt
- Mitä muuttui ja mikä jäi tarkoituksella ulkopuolelle
- Rajapinta, käyttöesimerkki ja yhteensopivuus
- Todettu rajoitus tai muille tekijöille ratkaistava kysymys
- Ehdotettu backlog-tila ja näyttö sen tueksi

| Koe ja komento | Odotus | Toteutunut tulos | Ympäristö ja rajat |
|---|---|---|---|
| Oma testisarja | | | |
| make test | | | |
| Kielteinen kontrolli | | | |
| Ajamattomat kokeet | | | |

## Katselmoijan toistettava tarkistus

Kirjoita lyhyt toisto-ohje ja nimeä tärkein tapaus, jonka tulee pysyä estettynä.
```

Älä lisää raakaa lokia, oikeita nimiä tarpeettomasti, tunnuksia, henkilötietoja tai polkuja toisten työhakemistoihin. Säilytä synteettiset testisyötteet omissa testeissä. Tietokannat ja konekohtaiset tulokset eivät kuulu committiin.

## Tarkista ja sulje toimitus

Esimerkki vastaanoton työpuussa. Käytä oman korttisi tiedostoja ja tunnusta. Voit tehdä toteutuksen, testit ja muistion eri committeina.

```sh
git status --short --branch
git add -- observe/journal.py tests/test_w01_receiver.py docs/handoffs/w01/receiver.md
git diff --cached --stat
git diff --cached --check
git diff --cached
```

Kun olet tarkistanut sisällön ja testit onnistuvat, viimeistele toimitus.

```sh
git commit -m "[W01 receiver 1.6] Persist and replay validated local observations"
git diff --check w01/base HEAD
git status --short --branch
git rev-parse w01/base
git rev-parse HEAD
```

Anna täysi lopullinen commit-tiiviste erillisessä viestissä. Sitä ei voi kirjata samaan committiin, jonka se yksilöi. Jos toimitus on estynyt, kerro mitä voi katselmoida ja mitä ei ajettu. Älä luo tyhjiä tiedostoja tarkistuksen läpäisemiseksi.

**Luovutusviesti**

> W01 / rooli / työtunnukset. Lähtöcommit …, HEAD …, oma testisarja …, koko sarja …, ajamatta …, rajoitukset …, ehdotettu tila … . Haara on nyt katselmoitavissa.

Katselmointimuutos tehdään uutena committina, uusi HEAD ilmoitetaan omistajalle ja tarkistus toistetaan. Työpuu jää paikalleen, kunnes omistaja on hyväksynyt toimituksen ja tarkistanut talteenoton.
