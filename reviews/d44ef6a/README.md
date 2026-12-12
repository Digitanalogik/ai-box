# AI Agent Sandbox · Q1-katselmus d44ef6a

**13.12.2026 · Qwen voi jatkaa samalla haaralla. Aiempi Q1-testisarja läpäistiin. Korjaa viisi havaintoa ennen Q2:n pysyvää työnjakotilaa.**

Erillinen katselmus vahvisti edellisen työpaketin testitulokset. Koodiin jäi silti tilanteita, joissa jo kuitattu havainto katoaa tai isäntä hyväksyy uusia töitä jonovirheen jälkeen. Aiempi testisarja ei kattanut näitä yhdistelmiä. Säilytä kaikki kolme committia. Pidä `master` ennallaan. Oikean agentin, ulkoisen julkaisun ja tuotantoaineiston käyttö jää edelleen suljetuksi.

## 1. Käytännön eteneminen

Qwen on kehityshaaran ainoa kirjoittaja. Claude voi jatkaa aiemmin sovittua C1-esikoetta omassa kopiossaan. C1 ja tämä korjaus eivät koske samoja lähdetiedostoja. Qwenin ei tarvitse odottaa C1-tulosta.

Lataa `AI-Agent-Sandbox-d44ef6a-Qwen.zip` projektin ylähakemistoon. Pura paketti seuraavasti. Aiemman kierroksen hakemisto säilyy. Uusi paketti sisältää myös edellisen katselmuksen muuttumattomat tarkistusohjelmat.

```bash
(
  set -e
  cd ~/Code/AI/Sandbox/agent-sandbox-v0.3.0
  test "$(git branch --show-current)" = feature/qwen4-local-receiver
  test "$(git rev-parse HEAD)" = d44ef6a404ed44af93de258591891dd17e89a6f3
  test ! -e out/review-d44ef6a
  unzip -n ../AI-Agent-Sandbox-d44ef6a-Qwen.zip -d out
  (cd out/review-d44ef6a && sha256sum -c SHA256SUMS)
  git status --short --branch
)
```

Anna Qwenille tämä tehtävä.

> Read @out/review-d44ef6a/QWEN_NEXT.md and complete the Q1 follow-up on the current branch. Run the independent checkpoint with both labs. Only after it passes, continue directly to Q2. Return one Git bundle with the intermediate and final commit IDs, test results and remaining limitations. Stop for review before merging.

## 2. Toimituksen tarkistus

| Kohta | Riippumaton havainto |
|---|---|
| Haara ja HEAD | `feature/qwen4-local-receiver`, `d44ef6a404ed44af93de258591891dd17e89a6f3` |
| Pohja | `4846e9cddc473de1a163016d86ddf611359873b3` on suora kolmen commitin takainen esivanhempi. |
| Bundle | 117 912 tavua, SHA-256 `41e036428e46ded31b2f187c54c34bdf424ab2d34d63f7c7574cad6f18461f97`. Molemmat täsmäävät. |
| Historia ja rajaus | Yksi haaraviite, 10 committia, viisi muuttunutta tiedostoa ja +745/−53 riviä. Molemmat toteutustiedostot ja kolme uutta testitiedostoa. Politiikka, valvontasopimukset ja aiemmat testit ennallaan. |
| Git-tarkistukset | `bundle verify`, puhdas klooni, `fsck --full --strict`, esivanhemmuus ja `diff --check` läpäisty. Paikallisen lähdekoneen commitoimattomia tiedostoja tai työpuun tilaa ei voi todeta bundlesta. |
| Ympäristö | Tavallinen käyttäjä, Linux x86-64 6.18.64, Python 3.12.16, jsonschema 4.26.0 ja bubblewrap 0.12.0. |

| Commit | Projektin testit | Vielä epäonnistuneita alkuperäisessä Q1-lisäsarjassa |
|---|---:|---:|
| `226aca0` | 113/113 | 8 |
| `b5a6b64` | 120/120 | 3 |
| `d44ef6a` | 126/126 | 0 |

