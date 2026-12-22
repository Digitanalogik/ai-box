# Tietoturva- ja auditointiyhteenveto

**16.12.2026 · PoC v1:n live-tavoite saavutettu.** Seitsemän aiemman auditoinnin havaintoja täydentävät nyt kahden eri Pi-kokoonpanon ajolokit. Alla erotetaan päähaaran tulokset, P2.1-haaran kokeet ja tuotantokäytön avoimet ehdot.

## 1. Käyttörajat

| Ympäristö | Tila | Rajaus |
|---|---|---|
| Työaseman Docker | Vain vaarattomat referenssikokeet | Suora paikallisen mallin reitti vaatii vain paikallisosoitteessa kuuntelevan palvelun. Oikeat kolmannen osapuolen agentit ajetaan eristetyssä VM:ssä. |
| LAN-eristetty Incus KVM | Pi + Qwen3-4B toteutettu päähaarassa | Ensimmäinen oikea ajo on dokumentoitu. Vienti vaatii erillisen hyväksynnän. |
| Sama VM-raja ja työaseman Qwen4 | P2.1 katselmoitu ja yhdistetty päähaaraan 17.12.2026. [Live-kierros 18.12.2026](../results/live-round-2026-12-18.md) verkkokortittomassa VM:ssä: 9/9 tehtävää, 54 täsmättyä kutsua. | Ajokohtainen välitys on tarkoitettu synteettiselle testiaineistolle. |
| Tuotanto ja jaettu klusteri | Ei hyväksytty. Stage 2 jäädytetty. | [Työjonon](../ROADMAP.md#open-work) rivi M4.3 ja tämän yhteenvedon §5 ovat vielä avoinna. |

## 2. Mitä mittaukset osoittavat? (I10)

| Koe | Havainto | Rajaus |
|---|---|---|
| [VM-harjoitus](../results/vm-rehearsal-2026-12-15.md) | 7/7 verkon tarkistusta ja 6/6 Docker-testiä hyväksyttiin. | Erikseen valmisteltu referenssikuorma. |
| [D1](../results/d1-gvisor-spike-2026-12-16.md) | Lukittu `runsc release-20261207.4`, `seccheck` ja erillinen kirjoitusestokoe toimivat. | Suoritusajan 1,75-kertainen mediaani suhteessa `runc`-ajoon koskee vain tätä vertailukuormaa. |
| [Pi ja Qwen3-4B](../results/pi-study-2026-12-16.md) | 3/4 tehtävää läpi kahdesti. S4:n virheellinen Python pysäytti viennin. | `runc` ja synteettinen anturilähde. S4 oli ohjelmointivirhe. |
| [Pi ja isännän Qwen4](../results/p21-study.md) | Neljä erillistä S1-koetta ja 16 sarjojen tehtäväsuoritusta läpi. 120 kutsua täsmäsi. 36 380 kehystä, ei raportoituja pudotuksia tai purkuvirheitä. | Valitut `seccheck`-pisteet. S2:n README-tiedostosta havaittiin luku viimeisessä sarjassa. Mallille päätynyttä sisältöä ei todennettu. Yhdessäkään Qwen4-ajossa ei kirjattu sääntöosumia. |
| [P2.1:n erilliset kontrollikokeet](../results/p21-study.md#what-failed-and-what-was-checked-independently) | Ylimääräinen liitos pysäytti ajon ennen avainta. Kirjoitus suojattuun tehtävätiedostoon estyi (`EACCES`, AS-001). Katkennut anturiyhteys johti `503`-vastaukseen ja AS-090-päätökseen ilman mallikutsua. VM:n laajennettu Docker-sarja läpäisi 7/7 testiä. | Kontrollit olivat erillisiä Pi:n Qwen4-sarjoista. Ensimmäisessä instrumentoidussa Qwen3-kokeessa havaittiin 116 pudotusta ja vienti jäi pitoon. |

Kaikissa Qwen4-tuloksissa `runtime_verified=false`, `release_gate_opened=false` ja hyväksyntä `PENDING`. [Aineiston tiivisteet](../results/p21-evidence.sha256) mahdollistavat tallennettujen tiedostojen vertailun. Niistä ei voi päätellä, että VM:n tila tai mallin painot on varmennettu.

---

## 3. Löydetyt ja JO SULJETUT kriittiset tietoturvaviat

### 3.1 Alkuperäisen arkkitehtuurikatselmuksen viat (`F01–F11` — Suljettu `M0–M1.5`)
- **`F04` (KRIITTINEN):** SSE-suoratoistovastaukset ohittivat *Evidence Barrierin* kokonaan → korjattu pidättämään myös `text/event-stream` ennen ensimmäistä tavua.
- **`F05` (KRIITTINEN):** Negatiivinen `max_tokens` kasvatti budjettia ja DLP oli pelkässä hälytystilassa → korjattu tiukkaan positiiviseen kokonaislukurajaan ja estävään `dlp_action: "block"`-oletukseen.
- **`F06–F08`:** Muistinvarainen kerääjä, pääkäyttäjäoikeuksin ajettu `docker pause`, `0666`-pistoke ja toistuvien samojen hälytysten väärä korrelaatio → korjattu SQLite WAL -kerääjällä, erillisellä `Enforcer`-komponentilla, `0660`-pistokkeella ja 3 eri sääntöperheen korrelaatiolla (`AS-100`).
- **`F09–F10`:** `/proc`-attestaation kirjoitettavat `tmpfs`-aukot ja IPv6-reittien ohitus, ilman `O_NOFOLLOW`-suojaa tehty vienti sekä IPv6-mapattu SSRF (`::ffff:169.254.169.254`) → kaikki suljettu ja E2E-testattu.

### 3.2 Ulkoisten lippulaiva-auditointien löydökset, jotka ON JO SULJETTU `P0`:ssa (`2339a3d`)
- **`P0.0` (Yhden levyn riski):** Koko historia varmistettu ulkoiseen yksityiseen Git-etärepoon.
- **`P0.1` / `CBN-04` (KRIITTINEN isäntä- ja kotiverkkoriski):** `tools/incus_lab.sh` loi aiemmin VM:n oletussillalle, josta pääsi kotiverkkoon ja isäntäkoneen portteihin → lisätty Incus-verkkosäännöt (`agent-sandbox-offline`/`online`), jotka pudottavat liikenteen kotiverkkoon (RFC1918), link-local-osoitteisiin ja isäntään.
- **`P0.2` / `FBL-04` / `CBN-02` (KRIITTINEN attestaatioaukko):** Ulkoinen `/proc`-attestaatio hyväksyi aiemmin mitkä tahansa ylimääräiset lukutilaiset (`:ro`) liitokset `/etc`:n ja `/run`:n ulkopuolella → lisätty eksplisiittinen `:ro`-kohdepolkujen sallintalista ja rajattu `extra_docker_args` vain `-e KEY=VAL`-muuttujiin.
- **`P0.3` / `CBN-03` (KRIITTINEN moniosaisen viestin DLP-ohitus):** Salaisuuden tai `sk-sbx-...`-avaimen pilkkominen kahdeksi peräkkäiseksi `content`-taulukon tekstilohkoksi ohitti skannauksen → viestin osat yhdistetään skannausta varten ja tunnistukseen lisättiin `github_pat_*`, `glpat-*`, `AIza*`, `hf_*` sekä `AWS_SECRET_ACCESS_KEY`.
- **`P0.4` / `CBN-07` (Enforcer-palautuminen ja WAL-lukkiutuminen):** Kaatuminen heti `REQUESTED`-kirjauksen jälkeen ohitti avaimen kuoletuksen uudelleenkäynnistyksessä, ja rinnakkainen lukija lukitsi `wal_checkpoint(FULL)`-kutsun → korjattu idempotentilla uudelleensuorituksella ja `PASSIVE`-tarkistuspisteellä.
- **`P0.5` / `FBL-06` (Orvoksi jäävä kontti):** Kontin PID 1 muutettu rajatuksi uneksi (`timeout + 60 s`), jotta kontti siivoaa itsensä, vaikka ohjainprosessi tapettaisiin.

---

## 4. P1:n tila ja P2.1:n jäljellä olevat rajat

[P1.1–P1.5](https://github.com/Digitanalogik/ai-box/blob/v1.2.0/docs/ROADMAP.md) yhdistettiin muutoksessa `8871259`. Korjaukset koskivat tapahtumajonon järjestysnumeroita, vertailutestejä, paikallisen palvelun kuunteluosoitetta, ennen lähetystä tehtävää valvontatarkistusta, riskimuutosten tunnistusta ja tehtävän välittämistä agentille.

- **Yhteys isäntään.** [Välittäjä](../architecture.md#host-inference-for-an-offline-pi-run) ei avaa uutta TCP-porttia työasemalla. Se välittää tarkistetun pyynnön sisällön työaseman mallille. DLP tunnistaa vain sille tunnetut muodot. VM:n ohjausohjelmistoon ja isännän Incus-hallintaoikeuksilla toimivaan asiakkaaseen luotetaan. Istunnon lopun täsmäytys ei vahvista etukäteen yksittäisen kutsun valvontapäätöstä.
- **Kuunteluosoite.** [Radiancen havaittu kuunteluosoite](../testing.md#host-inference-probe) oli `0.0.0.0:8000` aiemman LibreChat-käytön vuoksi. VM:n tarkistus näkee vain VM:n omat kuuntelijat. Isännän rajaus on erillinen jatkotoimi. Lähiverkosta saavutettavuutta ei testattu.
- **Havainnot ja päätökset.** Vastaanottimen jonon tyhjentyminen ei takaa, että kaikki gVisorin tapahtumat ovat saapuneet. Työkalun ehdotus, toteutunut järjestelmäkutsu ja sääntöpäätös on osoitettava erikseen.
- **Todentaja.** Verkoton kontti käyttää luotettuja vertailutestejä. Testattava Python-koodi voi silti vaikuttaa samassa tulkissa tehtyyn arvioon (P2.7). Pistekortin `TRUSTWORTHY_CLEAN` koskee kyseistä suoritusta ja sen käytettävissä olevia havaintoja.

---

## 5. Kahdeksan ehdotonta porttia ennen tulevaa yritysklusteria (Stage 2 Veto Gates)

Kun projekti aikanaan etenee PoC v1:stä yrityksen omaan Kubernetes-klusteriin (`M4.3`), käyttöönotto vaatii näiden kahdeksan portin läpäisyn oikealla klusterilla ([ADVERSARIAL-BRIEF.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/pre-audit/ADVERSARIAL-BRIEF.md)):
1. **Identiteetti ja eristys:** Jokaisella yrityksellä ulkoinen ennakkotodiste ja yksikäsitteinen Pod/yrityssidonta; nolla avainvuotoa ja nolla luvatonta verkkovirtaa.
2. **Todisteet ennen luovutusta (`I4`):** Valittu anturi täyttää `D1`-kriteerit; nolla mallitavua ennen sulun kuittausta; valvontakatko palauttaa `503`.
3. **Varmennettu karanteeni:** Kriittinen pysäytys todennetaan ulkoisesti määräajassa (`D6`); kerääjällä ja SIEMillä on nolla hallintaoikeutta klusteriin (`D44`).
4. **Budjetti ja palautuminen:** Nolla kadonnutta peruutusta tai selittämätöntä kulua tietokannan palautuksen ja 4 rinnakkaisen työn kuorman alla.
5. **Tietojen huoltajuus:** Nolla pilvivarareittiä, nolla työtilojen välistä GPU-välimuistivuotoa ja jokainen julkaisu sidottu vahvistettuun kohde-Git-puuhun.
6. **Säilytys ja hävitys (`D40`):** Todistettu aikarajattu poisto (myös tarkastuskopiot ja välimuistit), eikä varmuuskopion palautus herätä kuoletettuja avaimia.
7. **Toimitusketju (`D53`):** Kaikki konttikuvat ja mallipainot sidottu muuttumattomiin tiivisteisiin ja allekirjoitettuun alkuperään.
8. **Poikkeamavalmius:** Päivystäjä pystyy eristämään ajon, säilyttämään todisteet ja palauttamaan puhtaan tilan ilman järjestelmän kehittäjän apua.
