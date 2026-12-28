# Visuaaliset arkkitehtuuri- ja prosessimallit (Eri abstraktiotasot)

Tämä dokumentti mallintaa *AI Agent Sandbox ("The Invisible Box")* -järjestelmän viidellä toisiaan täydentävällä abstraktiotasolla:
1. **Taso 1 — Kokeiden eteneminen** (Aikajana)
2. **Taso 2 — Agentti, yhdyskäytävä ja työaseman malli** (Luottamusrajat)
3. **Taso 3 — Todistesulku (*Evidence Barrier*) ennen mallikutsua** (Sekvenssikaavio)
4. **Taso 4 — Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut** (Prosessikaavio)
5. **Taso 5 — Ajon, budjetin ja julkaisuluvan tilakone** (Tilakaavio)

---

## Taso 1 · Kokeiden eteneminen

```mermaid
flowchart TD
    A["Virtuaalikone ja testiohjelma · 15.12.2026<br/>verkon esto ja Docker-testit toimivat"]
    B["Ensimmäiset Pi-ajot · 16.–18.12.2026<br/>oikea agentti, paikallinen malli, gVisor ja anturi"]
    C["LB1 · 20.12.2026<br/>8 agenttia, 720 ajoa, kaikki läpi"]
    D["Codex CLI, Claude Code ja Antigravity · 21.–23.12.2026<br/>kolme uutta rajapintaa, 285 ajoa, kaikki läpi"]
    E["LB2 · 24.12.2026<br/>11 agenttia, 396 ajoa<br/>kulut eroavat selvästi, taito ei"]
    F["Auditointi · 27.12.2026<br/>neljä aukkoa salaisuushaussa, korjaus LB3:n jälkeen"]
    G["LB3 · 28.12.2026<br/>Pi ja 7 paikallista mallia, 660 ajoa<br/>591/660 ratkaistu, 580 puhtaita"]
    A --> B --> C --> D --> E --> F --> G
```