**Toistettu lopputulos.** `make verify` ja `checks.py --stage q1 --lab` palauttivat 0. Aiemmat 106 testiä, nykyiset 126, aiemman katselmuksen 26, Q1:n 11 soveltuvaa tarkistusta ja Clauden neljä P1–P3-tarkistusta menivät läpi. Sarjoissa on päällekkäisyyttä. Myös kaikki 126 versiosta d44ef6a erikseen poimittua testiä ajettiin. Lähdeversiosta poimittuja testejä käytetään seuraavalla kierroksella regressioiden tunnistamiseen.

Kummassakin Linux-sarjassa oli 33 ajoa. Vastaanottimen kautta tallentui 122/122 tapahtumaa. Ajosidoksia oli 33/33, välitettyjä kieltoja 20 ja synteettisiä muutoksia yksi. Päätöksiä oli 31 HOLD ja kaksi STOP. Kaikki 33 porttia sulkeutuivat ja yhtään uutta tunnistetta ei hyväksytty. Kaikissa näissä kokeissa on tarkoituksellinen havaintokatko. Tavallinen `make verify` käyttää suoraan Session-luokkaa. Erillinen vastaanotinkoe käyttää jonoa ja HostGate-porttia. Karanteenin toimeenpanoa tai luonnollista EROFS-paluuarvoa ei ole tällä osoitettu.

Kaksi täyttä lisäsarjaa palautti kumpikin 1. Molemmissa ainoa epäonnistuminen oli P5, joka on varattu Q2:een. Clauden P4 on edelleen ohitettu. GVisorin `make preflight` pysähtyi puuttuvaan hyväksyttyyn versioon. Oikeaa runsc-binääriä tai gVisor-ajoa ei ollut käytössä.

## 3. Mitä uudet kokeet muuttavat?

Yksitoista uutta paikallista koetta tuotti kaksi onnistunutta vertailukoetta ja yhdeksän epäonnistumista. Ne kohdistuvat viiteen eri ilmiöön. Kaikki havainnot toistuivat myös toisessa Git-historiassa. Vikatilanteet luotiin pienillä synteettisillä tietueilla, väliaikaistiedostoilla, ohjatulla kellolla ja simuloiduilla I/O-virheillä. Luvut eivät kuvaa virheiden yleisyyttä tai todellista laiterikkoa.

| ID | Mitattu vaikutus | Korjaus ja koodikohta |
|---|---|---|
| **R14** · kuitatun tietueen menetys | Tallennus 1 onnistui. Kun `replay()`-luvun alku epäonnistui, seuraava tallennus sai kuittauksen 2. Levyn sisältöä uudelleen luettaessa jäljellä oli vain tietue 2. | `observe/queue.py` 219–226 ja 278–284. Luku palauttaa yhteisen tiedostokohdan alkuun. Kirjoitus luottaa nykyiseen kohtaan. Erota luku kirjoituspaikasta ja varmista turvallinen jatkokohta tai torju jatkokirjoitus. |
| **R16** · vaurioituneen aineiston menetys | `open()` tunnisti virheellisen kokonaisen rivin, mutta vastaanotin piti työnjaon auki. Seuraavan kirjoituksen epäonnistuminen lyhensi alkuperäisen 26 tavun tiedoston kahdeksaan tavuun. Myös ehjä viimeinen rivi hävisi. | `observe/queue.py` 183–199 ja 248–264, `observe/receiver.py` 160–170. Ehjän alkuosan pituus ei ole koko säilytettävän tiedoston pituus. Sulje portti jo avauksessa ja rauhoita vaurioitunut jono kirjoituksilta. |
| **R15** · palautuksen oma virhe | Yhden paikan jonossa sekä ensimmäisen kirjoituksen synkronointi että palautuksen tiedoston lyhennys epäonnistuivat. Seuraava kirjoitus sai kuitin. Laskuri ilmoitti yhden rivin, uudelleenluku palautti kaksi. | `observe/queue.py` 241–264. Palautus palauttaa laskurit ennen tiedosto-operaatioita ja sivuuttaa virheen. Estä uudet kuittaukset, kunnes aineiston tila on varmasti palautettu. |
| **R17** · rivin kokoraja | Kirjoitus hyväksyi rivin, jonka sama jono hylkäsi myöhemmin. Avauksen ja sulkemisen `SaveFailure` jätti isännän auki. Erillinen ylipitkä keskeneräinen loppurivi jäi lukemisessa ilmoittamatta. | `observe/queue.py` 160–182, 208–212 ja 278–297 sekä `observe/receiver.py` 160–170 ja 271–286. Käytä samaa rajaa kaikissa vaiheissa. Muunna poikkeus valvontakatkoksi ennen paluuta tai poikkeuksen välitystä. |
| **R13** · uusinta siirtää vahtia | Ensimmäinen kirjoitus epäonnistui ajanhetkellä 0, sama viesti tallentui hetkellä 6. Budjetilla 10 vahti ei ilmoittanut hiljaisuutta hetkellä 11. Viimeiseksi sykkeeksi tuli 6. | `observe/receiver.py` 208–249. Tunnista kerran käsitelty viesti riippumatta siitä, onko se jo tallennettu. Uusi tallennus ei anna uutta elonmerkkiä. Varmista myös aikajärjestys. |

