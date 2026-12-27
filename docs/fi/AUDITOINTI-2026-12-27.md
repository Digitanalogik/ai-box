# AI Box — Projektin tilannekatsaus ja perusteellinen auditointikatselmus (27.12.2026)

- **Päivämäärä:** 2026-12-27 · **Tekijä:** Gemini Carbon (Antigravity) · **Omistaja:** Tatu
- **Auditoitu päähaara:** `master` @ `98e70e69837617e91a842d56f348075343c818ba` (`v1.4.0`-dokumenttitila)
- **Auditoitu aktiivinen kehityshaara:** `feat/lb3-plan` @ `0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee`
- **Katselmuksen laji (`ai-box-review`):** Arkkitehtuuri-, prosessi- ja tietoturvakatselmus (**check + kohdennettu hyökkäys `gateway/server.py`-salaisuusskannaukseen**)
- **Englanninkielinen tekninen vastinraportti:** [../results/audit-review-2026-12-27.md](../results/audit-review-2026-12-27.md)

> **Tiivistelmä:** Stage 1 -ydinalusta (verkkokortiton kertakäyttöinen Incus KVM -virtuaalikone, gVisor + `seccheck`-anturi, ulkoinen ennakkotodistus `attest.py`, kausaalinen Evidence Barrier, `O_NOFOLLOW`-ankkuroitu vientiportti ja verifier-kontin ulkopuolinen `judge.py`) on arkkitehtuurisesti terve, kurinalaisesti dokumentoitu ja vihreä sekä paikallisesti (`811` testiä OK) että GitHub Actionsissa. Hyökkäystarkastus kuitenkin **vahvisti neljä todellista DLP-/avainsuojauksen ohitusta (`3 CRITICAL`, `1 HIGH`)** tiedostossa [gateway/server.py](../../gateway/server.py) — suoraan tiekartan avoimen kohdan **M3.8** ytimessä. Lisäksi julkaisu `v1.4.0` puuttuu vielä varsinaisena Git-tagina, ja aktiivisessa `feat/lb3-plan`-haarassa on kaksi `MEDIUM`-tason korjaustarvetta ennen `benchmark-v3.0.0`-tagia. Kaikissa tuloksissa `runtime_verified=false` ja `release_gate_opened=false` (`I10`).

---

## 1. Projektin nykytila yhdellä silmäyksellä

