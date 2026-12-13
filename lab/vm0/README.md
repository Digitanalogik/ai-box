# VM-0 · paikallinen analyysikokeilu

Tässä hakemistossa voi testata tapahtumien tulkintaa ilman virtuaalikonetta. Käytä projektin juuressa komentoa `python3 -B -m unittest -v tests.test_vm0_offline`. Tästä ei voi käynnistää VM:ää eikä vapauttaa tulosta.

Sovitus perustuu Clauden pakettiin vm0-kit-20261213.zip. Tunnisteet ovat tiedostossa [results.json](../../reviews/2e5c258/results.json). Alkuperäisestä käytetään istuntopohjaa, rajattua OCI-pohjaa, lyhennettyä testiohjelmaa ja pientä osaa jäsentimestä. Suorat käynnistys-, asennus-, purku-, poisto- ja siirtopolut, kuuntelija sekä vanha analyysi jätettiin ulos.

- `wire.decode_frame` tulkitsee pienen tunnetun osajoukon release-20261207.4:n little-endian-kehyksistä. Tuntematon muoto tuottaa virheen. Data on paikallista ja voi sisältää polkuja. Älä vie tulkittuja sanomia, komentorivejä tai raaka-aineistoa SIEMiin. Testin komentorivi tiivistetään.
- `evidence.profile` lukee saman 11 pisteen pohjan kahdelle arkkitehtuurille. Profiili on kokeellinen. Sen numeeriset truncate- ja ftruncate-pisteet eivät korvaa projektin nimettyjä vaatimuksia. Kumpaakaan ei ajeta pienessä testiparissa.
- `canary.c` kuvaa tulevan erillisen vieraskoneen kahta kiinteää toimintoa. Molemmissa on ennen ja jälkeen kontrollina onnistunut lukuavaus ja sulku. Vain erofs-haara pyytää kirjoituskahvaa. Ohjelmaan ei sisälly kirjoitusta tai vaihtoehtoista kohdepolkua. Sitä ei ajeta isännällä. Kolmen sekunnin odotus ei muodosta loppukuittausta. Ensimmäistä VM-koetta varten tarvitaan vielä ulkoisesti ohjattu odotus ja koeteltu käynnistysjärjestys.
- `assessment` tarkastelee yksittäistä rajattua näytettä. EROFS_OBSERVED kertoo odotetusta havaintoparista. IDLE_PATTERN_ONLY kertoo kahdesta kontrollista. INCONCLUSIVE syntyy puutteesta. `cut_consistent` tarkastelee saman mittausrajan paikallisten laskurien yhtäpitävyyttä. Se vaatii mm. istunnon nimen, jota alkuperäinen VM-0:n tulostemuoto ei säilytä. Täydellisyys jää aina avoimeksi. Todellinen kohdistus, vertaisvarmennus, oikean liitoksen todentaminen ja riippumaton tapahtumajoukon sulkeminen puuttuvat.
- Ensimmäinen aineisto saa olla vain synteettinen. Oikeassa käynnistyksessä voi tulla muita alustustapahtumia tai puuttua kontekstitietoja. Mittaa ne ja päivitä profiili katselmoituna. Älä suodata vieraita tapahtumia hiljaisesti.

Lue [koekortti](../../reviews/c1-4846e9c/VM-CARD.md). Sen kokeet ovat yhä kesken. Alkuperäisen ZIPin komentotiedostoja ei pidä käynnistää.