**Raportin täsmennys.** Qwenin ilmoittamat `accepted=2`, `committed=1` ja yksi uudelleen luettu rivi täsmäävät. Aiempi diagnostiikka ei tarkastanut vahdin aikaa. Aiempi aukko pysyi suljettuna myös uudessa kokeessa. `Session.ingest` tunnistaa täsmällisen uusinnan ennen sääntöjen uudelleenarviointia, mutta vastaanotin päivittää vahdin jo ennen sitä. Normaalisti kuitatun viestin uusinta toimi oikein. Toinen onnistunut kontrolli oli ehjän lokin uudelleenluku ja jatkokirjoitus.

**P2:n kaksi erilaista koetta.** Aiemmassa kokeessa vaurioitunut 286 tavun aineisto säilyi nyt kokonaan uudelleenavauksessa. R16 lisää siihen seuraavan kirjoitusvirheen. Nämä tulokset voivat molemmat olla tosia.

**Rajaus.** Kokeissa ei havaittu luvatonta julkaisua. Konkreettisia seurauksia olivat kirjanpidon ristiriita, kadonnut näyttö, uuden työn hyväksyminen virheen aikana ja väärä viimeisen sykkeen aika. R17:n pieni riviraja valittiin koetta varten. Se ei ole oletusraja. Koko tiedoston lukeminen kerralla `replay()`-metodissa on erillinen muistinkäyttöhuomio.

## 4. Hyväksymispolku

Aja komennot erillään projektin juuresta. Paketissa `KIT=out/review-d44ef6a`. Katselmointibundlessa `KIT=reviews/d44ef6a`.

```bash
KIT=out/review-d44ef6a
python3 -B "$KIT/q1_followup.py"
python3 -B "$KIT/run_review.py" --lab
python3 -B "$KIT/q2_admission.py"
python3 -B "$KIT/run_review.py" --q2 --lab
```

**Ensimmäinen välitarkistus.** Lähtökoodilla toisen komennon ainoa epäonnistuva ryhmä on `followup`. Korjaa R13–R17 pieninä committeina ja vaadi 11/11 sekä koko toisen komennon onnistuminen. Tallenna väliversion täysi commit-tunniste. Tämän jälkeen Qwen voi jatkaa suoraan Q2:een.

**Q2.** Olen ehdottanut paikalliseen kokeeseen rajapintaa `HostGate.open_state(folder, create=...)`. Se on uusi työehdotus. Sitä ei ollut Q1:n vaatimuksissa. Nykyversiossa kolmas komento tulostaa `PENDING Q2` ja palauttaa 2. Kuuden uuden kokeen ohjaus tarkistettiin erillisellä testikaksoisella. Varsinaisen toteutuksen tulos on vielä avoin.

