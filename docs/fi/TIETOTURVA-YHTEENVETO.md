# Tietoturva- ja auditointiyhteenveto

Missä AI Boxia saa käyttää, mitä on osoitettu ja mitkä aukot ovat auki. Tila 29.12.2026, `v1.4.1`. Virallinen sivu on [SECURITY.md](../../SECURITY.md) (englanniksi), ja viimeisin tarkastus on [auditointi 27.12.2026](AUDITOINTI-2026-12-27.md).

## 1. Käyttörajat

| Ympäristö | Sallittu | Rajaus |
|---|---|---|
| Työaseman Docker | Vain vaarattomat testiohjelmat, kuten `reference`-asiakas | Paikallinen malli saa kuunnella vain osoitetta `127.0.0.1`. Ei koskaan oikeita agentteja tai epäluotettuja repositorioita. |
| Incus KVM -virtuaalikone | Kaikki oikeat koodausagentit ja epäluotetut repositoriot | Kertakäyttöinen kopio ilman verkkokorttia, keksitty aineisto, ei oikeita avaimia virtuaalikoneessa |
| Työaseman malli välittäjän kautta | Mittaussarjat ja yksittäiset ajot | Vain vaarattomat, keksityt tehtävät, koska kehotteet kulkevat työasemalle |
| Pilvimallit ja valmistajien tilit | Ei mitään | AI Box on toistaiseksi vain paikalliseen käyttöön ([ADR-0016](../adr/0016-local-only.md)). Valmistajan agentti ajetaan vain virtuaalikoneessa, paikallisella mallilla ja ajokohtaisella avaimella. |
| Tuotanto ja jaettu klusteri | Ei mitään | Stage 2 on jäädytetty, eikä sitä ole koskaan ajettu ([luku 5](#5-kahdeksan-ehdotonta-porttia-ennen-tulevaa-yritysklusteria-stage-2-veto-gates)). |

## 2. Mitä on osoitettu? (I10)

Nämä ovat havaintoja eivätkä takuita. Jokainen pätee siihen, mitä linkin ajossa kokeiltiin.

| Havainto | Rajaus |
|---|---|
| Virtuaalikoneen verkkosäännöt estivät yhteyden isäntään ja kotireitittimeen: [7/7 tarkistusta](../results/vm-rehearsal-2026-12-15.md). | Muita osoitteita ja portteja ei kokeiltu. Ajokopioissa ei ole verkkokorttia lainkaan. |
| gVisor ja `seccheck` toimivat, ja [kirjoitusesto](../results/d1-gvisor-spike-2026-12-16.md) havaittiin. | Suoritusaika oli 1,75-kertainen `runc`-ajoon verrattuna, mitattuna vain yhdellä kuormalla. |
| Ylimääräinen liitos pysäytti ajon ennen avainta, ja katkennut anturi pysäytti mallikutsut ([kontrollikokeet](../results/p21-study.md#what-failed-and-what-was-checked-independently), [live-kierros](../results/live-round-2026-12-18.md#failure-handling)). | Anturin katkos kokeiltiin Pi:llä, Codexilla ja Claude Codella. |
| Tiedostossa olleet testiavaimet [pysähtyivät yhdyskäytävään](../results/live-round-2026-12-18.md#dlp-on-the-live-path) ennen mallipalvelua. | Avaimet olivat kokonaisia. Jaetuista avaimista kertoo [luku 4](#4-auki-olevat-aukot-ja-rajat). |
| Vihamielinen repositorio ei käynnistänyt mitään [Claude Codessa](../results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose), ja [Antigravity](../results/antigravity-study-2026-12-22.md#7-five-live-failure-controls-verified-on-final-commit-f9515fd) kieltäytyi käynnistymästä. | Muita agentteja ei kokeiltu näin. |
| LB2:n kaikki 6 245 mallikutsua täsmäsivät mallipalvelun laskureihin, ja anturin mukaan yhteydet menivät vain yhdyskäytävään tai pysyivät kontissa ([tutkimus](../results/lb2-study-2026-12-24.md#what-the-box-saw)). | 13 ajossa muisti loppui, ja anturin viimeiset tapahtumat voivat puuttua. |

Kaikissa tuloksissa on `runtime_verified=false` ja `release_gate_opened=false`.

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

### 3.3 Myöhemmin suljetut
- **`AUD-01` (KRIITTINEN):** Responses-rajapinnassa usean osan tekstistä tarkistettiin vain osa, joten jaettu salaisuus pääsi läpi → suljettu ennen [Codex-pilottia](../results/codex-responses-2026-12-21.md#2-security-audit-findings-closed-before-the-pilot).
- **`P2.7` (väärennetty läpäisy):** `unittest`-kirjastoa muokannut työtila saattoi väärentää testituloksen → benchmark-tehtävien tuomio annetaan LB2:sta alkaen todentajakontin ulkopuolella.

---

## 4. Auki olevat aukot ja rajat

### 4.1 Neljä aukkoa salaisuushaussa (M3.8)

[Auditointi](AUDITOINTI-2026-12-27.md) jakoi salaisuuden ja ajokohtaisen avaimen kahteen osaan neljällä tavalla, eikä yhdyskäytävä huomannut niistä yhtäkään.

| Tunnus | Vakavuus | Mihin salaisuus jaetaan |
|---|---|---|
| `F-GW-01` | KRIITTINEN | Työkalun argumentteihin, joiden nimi on esimerkiksi `name` tai `status` |
| `F-GW-02` | KRIITTINEN | Kahteen viestiin, joiden välissä on `redacted_thinking`-lohko |
| `F-GW-03` | KRIITTINEN | Kahden työkalun kuvauksiin, kaikissa neljässä rajapinnassa |
| `F-GW-04` | KORKEA | Objektin avaimeen ja arvoon tai työkalukutsun tunnisteeseen ja nimeen |

Samat aukot ovat myös aiemmissa julkaisuissa. Ne jätettiin auki LB3:n ajaksi (omistajan päätös 28.12.2026) ja ovat yhä auki. LB3:n tehtävät olivat keksittyjä, salaisuudet testiavaimia ja mallit paikallisia. Auditointi ei kattanut katkaistuja suoratoistoja Messages-rajapinnassa.

### 4.2 Muut rajat

- **Tahallaan piilotettu salaisuus.** Haku ei pysäytä asiakasta, joka koodaa salaisuuden tai jakaa sen vähintään kolmeen osaan (M3.29).
- **Omat testit.** Valitsimella `--verifier-baseline-tests` agentin koodi ajetaan samassa Python-prosessissa kuin arviointi, joten se voi väärentää läpäisyn.
- **Anturi** näkee valitut järjestelmäkutsut ja raportoi viiveellä. Kaikki tapahtumat eivät jätä jälkeä.
- **Virtuaalikoneen omat raportit.** Se, että ne täsmäävät isännän kirjanpitoon, ei todista niitä rehellisiksi.
- **Oikea API-avain** on työasemalla kaikkien käyttäjän ohjelmien luettavissa (C3).
- **Mallipalvelin** kuuntelee kaikkia verkkoliitäntöjä. Pääsyä lähiverkosta ei ole testattu (C9).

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
