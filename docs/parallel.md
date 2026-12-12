# Kolme tekijää Git Worktreellä

**W01 · v0.3.1 · 12.12.2026**

Pidä yksi päätyöpuu omistajalla ja anna kullekin tekijälle oma sisarhakemisto. Omistaja voi olla yksi kolmesta tekijästä. Hän vaihtaa yhdistämisvuoroon vasta, kun työhaarat on luovutettu. Neljättä tekijää ei tarvita.

## Pika-aloitus omistajalle

Esimerkit on tarkoitettu Bashille Linuxissa tai WSL2:ssa. Käytä samoja Linuxin Git-työkaluja kaikissa neljässä hakemistossa. WSL2:ssa sopiva paikka on oma Linux-kotihakemisto. Tarvitset ajantasaisen Gitin, Pythonin 3.11 tai uudemman, maken ja projektin jsonschema-riippuvuuden. Työpuiden perustaminen käyttää vain Gitiä ja Pythonin vakiokirjastoa.

Aloita tyhjästä hakemistosta, johon olet ladannut bundlen. Jos projekti on jo levyllä, lue ensin kohta **Aiempi paikallinen projekti**.

```sh
git clone -b master ./AI-Agent-Sandbox-v0.3.1.bundle agent-sandbox
cd agent-sandbox
git status --short --branch
git describe --tags --exact-match
make test
python3 -B tools/worktrees.py plan
```

Varmista puhdas lähtötila, oikea versio, läpäisty testisarja ja suunnitellut hakemistot. Anna seuraavat komennot päätyöpuussa.

```sh
python3 -B tools/worktrees.py start
git worktree list
git rev-parse w01/base
```

`start` kiinnittää yhden lähtöcommitin paikalliseen `w01/base`-haaraan. Se luo kolme työhaaraa tuosta täsmälleen samasta commitista. Se ei kopioi keskeneräisiä muutoksia tai valmiita virtuaaliympäristöjä. Älä tee committeja lähtöhaaraan. Nimi `agent-sandbox` alla vaihtuu kloonihakemistosi nimen mukaan.

| Hakemisto päätyöpuusta katsottuna | Haara | Kuka käyttää |
|---|---|---|
| `.` | `master` | Omistaja, myöhemmin `integration/w01` |
| `../agent-sandbox-w01-sensor` | `w01/sensor` | [Anturin tekijä](parallel/sensor.md) |
| `../agent-sandbox-w01-receiver` | `w01/receiver` | [Vastaanoton tekijä](parallel/receiver.md) |
| `../agent-sandbox-w01-contracts` | `w01/contracts` | [Sopimusten tekijä](parallel/contracts.md) |

Avaa kolme erillistä editori-ikkunaa tai agentti-istuntoa suoraan yllä oleviin tekijähakemistoihin. Avaa kullekin vain oma työpuu. Anna jokaiseen istuntoon alla oleva sama aloitusviesti. Tarkista erikseen kunkin tekijän ilmoittama haara.

> Lue työpuusi AGENTS.md. Tarkista oma haara ja avaa sen osoittama W01-tehtäväkortti. Toteuta kortin ensimmäinen toimitus itsenäisesti. Käytä vain kortin tiedostoja ja synteettisiä testejä. Älä muuta yhteisiä sopimuksia, muita haaroja tai klusteria. Tee testit, oma luovutusmuistio ja paikalliset commitit. Palauta täysi HEAD, testitulokset, ajamatta jääneet kokeet ja avoimet riippuvuudet. Jätä yhdistäminen minulle.

Omistaja pitää kirjaa siitä, kenellä on mikäkin työpuu. Sama työpuu annetaan vain yhdelle kirjoittajalle kerrallaan. Työvuoron vaihdossa tarkista `git status` ja viimeinen hyväksytty commit ennen jatkamista.

### Samat työpuut käsin

Jos käytät mieluummin suoraan Gitiä, seuraavat komennot korvaavat `start`-komennon. Käytä vain yhtä perustamistapaa. Esimerkissä päätyöpuu on `agent-sandbox`. Varmista puhdas oikea päähaara ja vapaat nimet ennen aloitusta.

```sh
BASE=$(git rev-parse refs/heads/master) &&
git branch --no-track w01/base "$BASE" &&
git worktree add --no-track -b w01/sensor ../agent-sandbox-w01-sensor "$BASE" &&
git worktree add --no-track -b w01/receiver ../agent-sandbox-w01-receiver "$BASE" &&
git worktree add --no-track -b w01/contracts ../agent-sandbox-w01-contracts "$BASE" &&
git worktree list
```

