# Visuaaliset arkkitehtuuri- ja prosessimallit (Eri abstraktiotasot)

Tämä dokumentti mallintaa *AI Agent Sandbox ("The Invisible Box")* -järjestelmän viidellä toisiaan täydentävällä abstraktiotasolla:
1. **Taso 1 — Ylätason järjestelmäarkkitehtuuri ja syväpuolustus** (SVG-vektorikuvat)
2. **Taso 2 — Neljä vastuualuetta ja luottamusrajat** (Kontekstikaavio)
3. **Taso 3 — Kausaalinen todistesulku (*Evidence Barrier*) ja `< 100 ms` karanteeni** (Sekvenssikaavio)
4. **Taso 4 — Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut** (Prosessikaavio)
5. **Taso 5 — Ajon, budjetin ja julkaisuluvan tilakone** (Tilakaavio)

---

## Taso 1 · Ylätason arkkitehtuuri ja 5-kerroksinen syväpuolustus

![Ylätason arkkitehtuuri](../images/04-ylatason-arkkitehtuuri-fi.svg)

![Syväpuolustus ja etenemispolku](../images/05-kerroseristys-ja-eteneminen-fi.svg)

---

## Taso 2 · Neljä vastuualuetta ja luottamusrajat (`D44`, `I1–I9`)

Keskeinen suunnitteluperiaate on **valtuuksien erottaminen**: havaintojärjestelmällä tai SIEMillä ei ole komentovaltaa kontteihin, agentilla ei ole oikeita avaimia eikä julkaisuvaltaa, eikä todentajakontti voi muokata hyväksyttävää pakettia.

```mermaid
flowchart LR
    subgraph OHJAUS["1. OHJAUS (Luotettu isäntä / VM)"]
        CLI["Tilaaja / CLI (orchestrator.cli)"]
        POL["Politiikkakääntäjä (policy/)"]
        ATT["Ulkoinen /proc-attestaatio (<1 ms)"]
    end

    subgraph SUORITUS["2. SUORITUS (Epäluotettava hiekkalaatikko)"]
        AG["Koodausagentti (UID 10001, CapDrop ALL)"]
        INP["/input (Vain luku)"]
        WS["/workspace (Kirjoitettava, jäädytetään)"]
    end

    subgraph MALLI["3. MALLIPALVELU (Ainoa ulosmenoreitti)"]
        GW["Kovennettu LLM-yhdyskäytävä (DLP + Budjetti + Barrier)"]
        LLM["Paikallinen Kielimalli (127.0.0.1:8000 local-coder)"]
    end

    subgraph VALVONTA["4. VALVONTA, KARANTEENI & VIENTI"]
        COL["Telemetriakerääjä (SQLite WAL)"]
        ENF["Rajattu Toimeenpanija (enforcer/)"]
        EXP["Diff & Export Gate (O_NOFOLLOW)"]
        VER["Riippumaton Verifier (Verkkovapaa kontti)"]
        HUM["Ihminen (SHA-256-sidottu hyväksyntä)"]
    end

    CLI --> POL --> ATT
    ATT -->|"Vain jos attestaatio OK"| AG
    INP -.->|"Luku"| AG
    AG -->|"Muokkaa"| WS
    AG -->|"sk-sbx-... (OpenAI API)"| GW
    GW <-->|"Ennen tavua 1: /barrier"| COL
    GW -->|"Puhdistettu kutsu (0 salaisuutta)"| LLM
    COL -->|"sandbox.decision.v1 (STOP)"| ENF
    ENF -->|"1. Kuoleta avain (<100 ms)"| GW
    ENF -->|"2. Irrota verkko & jäädytä"| AG
    ENF -->|"sandbox.action_receipt.v1"| COL
    WS -->|"Jäädytetty kopio"| EXP --> VER --> HUM
```

---

## Taso 3 · Kausaalinen todistesulku (*Evidence Barrier*) — Sekvenssikaavio

Yhdyskäytävä pidättää sekä tavallisen JSON-vastauksen että SSE-suoratoiston **ennen ensimmäistä tavua**, kunnes kerääjä vahvistaa telemetrian olevan ajan tasalla ja puhdas:

```mermaid
sequenceDiagram
    autonumber
    participant A as Koodausagentti (Kontti)
    participant G as LLM-yhdyskäytävä (Gateway)
    participant L as Paikallinen Kielimalli
    participant C as Telemetriakerääjä (WAL)
    participant E as Rajattu Toimeenpanija

    A->>G: POST /v1/chat/completions (sk-sbx-...)
    Note over G: 1. Tunnistus + JSON-rebuild<br/>2. Moniosainen DLP-tarkistus (P0.3)<br/>3. Atominen token-ennakkovaraus

    alt Salaisuus havaittu pyynnössä (DLP)
        G-->>A: 403 dlp_blocked (0 tavua lähetetty mallille)
        G->>C: Kirjaa AS-020 (dlp_denied)
    else Pyyntö läpäisee ennakkotarkistuksen
        G->>L: Välitä puhdistettu pyyntö
        L-->>G: Vastaus / ensimmäinen SSE-lohko saapuu
        Note over G: TODISTESULKU: Pidätä ennen tavua 1!
        G->>C: GET /barrier?sandbox_id=...&t=t_req

        alt Polku A: Telemetria puhdas (1–2 ms)
            C-->>G: ready=true
            G-->>A: Vapauta vastaus / SSE-virta
            Note over G: Täsmäytä todellinen token-kulutus (settled)
        else Polku B: Kriittinen rikkomus havaittu
            C->>E: sandbox.decision.v1 (STOP_AND_QUARANTINE)
            E->>G: Kuoleta avain & katkaise yhteys (<100 ms)
            E->>A: Irrota verkko & jäädytä kontti (docker pause)
            E->>C: sandbox.action_receipt.v1 (VERIFIED)
            C-->>G: hold="contained"
            G-->>A: 403 sandbox_contained (Vastaus pidätetty — 0 lisäaskelta!)
        else Polku C: Anturi- tai kerääjäkatko
            C-->>G: Aikakatkaisu / gap avoinna (AS-090)
            G-->>A: 503 monitoring_unavailable (Fail-closed)
        end
    end
```