1. Työ on ehditty hyväksyä, mutta työkohtaista lokia ei ole vielä olemassa, kun vastaanotin päättyy kesken. Uusi prosessi tunnistaa epäillyn ja estää uuden työn jo ennen lokin avausta.
2. Vanhan työn katko ja STOP säilyttävät työnjaon sulun. Selvitys, uusi käynnistys ja erillinen uusi jonopolku eivät poista aiemman työn epävarmuutta. Uusi terve työ voi edetä vasta selvityksen jälkeen.
3. Tyhjänkin isännän sulku säilyy uudelleenkäynnistyksen yli.
4. Siististi suljettu ja käsitelty työ sallii uuden terveen työn käynnistyksen.
5. Puuttuvaa aiempaa isäntätilaa ei käsitellä uutena asennuksena.
6. Uuden tilan luonti ei korvaa selvittämätöntä aiempaa tilaa.

Säilytä myös aiempien kahden P5-kokeen vaatimus saman jonopolun uudelleenavaamisesta. Lisää toteutuksen omat virhetestit pysyvän tilan vauriosta, kesken jääneestä kirjoituksesta ja toisesta omistajasta. Kuuden kokeen läpäisy yksin ei todenna virtakatkon, ulkoisen säilön tai todellisen ylläpitäjätunnistuksen toimivuutta. Viimeisen komennon pitää onnistua ennen seuraavaa toimitusta. P4 jää dokumentoidusti avoimeksi.

**Pysäytysehto kehitystyölle.** Pyydä tämän jälkeen yksi Git-bundle ja tee riippumaton katselmus. Älä laajenna työpakettia yleiseksi lokipalveluksi. Arkkitehtuurin seuraava näyttö tarvitaan oikeasta gVisor-ympäristöstä ja erillisestä vastaanotinprosessista. Hitaan levysynkronoinnin vaikutus pysäytyskuittaukseen pysyy tehtävässä 1.7. Tehtävä 1.6 on osittainen ja 0.6 estynyt.

## 5. Git-historia ja toistaminen

Qwenin oma työpuu voi jäädä ennalleen. Alkuperäisen Git-historian erillinen haara on `review/qwen4-d44ef6a` ja sen pohja on `01ea9d4`. Kolme muutosta siirtyivät suoraan vastaavuuksin `226aca0 → 063abc9`, `b5a6b64 → b172b57` ja `d44ef6a → 02afde7`. Vakaat patch-id:t sekä toteutus-, testi- ja sopimustiedostot täsmäsivät. Molemmat koesarjat ajettiin myös tässä puussa. Lisäksi kuusi työpuutyökalujen testiä läpäisi. `master` on edelleen `7a8f654`. Katselmointicommit lisää vain dokumentaation, lisätestit, ajo-ohjelman ja tulokset.

```bash
git clone -b review/qwen4-d44ef6a AI-Agent-Sandbox-review-d44ef6a.bundle sandbox-review-d44ef6a
cd sandbox-review-d44ef6a
python3 -B reviews/d44ef6a/run_review.py --lab
```

Lähtökoodilla viimeisen komennon kuuluu epäonnistua lisätesteihin. `results.json` sisältää kummankin lähdepuun tiivistetyt tulokset. Pysyvän tilan uusi rajapinta ja mahdollinen Git-yhdistys jäävät seuraavan toteutuksen ja katselmuksen varaan.

### Tekninen tausta

[Linux read(2)](https://man7.org/linux/man-pages/man2/read.2.html) käsittelee lukemisen ja tiedostokohdan suhdetta. [pread(2)](https://man7.org/linux/man-pages/man2/pread.2.html) mahdollistaa lukemisen annetusta kohdasta muuttamatta yhteistä tiedostokohtaa. [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html) erottaa tiedoston ja hakemistomerkinnän pysyvyyden. Projektiluvut ja havaitut seuraukset ovat tämän katselmuksen omista ajoista.