Käytä omia Git-tunnistetietojasi. Jos työssä on eri ihmisiä, kukin käyttää omaa todellista tekijäidentiteettiään. Paikallisen agentin rooli näkyy commitin otsikossa. Älä vaihda yhteistä `git config user.name` -asetusta kesken muiden työvuorojen.

## Miksi juuri nämä kolme työtä?

| Työ | Riippumaton lähtökohta | Ensimmäinen näkyvä tulos | Jatko |
|---|---|---|---|
| Anturi 0.6 ja 1.3 | Nykyinen vaatimuslista ja esimerkkimetatieto | Puuttuvat havaintokyvyt sekä kielteiset testit | Todellinen versio, EROFS ja anturin katkos |
| Vastaanotto 1.6 | Nykyinen audit-tapahtuma ja paikallinen lähdesidonta | Pysyvän kirjauksen ja palautuksen koe | Vertaisvarmennus, ulkoinen vahti ja oikea jonohäiriö |
| Sopimukset 0.7 | Nykyinen päätösmalli ja sääntörekisteri | Eri skeemat päätökselle ja osatoimen kuitille | Niiden liittäminen toimeenpanoon työssä 1.7 |

Kaikki kolme alkavat heti. Hyväksymisjärjestys kohderuntimella säilyy **0.6 → 1.6 → 1.2 → 1.8**. Työ 0.7 antaa lisäksi yhteisen sanaston todistettavalle vasteelle. Ensimmäinen yhdistäminen ei vielä toteuta näiden osien välistä tuotantoketjua.

```mermaid
flowchart TD
    B["Yksi lähtöcommit"] --> S["Anturin esikokeet"]
    B --> V["Pysyvä vastaanotto"]
    B --> K["Päätös ja kuitti"]
    S --> T{"Katselmoidut toimitukset"}
    V --> T
    K --> T
    T -->|"Korjattavaa"| P["Uusi commit omalle haaralle"]
    P --> T
    T -->|"Hyväksytty"| I["Yhdistä ja testaa väliaikaisella haaralla"]
    I -->|"Testit läpi"| M["Päivitä master"]
    I -->|"Poikkeama"| P
```

## Yhteiset tiedostot ja rajat

- `AGENTS.md`, `docs/backlog.md`, `docs/decisions.md`, `docs/validation.md`, `README.md`, `Makefile`, CI, riippuvuudet ja nykyiset testit ovat omistajan vastuulla. Työjonon 58 tunnistetta ja niiden jäljitettävyys säilyvät. Työnjakokortit ovat tehtävien osituksia.
- `contracts/audit_event.schema.json`, `policy/sandbox.json`, `observe/events.py`, `observe/decision.py` ja `sensor/gvisor/required.json` pysyvät samoina koko W01:n ajan. Älä muuta niitä paikallisesti kokeen läpäisemiseksi. Jokaisella tekijällä on oma testitiedosto ja [luovutusmuistio](parallel/handoff.md).
- Jos yhteinen rajapinta vaatii muutoksen, kirjaa tarve ja pienin esimerkki omaan muistioon. Omistaja ratkaisee sen yhdessä asianosaisten kanssa. Tee mahdollinen yhteinen muutos yhtenä tarkastettuna jatkocommittina. Jos muutos on pakko saada ennen muiden töiden valmistumista, säilytä vanhat haarat ja käynnistä uusi kierros yhteisestä hyväksytystä pohjasta.
- Tiimillä voi olla yksi valmiiksi asennettu lukutilainen työkaluketju. Käytä omia kirjoitettavia ympäristöjä, tietokantoja ja välimuisteja. W01 ei tarvitse avointa TCP-porttia. Sovita mahdollinen laboratorio-VM:n käyttö erikseen. Älä aja samaan resurssiin vaikuttavia testejä yhtä aikaa.

**Luottamusraja.** Git-työpuut erottavat työhakemiston, indeksin ja HEADin. Gitin objektit, useimmat viitteet ja tavallisesti asetukset ovat yhteisiä. Työpuu ei rajoita saman käyttöjärjestelmätunnuksen oikeuksia. Tiedostotarkistus havaitsee vahingossa syntyviä ristiriitoja. Se ei estä tahallista väärinkäyttöä. Luota vain tunnettuihin paikallisiin tekijöihin. Epäluotettava agentti tarvitsee eristetyn kopion ilman päärepon Git-hallintaa, tunnuksia tai pääsyä sisarhakemistoihin. Tuo sen tulos erillisen tarkastuksen kautta.

