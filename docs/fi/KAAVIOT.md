# Visuaaliset arkkitehtuuri- ja prosessimallit (Eri abstraktiotasot)

Tämä dokumentti mallintaa *AI Agent Sandbox ("The Invisible Box")* -järjestelmän viidellä toisiaan täydentävällä abstraktiotasolla:
1. **Taso 1 — Kokeiden eteneminen ja näytön rajat** (Aikajana)
2. **Taso 2 — Pi, Gateway ja isännän Qwen4** (Luottamusrajat)
3. **Taso 3 — Todistesulku (*Evidence Barrier*) ennen mallikutsua** (Sekvenssikaavio)
4. **Taso 4 — Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut** (Prosessikaavio)
5. **Taso 5 — Ajon, budjetin ja julkaisuluvan tilakone** (Tilakaavio)

---

## Taso 1 · Kokeiden eteneminen ja näytön rajat

```mermaid
flowchart TD
    A["P0 · Incus KVM ja referenssiagentti<br/>7/7 verkon tarkistusta ja 6/6 Docker-testiä"]
    B["M2 · erillinen gVisor-koe<br/>runsc ja seccheck valittiin jatkoon"]
    C["P1 ja Step 4 · Pi ja VM:n Qwen3<br/>runc · S1–S3 läpi kahdesti, S4 pidossa"]
    D["P2.1 · Pi ja työaseman Qwen4<br/>runsc ja seccheck · neljä S1–S4-sarjaa läpi"]
    E["Tuotokset odottavat ihmisen hyväksyntää"]
    A --> B --> C --> D --> E
```

[Alkuperäinen arkkitehtuurikuva](../images/04-ylatason-arkkitehtuuri-fi.svg) ja [P0-vaiheen suunnitelma](../images/05-kerroseristys-ja-eteneminen-fi.svg) kuvaavat aiempia tavoitteita. Niiden vaihemerkinnät ja viivearviot ovat historiallisia. Katso [P2.1:n mittausraportti](../results/p21-study.md) ja toteutunut yhteys alla.

---

## Taso 2 · Pi, Gateway ja isännän Qwen4

P2.1-kokeessa Pi käytti vain VM:n sisäisen Docker-verkon yhdyskäytävää. Isäntä käynnisti välitysistunnon. Mallipyynnön sisältö kulki isännälle, vaikka VM:n ulkoinen verkkoliitäntä oli alhaalla.

```mermaid
flowchart LR
    subgraph VM["Incus KVM · ulkoinen verkkoliitäntä alhaalla"]
        subgraph BOX["Agenttikontti · runsc"]
            PI["Pi · UID 10001"]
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
        CL["Isännän asiakas"] <-->|POST ja vastaus| LLM["Radiance · qwen4"]
        KEY["Oikea API-avain"] --> CL
    end
    AD <-->|incus exec -T · stdout ja stdin| CL
```

Unix-pistoke on agenttikontin liitosten ulkopuolella. Isännän asiakas valitsee osoitteen ja lisää tunnistautumisen. Kokeessa sama käyttäjä hallitsi Incusia ja teki mallikutsut. [Tekninen kuvaus ja jatkosuunnitelma](../architecture.md#host-inference-for-an-offline-pi-run).

---

## Taso 3 · Todistesulku ennen mallikutsua

Sekä JSON- että SSE-pyynnöille tehdään sama valmiustarkistus. Alla on yhden kutsun kulku. Kaavion virhehaarat kuvaavat toteutuksen toimintaa. Pi:n Qwen4-ajoissa ei kirjattu sääntöestoja.

```mermaid
sequenceDiagram
    autonumber
    participant P as Pi
    participant G as VM:n Gateway
    participant C as Kerääjä
    participant V as VM:n välittäjä
    participant H as Isännän asiakas
    participant L as Radiance
    P->>G: POST /v1/chat/completions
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

Kerääjä seuraa vastaanottimen jonon etenemistä. Tuottajan mahdollinen viive jää avoimeksi. [Viimeisessä S1–S4-sarjassa](../results/p21-study.md) todistesulun mediaani oli 20 ms ja Gatewayn aika ensimmäiseen tokeniin 240 ms (24 kutsua). Kumpikaan luku ei mittaa karanteenin nopeutta. Pysäytyksen varmentamiseen tarvitaan erillinen toimenpidekuitti.

---

## Taso 4 · Ulostulevan koodin karanteeni (*Export Gate*) ja tyypitellyt `HOLD`-polut

Kaavio kuvaa tuotoksen vientipäätöstä. Mallille lähetettävä sisältö kulkee erikseen tason 3 kautta. Todentaja ajaa vertailutestit omassa kontissaan. Arviointiin voi yhä vaikuttaa samassa tulkissa suoritettava työtilan Python-koodi (P2.7).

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

Vientiluvan ja budjetin tilat käsitellään erikseen. Qwen4-kokeessa kaikki vientiluvat jäivät tilaan `PENDING`.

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
