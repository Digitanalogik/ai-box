# W01 · Päätös ja toimeenpanokuitti

**Haara** `w01/contracts` · **Työ** 0.7 · **Päätökset** D6, D25, D44, D56

Määrittele kaksi erillistä JSON Schema Draft 2020-12 -sopimusta ja niiden paikalliset testit. Tämä osuus voidaan tehdä ilman anturia, vastaanotinta tai käynnissä olevaa toimeenpanijaa.

## Oma kirjoitusalue

| Polku | Toimitus |
|---|---|
| `contracts/decision.schema.json` | Päätöksen skeema |
| `contracts/action_receipt.schema.json` | Yksittäisen osatoimen kuitin skeema |
| `tests/test_w01_contracts.py` | Positiiviset ja kielteiset esimerkit |
| `docs/handoffs/w01/contracts.md` | Oma luovutusmuistio ja tulkinnanvaraiset kohdat |

Lue `contracts/audit_event.schema.json`, `observe/events.py`, `observe/decision.py` ja `policy/sandbox.json`. Käytä niiden tunnistemuotoja, sääntöjä ja päätössanastoa. Älä muuta yhteistä havainnointisopimusta tai lähdekoodia.

## Ensimmäinen toimitus

1. Päätöksen versiotunnus on `sandbox.decision.v1`. Sido erillinen päätöstunniste ajon yritykseen, politiikan tiivisteeseen, aikaleimaan ja perusteisiin. Erottele `HOLD`, `STOP_AND_QUARANTINE` ja `READY_FOR_REVIEW`. Havaintoviitteet ovat tunnisteita. Puuttuva näyttö voi itsessään aiheuttaa pidätyksen ilman keksittyä tapahtumaa.
2. Kuitin versiotunnus on `sandbox.action_receipt.v1`. Sido oma kuittitunniste päätökseen, ajon yritykseen, yksilöityyn osatoimeen ja aikaan. Erota `REQUESTED`, `PARTIAL` ja `VERIFIED`. Varmennettu vaikutus edellyttää todistusviitettä. Yksittäinen kuitti ei todista koko karanteenia.
3. Salli vain tarkasti nimetyt kentät ja rajattu sanasto. Älä lisää suoritettavaa komentoa, mielivaltaista URL:ia, kehotetta tai raakaa polkua. Mallinna rinnakkaiset osatoimet tunnisteilla, jotta vanha kuitti ei voi kuitata uutta yritystä.
4. Testaa oikeat tietueet, virheelliset tunnisteet, tuntematon tila, ylimääräinen kenttä ja puuttuva näyttö. Erota yhden tietueen skeematarkistus tietueiden keskinäisestä sidonnasta. Testaa sidonta paikallisella esimerkkiparilla. Kirjaa myöhemmän vastaanottajan tarkistettavat ehdot muistioon.

```sh
python3 -B -m unittest -v tests.test_w01_contracts
make test
```

**Hyväksyminen.** Molemmat skeemat jäsentyvät paikallisesti ilman etähakuja. Nykyinen sensoritapahtuma ei kelpaa päätökseksi tai kuitiksi. Tekninen tarkastusvalmius ei ole julkaisulupa. Koodiin kytkentä ja todellinen pysäytys kuuluvat eri työhön.

Käytä commitin alussa `[W01 contracts 0.7]`. Noudata [yhteisiä sääntöjä](../../../../AGENTS.md) ja [luovutusta](handoff.md).
