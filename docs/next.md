# W02 · Q3c ja C4

Lue [katselmus](../reviews/w02/INTEGRATION.md), [mittaukset](results/w02-v3-q3b.json) ja [rajaukset](../SECURITY.md). Molemmat aloittavat samasta `integration/w02-v3-q3b`-commitista. Tarkista koko tunniste luovutusasiakirjasta. Säilytä vanhat työpuut ja tulokset.

| Tekijä | Ensimmäinen tehtävä | Palautus |
|---|---|---|
| [Qwen Q3c](../reviews/w02/QWEN_Q3C.md) | Kloonaa bundle lyhyeen hakemistoon. Toista lähtöversion testit ja molemmat IPC-kokeet ennen muutoksia. Tee omalla haaralla `w02/qwen-q3c` valvojan koe, jossa työntekijän päättyminen havaitaan ennen tallennuksen jatkamista. | Yhden haaran bundle, tarkastetut koosteet ja tiivisteet. |
| [Claude C4](../reviews/w02/CLAUDE_C4.md) | Pura lähde-ZIP uuteen hakemistoon. Mittaa testijakelun tiedostot sekä erillinen arkisto ja kiinteä koeohjelma suorittamatta niitä. | Lisäävä ZIP, tiedostotiivisteet ja kokeiden tulostaulukko. |
| Katselmoija | Tarkista lähtöversion uusinta ennen Q3c-muutosten vaikutuksia. Vertaa C4-mittauksia erikseen sidottuun hyväksyntään. Säilytä tekijöiden alkuperäiset toimitukset ja toista yhdistelmä tuoreessa kloonissa. | Erilliset päätökset Git-päähaarasta ja kohderuntimeen etenemisestä. |

Kumpikaan tehtävä ei edellytä toisen muutoksia. Kortit `QWEN_NEXT.md` ja `CLAUDE_NEXT.md` kuvaavat edellistä kierrosta. Testitulosten hyväksyntä ei käynnistä VM:ää tai avaa vientiä.

## W02:n ensimmäinen toimitus · historia

Molemmat tekijät aloittavat samasta 13.12.2026 yhdistetystä `master`-versiosta. Työ on jaettu niin, että uuden rinnakkaistyökalun asentamista tai jatkuvaa synkronointia ei tarvita. [Katselmus](integration.md) selittää lähtötulokset ja käyttörajat. Vanhat `reviews/*/*NEXT.md`-kortit ja W01:n työpuuapuri ovat historiatietoa.

| Tekijä | Ensimmäinen ratkaistava kysymys | Oma toimitus |
|---|---|---|
| [Qwen, Q3](next/QWEN.md) | Voiko ulkopuolinen valvoja estää uuden työn, jos vastaanotin vaikenee tai kuolee? | Uusi Git-haara, paikallinen Linux-koe ja toistettavat havainnot |
| [Claude, VM-0a](next/CLAUDE.md) | Voiko virheellinen käynnistys, omistajuus tai aineisto näyttää onnistuneelta? | Sivuvaikutukseton malli, testit ja korjausehdotus ZIPinä tai omana haarana |
| Tatu ja katselmoija | Mitä voimme kokeilla oikeasti vaarantamatta isäntää tai todistusaineistoa? | Molempien muutosten tarkistus samasta lähtöversiosta ja erillinen päätös ensimmäisestä VM-kokeesta |

## Näin käynnistät työn

1. Säilytä ZIPistä luotu vanha Qwen-hakemisto ja sen mahdolliset paikalliset työt. Tarkista uuden bundlen tiiviste toimituksen ohjeesta. Tee uusi klooni yhteisestä bundlesta. Sekä koodit että alkuperäinen historia ovat mukana.
2. Avaa Qwenille uusi klooni. Anna tehtäväksi **Read AGENTS.md and docs/next/QWEN.md. Complete only W02 Q3 on the named branch. Return the verified bundle and the acceptance report.** Anna täysi lähtöcommit tiedoksi. Lähdehaara on master, jos et ole tehnyt tehtävähaaraa valmiiksi.
3. Anna Claudelle samasta commitista tehty lähde-ZIP tai erillinen klooni. Viesti on **Read AGENTS.md and docs/next/CLAUDE.md. Complete only W02 VM-0a, offline. Return the candidate changes and the evidence matrix. No live VM.** ZIPissä commit löytyy arkiston kommentista. Älä alusta kopiosta itsenäistä projektihistoriaa.
4. Odota molemmilta lähtötunniste, erot, toistokomento, tulokset, epäonnistumiset ja rajat. Vanhan `df419e4`-historian yhdistäminen tai R01–R17-korjausten toistaminen ei kuulu tähän kierrokseen.

## Yhdistämisen ehto

Katselmoija tuo palautetun bundlen ensin erilliseen tarkastusklooniin. Tarkista SHA-256, `git bundle verify`, toimitettu viite, yhteinen kanta, diff ja tiedostorajat ennen koodin suorittamista. Tarkista ZIPin polut, koot, tiedostolajit, lähtötiivisteet ja muuttuneiden tiedostojen luettelo ennen poimintaa. Käytä vain sallittuja lisäyksiä. Varmista, ettei mukana tule ajolokeja, kutsutietoja tai vieraan koneen arkistoja.

- Kokeile kumpaakin toimitusta erikseen yhteistä kantaa vasten. Tallenna tulokset ennen yhdistämistä. Tarkista väliaikaisessa integraatiohaarassa `make review`, `make compare-history`, `make verify` ja [vastaanotinkoe](integration.md). Tarkista lisäksi kummankin kortin omat ehdot. Aja Git-historiavertailu täydestä kloonista.
- Pidä puuttuva ympäristökyky tilassa **estynyt**. Pysyvien tilojen palautushyökkäyksen torjunta, välityksen täydellisyys ja toimeenpanokuitti ovat erillisiä tavoitteita. Paikallinen koe ei anna oikeutta käynnistää tuntematonta agenttia.
- Vain katselmoitu yhteinen tulos siirtyy `master`-haaraan. Seuraavan tuotoksen saa julkaista uutena kehitysbundlena, kun myös puhdas klooni toistaa sen tulokset.

## Seuraava portti

VM-0a tuottaa päätösaineiston. Ennen ensimmäistä oikeaa koetta tarvitaan erikseen katselmoitu toteutus, tunnistettu kertakäyttöinen vieraskone, hyväksytty jakelu apubinaareineen, tutkittu metadataprofiili sekä käynnistyksen, verkon ja talteenoton todistetut rajat. Ensimmäinen pari on kiinteä `erofs` ja `idle` kahdella kontrollimerkillä. Jos järjestely on viallinen, korjaa koe. Jos oikea, terveeksi osoitettu mittaus toistuvasti kadottaa olennaisen tapahtuman, käynnistä D1:n vertailu. Jos havainto näkyy mutta häviöttömyys jää osoittamatta, jatka rajatun havaintokokeen kehittämistä. Vienti ja mallivastaus pysyvät lukittuina.