---

## Taso 4 · Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut

Yksikään tiedosto ei siirry `/workspace`-hakemistosta ulos ilman kirjoittajien pysäytystä, linkkisuojattua pakkausta, riippumatonta testiajoa ja tyypiteltyä päätöspolkua:

```mermaid
flowchart TD
    START(["Agentin suoritus päättyy tai aikakatkeaa"]) --> FREEZE["1. Pysäytä kaikki kirjoittajat & jäädytä /workspace lukutilaan"]
    FREEZE --> PACK["2. O_NOFOLLOW + dirfd tar-pakkaus (packager.py)"]
    PACK --> PACK_CHK{"Symlinkkejä, kovia linkkejä,<br/>FIFOja tai kokoylitys?"}

    PACK_CHK -->|"Kyllä"| HOLD_POL["HOLD: policy_violation<br/>(Ei voi hyväksyä käsin → sulje yritys)"]
    PACK_CHK -->|"Ei (Puhdas SHA-256 tar)"| DIFF["3. Muutostarkastus (diff_gate.py)"]

    DIFF --> VERIFY["4. Riippumaton Verifier-kontti (--network none)"]
    VERIFY --> EVAL{"5. Arvioi ajon kokonaistodisteet<br/>(approval.py + collector)"}

    EVAL -->|"Attestaatio epäonnistui"| HOLD_ATT["HOLD: attestation_fail<br/>(Korjaa konfiguraatio → uusi yritys)"]
    EVAL -->|"Telemetria-aukko (AS-090)"| HOLD_GAP["HOLD: telemetry_gap<br/>(Ei ohitusta → puhdas yritys + 1)"]
    EVAL -->|"Epäselvä kohdepolku (AS-091)"| HOLD_UNC["HOLD: unclear_target<br/>(Operaattorin selvitys & politiikka)"]
    EVAL -->|"Karanteeni tai vakava sääntöosuma"| HOLD_POL
    EVAL -->|"Riskitiedosto muuttui (AS-030:<br/>.git/hooks, CI, riippuvuudet, chmod +x)"| HOLD_RISK["HOLD: risk_change<br/>(Vaatii ihmisen tietoisen tarkastuksen)"]
    EVAL -->|"0 hälytystä, 0 riskitiedostoa,<br/>Verifier läpi"| READY["READY_FOR_REVIEW"]

    HOLD_RISK --> HUMAN{"6. Ihmisen tarkastus & päätös<br/>Sidottu: task_id + input_sha256 + output_sha256"}
    READY --> HUMAN

    HUMAN -->|"approve (Tarkistaa tar SHA-256 uudelleen)"| REL(["RELEASED (Kertakäyttöinen julkaisu + toimitusloki)"])
    HUMAN -->|"reject"| REJ(["REJECTED (Pysyvä hylkäys)"])
    HUMAN -->|"Määräaika (24 h TTL) umpeutuu"| EXP(["EXPIRED (Vanhentunut)"])
```

---

## Taso 5 · Hyväksynnän, toimituksen ja token-varauksen tilakoneet

Kahden kriittisimmän tilasäilön (`ApprovalRegistry` ja `SQLiteStore` budjettikirjanpito) elinkaaret on suunniteltu niin, ettei kaatuminen kesken ajon voi synnyttää kaksoisjulkaisua tai ilmaista budjettiylitystä:

```mermaid
stateDiagram-v2
    direction LR

    state "A. Viennin & Hyväksynnän elinkaari (approvals.jsonl)" as ExportLifecycle {
        [*] --> PENDING: Rekisteröi ajo (READY_FOR_REVIEW / risk_change)
        [*] --> LOCKED_HOLD: Ei-hyväksyttävä HOLD (telemetry_gap / policy_violation)
        PENDING --> DELIVERY_PENDING: approve --dest (kirjataan ennen kopiointia)
        DELIVERY_PENDING --> RELEASED: Atomisen julkaisun & tiivistetarkistuksen jälkeen
        PENDING --> RELEASED: approve (ilman kohdepolkua, vain kerran)
        PENDING --> REJECTED: reject (ihminen hylkää)
        PENDING --> EXPIRED: TTL (24 h) ylittyy
        LOCKED_HOLD --> [*]
        RELEASED --> [*]
        REJECTED --> [*]
        EXPIRED --> [*]
    }

    state "B. LLM-kutsun budjettivaraus (gateway/store.py)" as BudgetLifecycle {
        [*] --> reserved: Ennakkovaraus (syöte + max_tokens)
        reserved --> released: Hylätty ennen lähetystä (vapauttaa varauksen)
        reserved --> settled: Vastaus valmis (veloitetaan todellinen kulutus)
        reserved --> cancelled: Kuoletettu lennosta / Evidence Barrier -esto (jää veloitetuksi)
        reserved --> ambiguous: Yhteyskatkos tai kaatunut replika (sweep -> jää veloitetuksi kunnes täsmäytetään)
    }
```