## Katselmointi ja yhdistäminen

### 1. Tarkista luovutukset päätyöpuusta

Pidä `master` lähtöcommitissa W01:n ajan. Normaali työ tapahtuu sivuhaaroissa. Pyydä tekijöitä lopettamaan kirjoittaminen katselmoinnin ajaksi ja toimittamaan täydet tiivisteet. Ohjeen myöhemmät komentolohkot käyttävät saman Bash-istunnon muuttujia.

```sh
git worktree list
python3 -B tools/worktrees.py check
```

Tarkistimen voi ajaa yhdelle toimitukselle jo ennen muiden valmistumista, esimerkiksi `python3 -B tools/worktrees.py check contracts`. Se tarkistaa työpuun ja haaran, lähtöcommitin, puhtauden, sallitut tiedostot myös välivaiheissa, vaaditut tuotokset, Gitin välilyöntitarkistuksen ja sen, ettei työhaaraan ole tuotu yhdistämiscommitteja. Se ei arvioi tiedostojen sisältöä, aja toimituksen testejä tai anna julkaisulupaa.

Tallenna tarkistettavat commitit muuttujiin. Jatka vain, jos kaikki komennot onnistuvat ja tulokset täsmäävät tekijöiden luovutusviesteihin.

```sh
BASE=$(git rev-parse refs/heads/w01/base) &&
CONTRACTS=$(python3 -B tools/worktrees.py check contracts) &&
RECEIVER=$(python3 -B tools/worktrees.py check receiver) &&
SENSOR=$(python3 -B tools/worktrees.py check sensor) &&
printf '%s\n' "$BASE" "$CONTRACTS" "$RECEIVER" "$SENSOR"
```

```sh
for tip in "$CONTRACTS" "$RECEIVER" "$SENSOR"; do
    git log --oneline "$BASE..$tip"
    git diff --no-ext-diff --no-textconv "$BASE" "$tip"
done
```

Tarkista myös testikoodi ennen sen suorittamista. Arvioi luovutusmuistiot ja toista työkohtaiset testit luotetussa ympäristössä. Vastaanoton tekijä voi katselmoida sopimukset, anturin tekijä vastaanoton ja sopimusten tekijä anturin. Kommentit annetaan omistajalle. Ainoastaan työn alkuperäinen tekijä muokkaa työhaaraansa. Omistaja tekee lopullisen valinnan.

### 2. Yhdistä tarkistetut commitit sivuhaaralla

Kun kaikki kolme toimitusta on hyväksytty, ota halutessasi paikallinen varmuuskopio. Valitse uusi nimi. Bundle säilyttää nimettyjen viitteiden commitit. Keskeneräiset tiedostot, työpuiden hakemistot, ympäristöt ja ajolokit eivät siirry sen mukana.

```sh
test ! -e ../W01-before-merge.bundle &&
git bundle create ../W01-before-merge.bundle HEAD --branches --tags &&
git bundle verify ../W01-before-merge.bundle
```

Käytä seuraavat komennot vain täydelle hyväksytylle sarjalle. Yhdistä ensin tietosopimukset, seuraavaksi vastaanotto ja lopuksi anturiosuus. Yhdistämiscommitti erottaa kunkin toimituksen historiassa. Testit pysäyttävät komentoketjun ensimmäiseen virheeseen.

```sh
test -n "$BASE" && test -n "$CONTRACTS" && test -n "$RECEIVER" && test -n "$SENSOR" &&
test "$(git rev-parse HEAD)" = "$BASE" &&
test -z "$(git status --porcelain)" &&
git switch -c integration/w01 "$BASE" &&
git merge --no-ff -m "W01: decision and receipt contracts" "$CONTRACTS" &&
make test &&
git merge --no-ff -m "W01: observation journal" "$RECEIVER" &&
make test &&
git merge --no-ff -m "W01: sensor coverage" "$SENSOR" &&
make test
```

Jokainen toimitus on itsenäinen. Jos yksi on estynyt, voit hyväksyä pelkät valmiit toimitukset. Käytä silloin vain kyseisten roolien tarkistuksia ja yhdistämiskomentoja. Pidä puuttuva työ avoimena. Jos päivität päähaaran ennen kuin puuttuva työ saapuu, tarkista myöhäisen toimituksen ero alkuperäiseen `w01/base`-haaraan käsin ja integroi uudella haaralla tuoreesta päähaarasta. W01-apuri on tarkoituksella rajattu alkuperäiseen lähtötilaan.