| Osa-alue | Tila (2026-12-27) | Todiste ja huomio |
|---|---|---|
| **Päähaara (`master`)** | Puhdas, synkronoitu `origin/master`-haaran kanssa (`98e70e6`) | Yhdistetty 27.12.: `M3.35` ([ADR-0013](../adr/0013-sampling-per-model.md)), `M3.33` ([ADR-0014](../adr/0014-keep-what-the-agent-wrote.md)), `M3.36` ([ADR-0015](../adr/0015-whole-window-for-pi.md)) |
| **Julkaisutagit** | `v1.0.0` .. `v1.3.0`, `benchmark-v2.0.0` | **Puute (`F-GIT-01`):** [CHANGELOG.md](../../CHANGELOG.md) ja [ROADMAP.md](../ROADMAP.md) nimeävät version `v1.4.0`, mutta Git-tagia `v1.4.0` ei ole vielä luotu paikallisesti eikä `origin`-etävarastoon |
| **Paikallinen `make check` (`master`)** | **Confirmed** — `811` testiä (`21,58 s`), `OK (skipped=13)` + `tools/backlog` OK | Sisältää skeema-, jäljitettävyys-, SHA-256-, linkki- ja tuontisuuntatestit ([tests/test_traceability.py](../../tests/test_traceability.py)) |
| **GitHub Actions CI (`master`)** | **Confirmed** — `completed` / `success` | Commit `98e70e69837617e91a842d56f348075343c818ba`, `push`-ajo [52167436765](https://github.com/Digitanalogik/ai-box/actions/runs/52167436765) |
| **Aktiivinen haara `feat/lb3-plan`** | 4 committia `master`in edellä (`0cd1cab`) | CI `push`-ajo [52173386963](https://github.com/Digitanalogik/ai-box/actions/runs/52173386963) `completed` / `success`; paikallisessa worktreessä `.pyc`-hygieniavirhe (`F-LB3-01`) ja `NotLoaded`-laskurivirhe (`F-LB3-02`) |
| **Docker- ja live-VM-ajot tässä katselmuksessa** | `make test-docker`: **not run** · Live-VM: **not run** | Tallennettujen live-sarjojen SHA-256-manifestit tarkistettu; `I10`: `runtime_verified=false`, `release_gate_opened=false` kaikissa tuloksissa (**confirmed**) |
| **Tuetut koodausagentit ja API-reitit** | **11 agenttia** (12 koeasetelmaa), **4 protokollaa** | Chat Completions (8), Responses (`codex`), Messages (`claude-bare`/`claude-normal`), Gemini-silta (`antigravity` `1.6.2`) |
| **Julkaistut benchmark-sarjat** | **LB1** (720 ajoa) ja **LB2** (360 + 36 ajoa, 0 mitätöntä) | [LB2-tutkimus](../results/lb2-study-2026-12-24.md): Pi nopein (24,6 min, 28/30), Codex CLI pienin muistinkulutus (59 MiB, 26/30), Claude Code `--bare` 30/30 (taitotason ero mahtuu vielä sattuman rajoihin) |
| **Koodikannan laajuus** | 998 seurattua tiedostoa | ~32,2 kLOC tuote-, työkalu-, katselmus- ja jäädytettyä koodia + 20,5 kLOC testejä (53 tiedostoa) + 550 k riviä dokumentaatiota ja JSON/CSV-todisteita |

---

## 2. Git-, tagi-, CI- ja worktree-auditointi

### 2.1 Offline-sopimukset ja sääntöhygienia
[AGENTS.md](../../AGENTS.md)-sääntöjen mukainen erillinen todennus:
- **Paikallinen `make check` (`master` @ `98e70e69837617e91a842d56f348075343c818ba`):** **confirmed** (`Ran 811 tests in 21.582s — OK (skipped=13)` + HTML-tiekartta muodostettu).
- **GitHub Actions (`master`):** `.github/workflows/ci.yml` `push`-ajo täsmälleen SHA:lle `98e70e69837617e91a842d56f348075343c818ba`: [run 52167436765](https://github.com/Digitanalogik/ai-box/actions/runs/52167436765) — `status: completed`, `conclusion: success`.
- **GitHub Actions (`feat/lb3-plan`):** `.github/workflows/ci.yml` `push`-ajo täsmälleen SHA:lle `0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee`: [run 52173386963](https://github.com/Digitanalogik/ai-box/actions/runs/52173386963) — `status: completed`, `conclusion: success`.
- **Jäädytetyt Stage 2 -polut** (`k8s/`, `gateway/{stage2,postgres_store,auth_sidecar,token_review}.py`, `tests/test_k8s_manifests.py`): **confirmed** — `0` muutoscommittia välillä `v1.2.0..master`.
- **Salaisuus- ja polkuhygienia (`AGENTS.md §5`):** **confirmed** — `0` henkilökohtaista isäntäpolkua, oikeaa API-avainta tai `.sqlite`/`.db`-tiedostoa `master`- tai `feat/lb3-plan`-haaroissa.

### 2.2 Worktree-tilanne
Päätyöhakemiston rinnalla havaittiin auditointihetkellä **10 rinnakkaista worktreetä**:

| Worktree-ryhmä | Haarat | Havainto ja suositus |
|---|---|---|
| **Aktiivinen kehitysviipale (1 kpl)** | `feat/lb3-plan` (`../ai-box-lb3-plan`, `0cd1cab`) | Valmistelee LB3-sarjan (`M3.34`). Katso luku 5. |
| **Jo `master`iin yhdistetyt (7 kpl)** | `feat/adapter-claude`, `feat/adapter-codex`, `feat/keep-agent-work`, `feat/lb2`, `feat/lb2-results`, `feat/sampling-parameters`, `feat/whole-window` | Kaikki puhtaita ja täysin osa `master`-historiaa. Voidaan poistaa turvallisesti komennolla `python3 -B tools/wt.py remove <slice>`. |
| **Puuttuva kansio / `prunable` (1 kpl)** | `feat/adapter-grok` (`../ai-box-adapter-cursor`, `cd9947d`) | Hakemisto on poistettu levyltä, mutta worktree-merkintä on jäljellä (ADR-0011, Grok Build omassa haarassaan). `git worktree prune` siivoaa merkinnän. |
| **Korvautunut vanha kehityshaara (1 kpl)** | `feat/hard-benchmark` (`../ai-box-hard-benchmark`, `43959e4`) | 9 committia `origin/feat/hard-benchmark`in edellä ja seuraamaton `docs/todo/`-kansio; LB2 toteutui lopulta `feat/lb2`-haaran ja `benchmark-v2.0.0`-tagin kautta. Tarkista `docs/todo/` ennen poistoa. |

---

## 3. Tietoturva-auditointi: Kymmenen invarianttia (`I1`–`I10`)

```mermaid
flowchart LR
    G["Sandbox-kontti (UID 10001, runsc + seccheck)"] -->|"sk-sbx-* (virtuaaliavain)"| GW["VM Gateway (gateway/server.py)"]
    GW -->|"1. Evidence Barrier (I4)"| COL["Collector (observe/collector.py)"]
    COL -->|"STOP (AS-100 / kriittinen sääntö)"| ENF["Enforcer (enforcer/enforcer.py)"]
    GW -->|"2. Allowlist + DLP (I1, I5, I6)"| REL["Host Relay (tools/m2_d1_spike.py)"]
    REL -->|"Incus vsock + AIZEN_API_KEY + /metrics-täsmäytys"| RAD["Radiance (127.0.0.1:8000)"]
    G -->|"Freeze -> O_NOFOLLOW (I8)"| EXP["Diff Gate + Packager + Judge (I2)"]
```

| ID | Arvio | Vahvistettu toteutus ja rajat |
|---|---|---|
| **I1 · Ei oikeita palveluavaimia kontissa** | **OSITTAIN OHITETTAVISSA (`F-GW-01..04`)** | Oikea `AIZEN_API_KEY` pysyy isäntäkoneen välittäjässä ([tools/m2_d1_spike.py](../../tools/m2_d1_spike.py)) eikä koskaan siirry VM:ään. VM-yhdyskäytävän lupaus poistaa `sk-sbx-*`-virtuaaliavain ehdoitta jokaisesta pyynnöstä on kuitenkin ohitettavissa jakamalla avain kahteen osaan luvussa 4 kuvatuilla tavoilla. |
| **I2 · Epäluotettu tuloste ei ohjaa päätöksiä** | **VAHVA** | Agentin `stdout`/`stderr` on vain diagnostinen. Benchmark-tehtävien tuomio tehdään nyt verifier-kontin ulkopuolella ([orchestrator/judge.py](../../orchestrator/judge.py)), eivätkä odotetut arvot koskaan käy kontissa (`P2.7`). Dokumentoitu raja: `--verifier-baseline-tests`-tilassa agentin koodi ajetaan yhä samassa `unittest`-prosessissa ([SECURITY.md](../../SECURITY.md)). |
| **I3 · Ulkoinen eristystodistus ennen avainta** | **VAHVA** | [orchestrator/attest.py](../../orchestrator/attest.py) tarkistaa pysäytetyn (`paused`) kontin `/proc`-tilan, `UID/GID 10001`, `Cap*=0`, `NoNewPrivs=1`, `Seccomp=2`, `/proc`-maskit, sallitut liitokset sekä IPv4/IPv6-reitit ennen avaimen luontia. |
| **I4 · Kausaalinen Evidence Barrier** | **VAHVA (tunnetuin anturirajoin)** | [gateway/server.py](../../gateway/server.py) vaatii Collectorin `/barrier?sync=1`-kuittauksen ennen upstream-yhteyttä ja ensimmäistä vastaustavua (JSON ja SSE); valvontakatko palauttaa `503`. Peruutusvahti katkaisee käynnissä olevan yhteyden (`SHUT_RDWR`). Dokumentoidut rajat: valikoidut `seccheck`-pisteet, asynkroninen viive ja aikakatkaisun pysäytysjärjestys (`P2.2`). |
| **I5 · Tiukka syöte- ja budjettivalidointi** | **VAHVA (huomio `F-GW-04`)** | `strict_json_loads` hylkää duplikaattiavaimet, `NaN`/`Infinity`-arvot, parittomat UTF-16-surrogaatit, `>100` tason sisäkkäisyyden ja `Transfer-Encoding`-otsakkeet. Kaikki neljä API-reittiä rakennetaan allowlistoista ja token-budjetti varataan atomisesti. Huomio: `tool_use.id`/`name` ja OpenAI `tool_calls[].function.name` eivät rajoita merkkijonon pituutta tai merkistöä. |
| **I6 · Estävä DLP ja nolla hiljaista varareittiä** | **OHITETTAVISSA (`F-GW-01..04`)** | Yksittäisen merkkijonon salaisuudet ja tavallinen kahden viestin jako estetään, eikä puuttuva paikallinen malli koskaan vaihdu pilvimalliin. Luvun 4 neljä rakennetta ohittavat kuitenkin `scan_and_redact_body`-tarkistuksen (`findings=[], redacted=0`). |
| **I7 · Kolmen skeeman erottelu ja Enforcer** | **VAHVA** | `sandbox.audit.v1`, `sandbox.decision.v1` ja `sandbox.action_receipt.v1` pidetään erillään; [observe/collector.py](../../observe/collector.py) tarjoaa vain lukuoikeudellisen Unix-pistokkeen ja kutsuu [enforcer/enforcer.py](../../enforcer/enforcer.py)-pysäyttäjää vain `STOP`-päätöksille. |
| **I8 · Turvallinen tiedostojärjestelmäkäsittely** | **VAHVA** | [export/packager.py](../../export/packager.py), [images/verifier/verify.py](../../images/verifier/verify.py) ja [orchestrator/docker_driver.py](../../orchestrator/docker_driver.py) käyttävät `O_NOFOLLOW` + `dirfd`-avausta, `fstat`-identiteettitarkistusta sekä Bidi-/kontrollimerkkien estoa ([export/diff_gate.py](../../export/diff_gate.py)). `M3.33`:n (`ADR-0014`) todistepaketti (`RUN.tar`) varmennetaan SHA-256-tiivisteellä, luetaan vain muistissa ilman purkua levylle, siivotaan salaisuuksista ennen katkaisua ja tulostetaan `_visible()`-suojauksen läpi. |
| **I9 · Kaatumisturvallinen fail-closed-tila** | **VAHVA** | SQLite-virhe `STOP`-päätöksen yhteydessä pakottaa hätäpysäytyksen (`emergency_container`); `AS-100` vaatii vähintään kolme eri sääntöperhettä 120 sekunnin ikkunassa; katkennut SSE-vastaus jättää koko varauksen voimaan (`ambiguous`). Avoimet parannusrivit: `P2.3` (delivery journalin katkennut viimeinen rivi) ja `C8` (vierasviestin lukuaikaraja). |
| **I10 · Rehelliset verifiointiväitteet** | **VAHVA (confirmed)** | Kaikissa ajureissa, tuloskorteissa ja `docs/results/*.json`-tiedostoissa `runtime_verified=false` ja `release_gate_opened=false`. |

---

## 4. Vahvistetut tietoturva- ja koodilöydökset (`M3.8` ja `LB3`)

Löydökset `F-GW-01`..`F-GW-04` on **vahvistettu ajamalla toistotestit suoraan oikeita `gateway.server`- ja `gateway.gemini`-moduuleja vasten** (`findings=[], redacted=0` jokaisessa kohdassa). Ne käynnistävät suoraan tiekartan kohdan **M3.8** (*Independent attack on the newest parts of the gateway*).

| ID | Vakavuus | Kohde | Miten suojaus pettää | Pienin korjaus |
|---|---|---|---|---|
| **F-GW-01** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`LABELS`, `_texts`, rivit 904–924) | `_texts()` ohittaa jokaisen merkkijonon, jonka avain kuuluu joukkoon `LABELS` (`type`, `role`, `id`, `name`, `tool_use_id`, `tool_call_id`, `call_id`, `status`) **kaikilla syvyystasoilla**. `/v1/messages`-reitin `tool_use.input` ja Geminin `functionCall.args` / `functionResponse.response` sisältävät vapaita työkaluargumentteja, jotka malli lukee suoraan. Salaisuuden tai `sk-sbx-*`-avaimen jakaminen esim. `{"name": osa1, "status": osa2}` ohittaa sekä DLP-eston että `sk-sbx-*`-poiston. | Rajaa `LABELS`-suodatus vain protokollan kehysrakenteisiin (älä suodata `LABELS`-avaimia vapaamuotoisten `input`-, `args`- tai `response`-sanakirjojen sisällä). |
| **F-GW-02** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`rebuild_anthropic`, `_is_thought_block`, rivit 871–924) | `rebuild_anthropic()` hyväksyy `{"type": "redacted_thinking", "data": "opaque=="}`, mutta `_is_thought_block()` tunnistaa vain tyypit `"thinking"` ja `"reasoning"`, eikä `"data"` ole `_THOUGHT_KEYS`-joukossa. Kun kahden vuoron välissä on `redacted_thinking`-lohko (jonka base64-`data` päättyy esim. `==`), **sekä** `skip_thoughts=False` **että** `skip_thoughts=True` liimaavat `data`-merkkijonon puolikkaiden väliin ja estävät osuman. | Lisää `"redacted_thinking"` `_is_thought_block()`-tarkistukseen. |
| **F-GW-03** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`CONVERSATION`, `scan_and_redact_body`, rivit 903, 1003–1025) | `CONVERSATION` kattaa vain viesti- ja ohjekentät, ei `tools`-, `response_format`- eikä `stop`/`stop_sequences`-kenttiä. Kaikilla **neljällä** API-reitillä (Chat, Responses, Messages, Gemini) salaisuuden tai `sk-sbx-*`-avaimen jakaminen kahden työkalukuvauksen (`tools[0]..description` + `tools[1]..description`) tai työkaluskeeman ja viestin välille ohittaa DLP:n, vaikka mallipalvelin liittää työkalukuvaukset kehotteeseen. | Liitä `"tools"`, `"response_format"`, `"stop"` ja `"stop_sequences"` mukaan koko pyynnön `_texts()`-tarkistusketjuun. |
| **F-GW-04** | **HIGH** (`I1`, `I5`, `I6`) | [gateway/server.py](../../gateway/server.py) (`_openai_tool_call`, `rebuild_anthropic`, `_texts`, rivit 422–435, 861–865, 914–924) | (a) `_texts()` lukee sanakirjoista vain arvot, ei avaimia, joten `tool_use.input = {osa1: osa2}` ohittaa `redact_split`-tarkistuksen. (b) `rebuild_anthropic` (`tool_use.id`/`name`) ja `_openai_tool_call` (`id`/`function.name`) eivät rajoita tunnisteiden pituutta tai merkistöä, ja `LABELS` piilottaa `"id"`- ja `"name"`-kentät `_texts()`-ketjulta (`{"id": osa1, "name": osa2}`). | Lisää pituus- ja merkistörajat `id`/`name`-kentille sekä ota vapaiden JSON-objektien avaimet mukaan jaetun tekstin tarkistukseen. |
| **F-LB3-01** | **MEDIUM** | [tests/test_harness_wrappers.py](../../tests/test_harness_wrappers.py) (`WrapperHygieneTests`, rivit 1158–1196) | `../ai-box-lb3-plan`-worktreessä paikallinen `make check` kaatuu 4 `UnicodeDecodeError`-virheeseen, koska kansiossa on `images/harnesses/__pycache__/*.pyc` ja `wrapper_files()` lukee jokaisen tiedoston UTF-8-tekstinä suodattamatta `__pycache__`-kansioita. | Suodata `__pycache__` ja `.pyc` pois `wrapper_files()`-funktiossa ja poista syntyneet `.pyc`-tiedostot worktreestä. |
| **F-LB3-02** | **MEDIUM** | `feat/lb3-plan`: `tools/bench_series.py` (`run_series`, rivit 682–707) | Kun mallipalvelin kieltäytyy lataamasta mallia (`NotLoaded`, esim. `mistral-5-nano` muistipulan vuoksi), `skipped` jää todeksi ja kasvattaa `failures += 1` kohti `GIVE_UP = 3` -rajaa. Kolme peräkkäistä `NotLoaded`-solua (esim. uusinta-ajossa, jossa vain kyseisen mallin tehtävät puuttuvat, tai kahden suuren mallin peräkkäisessä muistivirheessä) katkaisee koko sarjan virheeseen `"3 tasks in a row without a valid attempt"`. | Älä kasvata alustavirheiden `failures`-peräkkäislaskuria `NotLoaded`-tilanteessa. |
| **F-GIT-01** | **MEDIUM** | [CHANGELOG.md](../../CHANGELOG.md), [ROADMAP.md](../ROADMAP.md) | Commit `98e70e6` nimeää julkaisun `v1.4.0` (2026-12-27), mutta Git-tagia `v1.4.0` ei ole luotu paikallisesti eikä `origin`-etävarastoon. | Omistajan päätös: luo annotoitu tagi `v1.4.0` commitille `98e70e6` tai seuraavalle korjauscommitille. |

### Kompakti toistotesti (`<=35 LOC`, vahvistettu `master` @ `98e70e6`)

```python
from gateway.server import rebuild_anthropic, rebuild_openai, scan_and_redact_body
from gateway import gemini as gemini_proto

LIMITS = {"max_tokens_cap": 262144, "default_max_tokens": 1024, "gemini_default_max_tokens": 64000}
KEY = "sk-sbx-liveRunVirtualKey1234567890abcdef"
A, B = "ghp_123456789012345678", "90123456789012345678"

for name, fn, req in [
    ("F-GW-01a_messages_LABELS", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {"name": KEY[:18], "id": KEY[18:]}}]}]}),
    ("F-GW-01b_gemini_LABELS", gemini_proto.rebuild_gemini, {
        "contents": [{"role": "model", "parts": [{"functionCall": {"name": "sh", "args": {"name": A, "status": B}}}]}]}),
    ("F-GW-02_redacted_thinking", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "user", "content": A}, {"role": "assistant", "content": [{"type": "redacted_thinking", "data": "opaque=="}]}, {"role": "user", "content": B}]}),
    ("F-GW-03_tools_split", rebuild_openai, {"model": "coder", "max_tokens": 64, "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"type": "function", "function": {"name": "f1", "description": A}}, {"type": "function", "function": {"name": "f2", "description": B}}]}),
    ("F-GW-04_dict_key_val", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {A: B}}]}]}),
]:
    body, _ = fn(req, LIMITS)
    _, findings, redacted = scan_and_redact_body(body, active_key=KEY)
    assert findings == [] and redacted == 0, (name, findings, redacted)
```

---

## 5. Aktiivisen `feat/lb3-plan`-haaran (`0cd1cab`) arvio

Haara `feat/lb3-plan` (18 tiedostoa, `+2178 / -59` riviä, joista `1678` riviä on `docs/results/lb3-model-service-2026-12-27.json`) valmistelee `M3.34`-rivin LB3-mittaussarjaa varten:
- **Ennakkoon lukittu tutkimussuunnitelma** (`docs/results/lb3-study-plan-2026-12-27.md`): Pi `1.10.0` × 7 paikallista mallia ajatteluasteineen = 22 yhdistelmää × 10 tehtävää (`S1`–`S9`) × 3 kierrosta = **660 tehtävää**, 8 kumottavaa hypoteesia (`H1`–`H8`) ja täsmälleen **28 ennalta lukittua parivertailua** (perheen sisäinen väärän positiivisen todennäköisyys laskee 70 %:sta 28 %:iin, simuloitu skriptillä `reviews/lb3/planned_pairs.py`).
- **Live-pilotit läpäisty:** Kaikki 7 mallia läpäisivät `probe`-tarkistuksen Radiance `2.13.0` -palvelimella, 22/22 oikean mallin S1-pilottia ratkesi puhtaasti, ja `qwen4:low` ajettiin läpi tehtävillä `S6a`–`S9` (4/5 ratkaistu).
- **Mittauskorjaukset:** Aikakatkaisuun (`time limit`) tai täyteen konteksti-ikkunaan (`context window full`) päättynyt ajo ei enää voi kirjautua ratkaistuksi (`_tests_passed`), ja isännän katkaisema viimeinen vastaus (`cut`) lasketaan mukaan Radiancen `/metrics`-erotuksesta.
- **Suositus:** Kun `F-LB3-01` ja `F-LB3-02` on siistitty, haara on teknisesti valmis yhdistettäväksi `master`iin ja tagattavaksi nimellä `benchmark-v3.0.0`.

---

## 6. Tiekartan (`Now` / `Next`) ja ylläpitovelan tilanne

[ROADMAP.md](../ROADMAP.md) pitää aktiivisen `Now`-ryhmän täsmälleen viidessä rivissä:

1. **`M3.34` (LB3, `benchmark-v3.0.0`):** Koodi `master`issa (`v1.4.0`), suunnitelma ja pilotit haarassa `feat/lb3-plan` (`0cd1cab`). Vaatii ristiinkatselmuksen, `F-LB3-01`/`F-LB3-02`-viimeistelyn, `benchmark-v3.0.0`-tagin sekä 14–32 tunnin varatun GPU+RAM-ikkunan (`>=52,5 GiB` vapaata keskusmuistia `mistral-5-nano`-mallia varten).
2. **`M3.8` (Riippumaton hyökkäys yhdyskäytävän uusimpiin osiin):** Valmis käynnistettäväksi — tämän katselmuksen löydökset **`F-GW-01`..`F-GW-04`** muodostavat ensimmäisen korjattavan erän ennen `M3.25`-pilkkomista (*Attack first, then restructure*).
3. **`C9` (Sulje mallipalvelin lähiverkolta):** Avoin työasematason verkkorajaus (Radiance-portti `8000` vain isännälle ja LibreChatin Docker-sillalle; portti `3080` kiinni tai tietoisesti auki).
4. **`M3.21` (Yksi tuomio per yritys sarjaraportissa):** Avoin — vahvistettu tiedostosta [tools/bench_series.py](../../tools/bench_series.py), jossa `report()` suodattaa `valid`-listan ja laskee `passed`-luvut yhä tallennetusta `c["status"]`-arvosta uudelleenlasketun `judge(c)`-tuomion sijaan.
5. **`P2.5` (Poista käyttämätön vanha koodi):** Avoin — noin 4 000 riviä käyttämätöntä koodia ja kolme ensin kirjoitettavaa korvaavaa testiä on valmiiksi harjoiteltu katselmuksessa [project-review-2026-12-22.md](../results/project-review-2026-12-22.md).

**Rakenteellinen ylläpitovelka (`Next`):** Kolme suurta tiedostoa (`benchmark/runner.py`, `gateway/server.py`, `orchestrator/docker_driver.py`, kukin ~2,4–2,6 kLOC), 50 yli 20 haarautumispisteen funktiota (`M3.32`), asiakastietojen hajautuminen useisiin tauluihin (`M3.23`), viisi erillistä turvallista polkukävelijää ([LESSONS.md](../LESSONS.md)) sekä `docker_driver.py`:ssä sijaitseva delivery journal (`P2.3`). Kaikki on aikataulutettu hallitusti `M3.8`:n jälkeisiin viipaleisiin.

---

## 7. Katselmuksen kattavuus (`Covered` / `Not covered`)

- **Katettu (`confirmed`):**
  - Git-historia `v1.3.0..master`, tagit, `origin`-synkronointi, GitHub Actions CI -ajot täsmällisille SHA-tiivisteille (`98e70e6` ja `0cd1cab`) sekä kaikkien worktree-hakemistojen tila.
  - Paikallinen `make check` päähaarassa (`811` testiä OK) sekä `test_bench_series` (`79` testiä OK) ja `test_traceability` (`9` testiä OK) `feat/lb3-plan`-haarassa.
  - Lähdekooditason auditointi invarianteille `I1`–`I10` ([CODE-MAP.md](../CODE-MAP.md):n kaikki ajopolun moduulit), jäädytettyjen Stage 2 -polkujen muuttumattomuus, `I10`-lippujen tarkistus ja henkilökohtaisten polkujen skannaus.
  - Suorat toistotestit `gateway/server.py`- ja `gateway/gemini.py`-salaisuusskannausta vastaan (`F-GW-01`..`F-GW-04`).
- **Ei katettu (`not run`):**
  - `make test-docker` isäntäkoneen Dockeria vasten (**not run**).
  - Live-ajo kertakäyttöisessä Incus-VM:ssä ja Radiance-mallipalvelinta vasten (**not run**).
  - Työaseman LAN-porttien (`8000` / `3080`, rivi `C9`) ulkoinen tarkistus toiselta lähiverkon laitteelta (**not run**).
  - Täydellinen tilakone- ja peruutuskilpajuoksuhyökkäys `/v1/messages`-suoratoistopolkua vastaan (kuuluu varsinaiseen `M3.8`-viipaleeseen).

---

## 8. Suositeltu etenemisjärjestys ja päätöspisteet

1. **Julkaisutagi `v1.4.0` (`F-GIT-01`):** Päätä, tagataanko nykyinen `master` (`98e70e6`) `v1.4.0`:ksi sellaisenaan vai seuraavan korjauksen jälkeen.
2. **`feat/lb3-plan`-haaran viimeistely (`M3.34`):** Korjaa `F-LB3-01` (`__pycache__`-suodatus `wrapper_files()`-funktiossa) ja `F-LB3-02` (`NotLoaded`-käsittely ilman `GIVE_UP`-keskeytystä), yhdistä `master`iin ja luo `benchmark-v3.0.0`-tagi ennen LB3-sarjaa.
3. **`M3.8`-korjausviipale yhdyskäytävään:** Sulje `F-GW-01`..`F-GW-04` ensin epäonnistuvilla yksikkö- ja integraatiotesteillä ja sitten korjauksella tiedostossa [gateway/server.py](../../gateway/server.py) ennen ulkoisia arkistoja ja ennen `M3.25`-pilkkomista.
4. **Worktree- ja koodisiivous (`P2.5`, `M3.21`, `C9`):** Poista 7 yhdistettyä worktreetä (`tools/wt.py remove`) + `git worktree prune`, lukitse LAN-portti `8000` (`C9`), ja anna aloituslupa `M3.21`- sekä `P2.5`-viipaleille.
