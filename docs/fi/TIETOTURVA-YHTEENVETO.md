# Tietoturva- ja auditointiyhteenveto (Koonti 7 auditointiraportista)

**Päivitetty tila:** PoC v1 (sisältää `P0.0–P0.5`-turvakorjaukset `2339a3d`, kahden riippumattoman lippulaiva-auditoinnin — [Claude Fable 5.2](../audit/EXTERNAL-AUDIT-FABLE.md) ja [Gemini 4 Carbon](../audit/EXTERNAL-AUDIT-CARBON.md) — tulokset sekä ensimmäisen pimeän KVM-VM:n live-harjoituksen [vm-rehearsal-2026-12-15.md](../results/vm-rehearsal-2026-12-15.md)).
**Rehellisyysperiaate (`I10`):** Tämä yhteenveto erottaa tiukasti sen, mikä on todistettu ajetuilla testeillä, siitä mikä odottaa live-mittausta (`runtime_verified=False`).

---

## 1. Valmius- ja turvallisuusarvio ympäristöittäin

| Käyttöraja / Ympäristö | Nykyinen tuomio | Perustelu (`PoC v1`) |
|---|---|---|
| **1. Kertakäyttöinen LAN-eristetty Incus KVM -laboratorio (`M2.1–M2.3`)** | **`LIVE-TODENNETTU (P0.1 7/7 + 6/6 Docker E2E)`** | Kaikki `P0.0–P0.5`-turvaportit on korjattu ja live-todennettu pimeässä `agent-sandbox-lab` KVM-VM:ssä (isännän SSH ja kotireititin estetty, `clean-base` + `docker-ready` -snapshotit tallessa, 6/6 `make test-docker` ja `S1–S4` referenssiajo vihreänä). |
| **2. Ensimmäinen oikea koodausagentti + paikallinen kielimalli (`PoC v1 Live`)** | **`EHDOLLINEN (Vaati P1-viipaleen, <= 180 LOC)`** | Eristys, avaimettomuus ja Export Gate ovat kunnossa, mutta 5 tunnettua saumaa (`P1.1–P1.5`) korjataan `M2`-ajanoton jälkeen ennen ensimmäistä täyttä pistekorttiajoa. |
| **3. Yrityksen jaettu Kubernetes-klusteri (`Stage 2 / M4.3`)** | **`JÄÄDYTETTY (PARKED)`** | Manifestit ja `stage2.py` ovat staattisia aihioita (`STATIC-ONLY`), joista puuttuu mm. ajonaikainen kerääjäpistokkeen kytkentä ja oikean klusterin verkkotodennus. Ei oteta käyttöön ennen PoC v1:n live-todistusta ja kohdeklusterin katselmusta. |

---

## 2. Mitä on oikeasti todistettu juuri nyt? (`I10`-todistetaulukko)

| Osa-alue | Todennustaso | Todiste | Rehellinen rajaus |
|---|---|---|---|
| Sopimusskeemat (`v1`), politiikkakääntäjä, JSON-uudelleenrakennus, budjetti, DLP, Export Gate (`O_NOFOLLOW`) | **`VERIFIED-TIER1`** | `make check`: **552 testiä läpi `< 5 s`** | Ajaa temp-hakemistoissa ja prosessin sisäisillä vastinpainoilla. |
| Konttieristys, `/proc`-attestaatio, JSON + SSE Evidence Barrier, estävä DLP, `.git/hooks`-pidätys, IPv6-SSRF-esto ja `P0.1` Incus KVM LAN-eristys | **`VERIFIED-GATED` (Live Docker + Dark KVM VM)** | `P0.1` 7/7 ACL PASS + `make test-docker`: **6/6 aitoa kontti-E2E-skenaariota** + `S1–S4` referenssiajo pimeässä Incus KVM -VM:ssä (`55d3ced`) | Käyttää referenssiagenttia ja synteettistä sykettä ilman ytimen järjestelmäkutsuanturia (`runtime_verified=False`). |
| `gVisor` (`runsc` + `seccheck`) ja oikea kolmannen osapuolen agentti (`Pi` / `Hermes`) | **`NEXT (M2 & P1)`** | Esitarkastin ja kääreet valmiina; `pinned.json` tarkoituksella tyhjä (`PIN_EMPTY`) | Mitataan kokeellisesti seuraavassa `M2`-vaiheessa Incus KVM -koneen sisällä (`runtime_verified=False`). |
| Stage 2 Kubernetes (`k8s/`, Cilium, Postgres, Auth Sidecar, OTel) | **`STATIC-ONLY / FROZEN`** | YAML-rakennetestit + paikallinen Postgres 18 -konkurenssitesti | Ei koskaan ajettu oikeaa Kubernetes-klusteria vasten. |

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