### 3. Vahvista ehdokas ja siirrä päähaara

Päivitä omistajana `docs/backlog.md` vain todistetuilta osin. Tarkista myös vaikutus päätöksiin ja koematriisiin. Kirjaa omat muutokset erilliseen committiin. Jos hyväksytyt rajapinnat vaativat yhteisen testin, lisää se tässä. Älä muuta osatehtäviä kokonaan valmiiksi pelkän merge-tuloksen perusteella.

```sh
git diff --check "$BASE" HEAD &&
make test &&
make backlog &&
python3 -B -m unittest -v tools.test_worktrees
```

Aja `make verify` erillisessä soveltuvassa Linux-ympäristössä ennen kuin raportoit Linux-kokeiden onnistuneen. Jos ympäristö puuttuu, kirjaa rajaus ja jatka sallittua paikallista kehitystyötä. Kohdeympäristön `make preflight` vaatii erikseen hyväksytyn runsc-version ja tiivisteen. Synteettinen testi ei täytä tätä ehtoa. Oikeiden agenttien vaiheportit pysyvät ennallaan.

Varmista puhtaus ja tarkasta lopullinen erotus. Siirrä hyväksytty commit päähaaraan ilman uutta yhdistämistä. Tarkista lopuksi historia ja testit.

```sh
git status --short --branch
git diff --stat "$BASE" HEAD
git log --oneline --graph "$BASE..HEAD"
```

```sh
test "$(git branch --show-current)" = integration/w01 &&
test -z "$(git status --porcelain)" &&
test "$(git rev-parse refs/heads/master)" = "$BASE" &&
CANDIDATE=$(git rev-parse HEAD) &&
git switch master &&
git merge --ff-only "$CANDIDATE" &&
test "$(git rev-parse HEAD)" = "$CANDIDATE" &&
make test
```

Jos komento pysähtyy, selvitä syy. Älä jatka seuraavasta lohkosta ennen kuin hyväksytty tulos on selvillä. Projektin `master`-haaran päivitys ei muuta sandboxin sisäisen tuotoksen erillistä vienti- ja hyväksymisprosessia.

### 4. Säilytä tulos ja siivoa vasta lopuksi

Tarkista jokaisesta mukaan otetusta haarasta `git merge-base --is-ancestor w01/sensor master` vaihtamalla roolinimi. Paluuarvon tulee olla nolla. Ota uusi bundle päähaarasta. Anna jatkojulkaisulle uusi nimi, jotta et korvaa alkuperäistä.

```sh
test ! -e ../W01-accepted.bundle &&
git bundle create ../W01-accepted.bundle HEAD refs/heads/master --tags &&
git bundle verify ../W01-accepted.bundle
```

Työpuun voi säilyttää seuraavaa työvuoroa varten. Jos poistat työpuun, tarkista ensin myös ohitetut tiedostot, kuten `out/` ja paikallinen virtuaaliympäristö. Ota tarpeellinen talteen. Esimerkki yhdelle jo hyväksytylle työpuulle, kun kloonihakemisto on `agent-sandbox`.

```sh
git -C ../agent-sandbox-w01-sensor status --short --ignored
```

Tee poisto vasta tarkistuksen ja omistajan päätöksen jälkeen. Toista tarvittaessa muille. Työpuiden poisto ei kuulu käynnistysapuriin.

```sh
git merge-base --is-ancestor w01/sensor master &&
git worktree remove ../agent-sandbox-w01-sensor &&
git branch -d w01/sensor
```

Älä käytä pakotettua poistoa. Säilytä lähtöhaara ja integraatiohaara, kunnes kaikki jatkotyöt on tarkistettu. Älä siirrä pelkkää linkitettyä hakemistoa toiselle koneelle.

## Keskeytykset ja ristiriidat

