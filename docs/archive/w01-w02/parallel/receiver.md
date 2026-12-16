# W01 · Vastaanotto

**Haara** `w01/receiver` · **Työ** 1.6 · **Päätökset** D5, D14, D23, D39, D43, D54, D55

Toteuta paikallinen pysyvän vastaanoton kokeilu synteettisillä tapahtumilla. Nykyinen `observe.events` antaa tapahtumat. Vastaanotin ei tarvitse keskeneräistä gVisor-sovitinta tai toisen haaran päätösskeemaa.

## Oma kirjoitusalue

| Polku | Toimitus |
|---|---|
| `observe/journal.py` | Rajattu paikallinen vastaanotto ja palautus |
| `tests/test_w01_receiver.py` | Uudet virhe-, pysyvyys- ja uusintatestit |
| `docs/handoffs/w01/receiver.md` | Oma luovutusmuistio, esimerkkikäyttö ja rajat |

Lue `observe/events.py`, `observe/decision.py`, `tests/test_audit.py` ja `contracts/audit_event.schema.json`. Älä muuta niitä. Käytä Pythonin vakiokirjastoa ja projektissa jo olevaa validaattoria. SQLite tilapäishakemistossa riittää.

## Ensimmäinen toimitus

1. Rajaa kokeilu yhteen rekisteröityyn ajon yritykseen ja sen nimettyihin lähteisiin. Tuo luotetun kanavan sidonta erillisenä syötteenä. Tarkista kuori `validate(record)`-kutsulla ja vertaa sidontaa ennen tallennusta. Älä hyväksy agentin stdoutia tai pelkkää trust-kenttää todisteeksi.
2. Toteuta paikallinen lisäys ja järjestyksessä tapahtuva uudelleenluku. Dokumentoi käyttö muistiossa. Avain sisältää ajon, yrityksen, lähteen, lähdeistunnon ja järjestysnumeron. Yksilöi myös event_id. Täsmälleen sama uudelleentoimitus ei lisää toista riviä. Ristiriita ei saa korvata aiempaa riviä.
3. Rajaa jonon koko kokeessa. Kuittaa vasta onnistuneen tietokantatapahtuman jälkeen. Erota tallennettu, sama uudelleentoimitus ja valvontakatko. Tallennusvirhe, väärä lähde, järjestysaukko tai täysi jono välittyy kutsujalle yksiselitteisesti. Jos tallennus epäonnistuu, älä laske pelkän viallisen säilön varaan.
4. Testaa sulkeminen, uudelleenavaus, lähteen aloitus ja loppukuitti, kesken jäänyt jakso, identtinen ja ristiriitainen toisto, ohjelmallisesti aiheutettu tallennusvirhe sekä pieni koekiintiö. Säilytä alkuperäinen järjestys ja todennä, ettei virhe avaa vientiä. Älä aiheuta oikeaa levyhäiriötä.

```sh
python3 -B -m unittest -v tests.test_w01_receiver
make test
```

**Hyväksyminen.** Palautettu ketju ja virhetilanteet voidaan todentaa itsenäisesti ilman verkkokuuntelijaa. Tuotantotason vertaisvarmennus, käytännön levyhäiriö, ulkoinen vahti ja oikea työnjaon esto jäävät avoimiksi. 1.6 on edelleen osittainen.

Käytä commitin alussa `[W01 receiver 1.6]`. Noudata [yhteisiä sääntöjä](../../../../AGENTS.md) ja [luovutusta](handoff.md).