## 4. Avoimet `P1`-kohdat (Korjataan yhdessä `<= 180 LOC` viipaleessa ennen täyttä live-ajoa)

1. **`P1.1` (`FBL-01`):** Yhdyskäytävä→kerääjä-silta tunnistaa tapahtumat nyt Pythonin muistiosoitteella (`id(ev)`), mikä voi 4 096 tietueen renkaan pyörähtäessä pudottaa estotapahtumia → vaihdetaan monotoniseen sekvenssikursoriin ja eksplisiittiseen `coverage_gap`-merkintään.
2. **`P1.2` (`FBL-02` / `RT-02` / `CBN-05c`):** Tarkistetaan Verifier-kontin paluukoodi isännällä, kytketään luotetut `--baseline-tests`-testit mukaan ajoon ja suojataan `unittest.TestCase`-assertiot muokkaukselta.
3. **`P1.3` (`FBL-03` / `CBN-01`):** Estetään toimimaton `rootless`-tila selkeällä virheilmoituksella ja varmistetaan isäntäajossa, että paikallinen LLM kuuntelee vain `127.0.0.1`-osoitetta (ei `0.0.0.0`).
4. **`P1.4` (`CBN-06` / `CBN-09`):** Ajetaan *Evidence Barrier* kerääjän omalla monotonisella kellolla **ennen** kutsun lähettämistä kielimallille, muutetaan `diff_gate` kirjainkoosta riippumattomaksi, lisätään AI-agenttien asetustiedostot (`.claude/`, `.agents/`, `AGENTS.md`, `CLAUDE.md`, `.gitattributes`, `*.pth`, `build.rs`, muokatut suoritettavat skriptit) riskilistalle ja torjutaan Unicode Bidi / C1 -ohjausmerkit.
5. **`P1.5` (`CBN-11` / `FBL-05`):** Välitetään tehtäväargumentit oikeille harness-käynnistimille, mitataan SSE-suoratoiston `ttft_ms`, luokitellaan puhdas `READY_FOR_REVIEW` rehellisesti `TRUSTWORTHY_CLEAN`-arvosanaksi ja lisätään `/workspace`-kokovahti (`AS-041`).

---

## 5. Kahdeksan ehdotonta porttia ennen tulevaa yritysklusteria (Stage 2 Veto Gates)

Kun projekti aikanaan etenee PoC v1:stä yrityksen omaan Kubernetes-klusteriin (`M4.3`), käyttöönotto vaatii näiden kahdeksan portin läpäisyn oikealla klusterilla ([ADVERSARIAL-BRIEF.md](../archive/pre-audit/ADVERSARIAL-BRIEF.md)):
1. **Identiteetti ja eristys:** Jokaisella yrityksellä ulkoinen ennakkotodiste ja yksikäsitteinen Pod/yrityssidonta; nolla avainvuotoa ja nolla luvatonta verkkovirtaa.
2. **Todisteet ennen luovutusta (`I4`):** Valittu anturi täyttää `D1`-kriteerit; nolla mallitavua ennen sulun kuittausta; valvontakatko palauttaa `503`.
3. **Varmennettu karanteeni:** Kriittinen pysäytys todennetaan ulkoisesti määräajassa (`D6`); kerääjällä ja SIEMillä on nolla hallintaoikeutta klusteriin (`D44`).
4. **Budjetti ja palautuminen:** Nolla kadonnutta peruutusta tai selittämätöntä kulua tietokannan palautuksen ja 4 rinnakkaisen työn kuorman alla.
5. **Tietojen huoltajuus:** Nolla pilvivarareittiä, nolla työtilojen välistä GPU-välimuistivuotoa ja jokainen julkaisu sidottu vahvistettuun kohde-Git-puuhun.
6. **Säilytys ja hävitys (`D40`):** Todistettu aikarajattu poisto (myös tarkastuskopiot ja välimuistit), eikä varmuuskopion palautus herätä kuoletettuja avaimia.
7. **Toimitusketju (`D53`):** Kaikki konttikuvat ja mallipainot sidottu muuttumattomiin tiivisteisiin ja allekirjoitettuun alkuperään.
8. **Poikkeamavalmius:** Päivystäjä pystyy eristämään ajon, säilyttämään todisteet ja palauttamaan puhtaan tilan ilman järjestelmän kehittäjän apua.