| Tilanne | Turvallinen jatko |
|---|---|
| Polku tai haara varattu | Tarkista `git worktree list` ja `git branch -vv`. Oikea olemassa oleva W01-työpuu säilyy uusinta-ajossa. Jos luonti keskeytyi haaran luonnin jälkeen, tarkista sen tiiviste ja kytke oikea vapaa haara käsin tyhjään uuteen polkuun. Älä nollaa haaraa. |
| Agentti keskeytyi | Säilytä työpuu. Tarkista `git status`, `git diff`, `git diff --cached` ja `git log -3 --oneline`. Jatka samassa työpuussa, kun aiempi kirjoittaja on lopettanut. |
| Väärä tiedosto ehti committiin | Jätä alkuperäinen haara talteen. Katselmoi tarvittavat muutokset uuteen puhtaaseen haaraan lähtöcommitista. Tarkistin huomaa myös myöhemmin perutun aluerikkomuksen. Älä nosta tällaista haaraa sellaisenaan päähaaraan. |
| Yhdistämisristiriita | Tarkista `git status`. Jos yhdistäminen on kesken puhtaasta lähtötilasta, keskeytä se komennolla `git merge --abort`. Selvitä omistajuus, korjaa alkuperäisellä työhaaralla ja tarkasta uusi HEAD. |
| Testi epäonnistuu jo tehdyn yhdistämisen jälkeen | Pidä `master` entisellään. Säilytä epäonnistunut integraatio tutkintaa varten. Palaa puhtaasta työpuusta päähaaraan. Tee uusintayritys eri nimellä, esimerkiksi `integration/w01-r2`. Käytä uutta nimeä myös loppuvahvistuksessa. |
| Päähaara eteni | Älä pakota päivitystä. Tee uusi integraatio tuoreesta päähaarasta ja tarkista vanhojen toimitusten yhteensopivuus sekä testit uudelleen. |
| Virhe löytyi jo hyväksymisen jälkeen | Tee uusi korjaushaara. Tarkasta yhdistämiscommitin vanhemmat ja kaikki siitä riippuvat muutokset ennen mahdollista `git revert -m 1` -palautusta. Säilytä historia ja testaa palautus kuten muutos. |

## Aiempi paikallinen projekti

Jos sinulla on jo v0.3.0-klooni ja paikallisia töitä, yksinkertaisin ratkaisu on tehdä uusi rinnakkainen klooni tästä bundlesta. Vanha hakemisto jää ennalleen. Kun haluat tuoda ohjeet samaan aiempaan puhtaaseen päähaaraan, tarkasta saapuva historia ensin. Seuraava esimerkki koskee `main`- tai `master`-haaraa, joka on edelleen v0.3.0:n kohdalla.

```sh
git status --short --branch
git bundle verify ../AI-Agent-Sandbox-v0.3.1.bundle
git fetch --no-tags ../AI-Agent-Sandbox-v0.3.1.bundle refs/heads/master
git log --oneline HEAD..FETCH_HEAD
git diff --stat HEAD FETCH_HEAD
```

Hyväksynnän jälkeen `git merge --ff-only FETCH_HEAD` tuo muutoksen ilman haaran uudelleennimeämistä. Tämä ei hae uusia tageja. Jos päähaara on paikallisesti `main`, käytä nimeä `main` kaikissa oman päähaaran komennoissa. Apuri hyväksyy molemmat. Jos historiat ovat eriytyneet, käsittele muutos ensin erillisellä integraatiohaaralla. Alkuperäisestä bundlesta luodun kloonin `origin` voi osoittaa paikalliseen tiedostoon. Rinnakkainen työ onnistuu ilman `pull`- ja `push`-komentoja.

## Seuraavat kierrokset

W01-apurin tiedostorajat kuuluvat vain ensimmäiseen työjaksoon. Päätä W02:n yhteinen lähtöcommit ja työnjako vasta W01:n näytön perusteella. Jos tuki varmistuu, jatka anturin kohdistukseen ja 1.2:n onnistumiskokeeseen, vastaanoton häiriöihin sekä ketjun 1.8 hyväksymiskokeeseen. Jos näkyvyys ei riitä, aktivoi päätöksen D1 vertailu. Älä avaa oikean agentin porttia automaattisesti.

Pidä yhteisten rajapintojen muutokset omana ennakkocommittinaan. Uusi kierros voi käyttää samanmallisia kortteja ja tavallista Git-komentoa `git worktree add -b w02/sensor ../agent-sandbox-w02-sensor master`. Anna jokaiselle kierrokselle eri haara ja hakemisto. Päivitä vastaavat omistusrajat ja testit ennen apurin sovittamista uudelle kierrokselle.

## Gitin viralliset ohjeet

[Työpuut ja jaetut viitteet](https://git-scm.com/docs/git-worktree) · [Yhdistämisvaihtoehdot](https://git-scm.com/docs/git-merge) · [Bundle ja palautus](https://git-scm.com/docs/git-bundle)