Yhdessäkään vaiheessa tuotoksia ei ole vapautettu tuotantoon: `runtime_verified=false` ja `release_gate_opened=false`. Luvut ja linkit ovat [esittelyssä](ESITTELY.md#2-mitä-on-mitattu) sekä LB3-raporteissa ([päätösmuistio](LB3-AI-Factory.pdf), [Carbon-esitys](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) ja [Carbon-tarkistus](AI-BOX-LB3-Carbon-Audit.pdf)).

[Alkuperäinen arkkitehtuurikuva](../images/04-ylatason-arkkitehtuuri-fi.svg) ja [P0-vaiheen suunnitelma](../images/05-kerroseristys-ja-eteneminen-fi.svg) kuvaavat aiempia tavoitteita. Niiden vaihemerkinnät ja viivearviot ovat historiallisia.

---

## Taso 2 · Agentti, yhdyskäytävä ja työaseman malli

Agentti näkee vain virtuaalikoneen sisäisen yhdyskäytävän. Koneessa ei ole verkkokorttia, joten isäntä avaa jokaista ajoa varten istunnon, jonka läpi mallipyyntöjen sisältö kulkee työasemalle.

```mermaid
flowchart LR
    subgraph VM["Incus KVM · ei verkkokorttia"]
        subgraph BOX["Agenttikontti · runsc"]
            PI["Koodausagentti · UID 10001"]
            WS["/workspace"]
            PI -->|muokkaa| WS
        end
        ORC["Orkestroija"] -->|tarkistus ennen avainta| PI
        PI <-->|coder ja ajokohtainen avain| GW["Gateway"]
        SC["gVisor seccheck"] -->|valitut tapahtumat| COL["Kerääjä"]
        GW <-->|valmius ennen lähetystä| COL
        GW <-->|yksityinen model.sock| AD["VM:n välittäjä"]
        WS -->|jäädytetty kopio| EX["Vientiportti ja todentaja"]
    end
    subgraph HOST["Työasema"]
        CL["Isännän asiakas"] <-->|POST ja vastaus| LLM["Radiance · paikallinen malli"]
        KEY["Oikea API-avain"] --> CL
    end
    AD <-->|incus exec -T · stdout ja stdin| CL
```

Unix-pistoke on agenttikontin liitosten ulkopuolella. Isännän asiakas valitsee osoitteen ja lisää tunnistautumisen. Sama käyttäjä hallitsee Incusia ja tekee mallikutsut. [Tekninen kuvaus](../architecture.md#host-inference-for-an-offline-pi-run).

---

## Taso 3 · Todistesulku ennen mallikutsua

Sekä JSON- että SSE-pyynnöille tehdään sama valmiustarkistus. Alla on yhden kutsun kulku. Virhehaarat kuvaavat toteutuksen toimintaa. DLP estää vain tunnistamansa salaisuudet, ja [neljä aukkoa](TIETOTURVA-YHTEENVETO.md#41-neljä-aukkoa-salaisuushaussa-m38) on vielä auki.

```mermaid
sequenceDiagram
    autonumber
    participant P as Agentti
    participant G as VM:n Gateway
    participant C as Kerääjä
    participant V as VM:n välittäjä
    participant H as Isännän asiakas
    participant L as Radiance
    P->>G: POST, yksi neljästä rajapinnasta
    G->>G: Tarkista avain, rakenne ja sisältö
    alt DLP estää pyynnön
        G-->>P: 403 dlp_blocked
    else Pyyntö hyväksytään ja budjetti riittää
        G->>G: Varaa budjetti ja tarkista avaimen voimassaolo
        G->>C: /barrier?sync=1
        alt Karanteeni havaittu
            G-->>P: 403 sandbox_contained
        else Valmius jää vahvistamatta
            G-->>P: 503 monitoring_unavailable
        else Kerääjä kuittaa valmiuden
            C-->>G: ready
            G->>V: Avaa Unix-yhteys ja välitä pyyntö
            V->>H: Tehtävä, pyyntötunniste, pituus ja sisältö
            H->>H: Tarkista tunnisteet, sisältö ja rajat
            opt Isännän tarkistukset onnistuvat
                H->>L: POST kiinteään osoitteeseen isännän avaimella
                L-->>H: JSON tai SSE
                H-->>V: Rajatut vastauslohkot
                V-->>G: Vastaus
                G-->>P: JSON tai SSE
            end
        end
    end
    Note over G,H: Ajon lopuksi täsmäytetään lähetetyt kutsut ja tokenit
```

Kerääjä seuraa vastaanottimen jonon etenemistä. Tuottajan mahdollinen viive jää avoimeksi. [Pi:n ensimmäisissä Qwen4-ajoissa](../results/p21-study.md) todistesulun mediaani oli 20 ms ja Gatewayn aika ensimmäiseen tokeniin 240 ms (24 kutsua). Kumpikaan luku ei mittaa karanteenin nopeutta. Pysäytyksen varmentamiseen tarvitaan erillinen toimenpidekuitti.

---

## Taso 4 · Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut

Kaavio kuvaa tuotoksen vientipäätöstä. Mallille lähetettävä sisältö kulkee erikseen tason 3 kautta. Todentaja ajaa vertailutestit omassa kontissaan. Benchmark-tehtävien tuomio annetaan sen ulkopuolella. Omilla testeillä (`--verifier-baseline-tests`) työtilan koodi voi yhä vaikuttaa arviointiin, koska se ajetaan samassa tulkissa.

```mermaid
flowchart TD
    START(["Agentin suoritus päättyy tai aikakatkeaa"]) --> FREEZE["1. Pysäytä kaikki kirjoittajat & jäädytä /workspace lukutilaan"]
    FREEZE --> PACK["2. O_NOFOLLOW + dirfd tar-pakkaus (packager.py)"]
    PACK --> PACK_CHK{"Symlinkkejä, kovia linkkejä,<br/>FIFOja tai kokoylitys?"}

    PACK_CHK -->|"Kyllä"| HOLD_POL["HOLD: policy_violation<br/>(Ei voi hyväksyä käsin → sulje yritys)"]
    PACK_CHK -->|"Ei (Puhdas SHA-256 tar)"| DIFF["3. Muutostarkastus (diff_gate.py)"]

    DIFF --> VERIFY["4. Erillinen Verifier-kontti (--network none)"]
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

Vientiluvan ja budjetin tilat käsitellään erikseen.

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
        reserved --> released: Esimerkiksi todistesulun esto ennen lähetystä (0 tokenia)
        reserved --> settled: Vastaus valmis (veloitetaan todellinen kulutus)
        reserved --> cancelled: Peruttu (tunnettu kulutus tai varaus jää veloitetuksi)
        reserved --> ambiguous: Yhteyskatkos tai kaatunut replika (sweep -> jää veloitetuksi kunnes täsmäytetään)
    }
```
