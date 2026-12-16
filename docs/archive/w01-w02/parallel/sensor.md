# W01 · Anturi

**Haara** `w01/sensor` · **Työt** 0.6 ja 1.3 · **Päätökset** D1, D4, D16, D37, D49

Tee selväksi, mitä valitusta runsc-versiosta voidaan päätellä ennen live-koetta. Muut tekijät voivat kehittää samanaikaisesti käyttäen nykyistä audit-skeemaa.

## Oma kirjoitusalue

| Polku | Toimitus |
|---|---|
| `sensor/gvisor/coverage.md` | Uusi havaintomatriisi ja kohdeympäristön koesuunnitelma |
| `tests/test_w01_sensor.py` | Uudet paikalliset metadatatestit |
| `tools/runsc_preflight.py` | Muuta vain tarvittaessa, säilytä nykyinen CLI ja `inspect(text)` |
| `docs/handoffs/w01/sensor.md` | Oma luovutusmuistio |

Lue `sensor/gvisor/required.json`, `tests/test_control.py`, `docs/lab-results.md` ja `contracts/audit_event.schema.json` muuttamatta niitä. Säilytä nykyiset vaaditut tapahtumapisteet. Älä ota muilta työhaaroilta riippuvuuksia.

## Ensimmäinen toimitus

1. Vertaa avauksen, kirjoituksen, sulun ja katkaisun sisään- ja ulostuloa nykyiseen vaatimustiedostoon. Kuvaa tarvittava kohdesidonta ja paluuarvo. Listaa työn 1.3 muut operaatiot ja verkkoperheet myös silloin, kun niiltä puuttuu tuki.
2. Tee paikalliset esimerkit hyväksytystä muodosta sekä puuttuvasta pisteestä, kontekstikentästä, vastaanottimesta, kaksoiskappaleesta ja tuntemattomasta muodosta. Tarkista puuttuva binääri ja väärä tiiviste ilman vieraan binäärin käynnistystä. Käytä testikaksoisia.
3. Erota matriisissa dokumentoitu, synteettisesti testattu ja kohderuntimella havaittu. Kirjaa seuraava koe, jossa luonnollinen EROFS-paluu näkyy ulkopuolelle myös ilman stdoutia. Pelkkä onnistunut avaus ei todista sisällön muuttuneen.
4. Jos hyväksyttyä kohdebinääriä ja laboratorio-VM:ää ei ole, luovuta paikallisesti todennettu osa ja merkitse 0.6 edelleen estyneeksi. Älä asenna runtimea. Omistaja koordinoi myöhemmän live-ajon ja erillisen katkoksen.

```sh
python3 -B -m unittest -v tests.test_w01_sensor
make test
```

**Hyväksyminen.** Vaaditun tiedon puute ei saa tulkintaa hyväksytty. Väärä muoto tai ristiriitainen havainto ei saa avata porttia. Metadata ei koskaan yksin aseta `runtime_verified`-arvoa todeksi. Anna seuraavalle työjaksolle puuttuvien kykyjen luettelo ilman raakadataa.

Käytä commitin alussa `[W01 sensor 0.6]`. Noudata [yhteisiä sääntöjä](../../../../AGENTS.md) ja [luovutusta](handoff.md).
