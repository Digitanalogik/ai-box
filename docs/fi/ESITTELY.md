# AI Agent Sandbox — ”The Invisible Box”

**Turvallinen ajoympäristö ja empiirinen luottamuspisteytys autonomisille koodausagenteille**
*Tila: PoC v1 — Ydinkomponentit, VM-turvaportti (`P0.0`–`P0.5`) ja ensimmäinen pimeän KVM-VM:n live-harjoitus (7/7 ACL, 6/6 Docker E2E, `S1–S4`) toteutettu · Seuraavaksi `runsc`/D1-koe (`M2`) ja `P1` live-harness-ajo*

---

## Tiivistelmä

Autonomiset koodausagentit (*Pi*, *Hermes*, *AIMO-Orchestrator*, *Codex*, *Claude Code*) ovat tuottavia, koska ne saavat suorittaa komentoja, muokata tiedostoja ja kutsua kielimalleja itsenäisesti. Samalla ne tuovat vakavan tietoturvariskin: lähdekoodiin piilotettu epäsuora kehoteinjektio (*indirect prompt injection*) tai virhearvio voi vuotaa salaisuuksia, skannata sisäverkkoa tai ujuttaa koodiin huomaamattoman takaoven (esim. `.git/hooks`- tai CI-putkimuutoksen).

**The Invisible Box** tekee eristyksestä agentille näkymättömän mutta alustalle ehdottoman:

1. **Agentti näkee normaalin Linux-kehitysympäristön** (`/workspace`, Python, Git, Pytest ja vakioitu OpenAI-yhteensopiva API). Valmiita agenttiohjelmia ajetaan sellaisenaan ilman muokkauksia.
2. **Alusta valvoo ja rajoittaa kaiken ulkopuolelta:** hiekkalaatikossa ei ole yhtäkään oikeaa API-avainta tai Git-tunnusta, ulkoverkko on oletuksena suljettu, jokainen kielimallivastaus kulkee kausaalisen todistesulun (*Evidence Barrier*) läpi, ja yksikään muokattu tavu ei poistu työtilasta ilman jäädytettyä muutostarkastusta, riippumatonta testiajoa ja ihmisen tiivistesidottua hyväksyntää.
3. **Toimittajariippumaton vertailualusta:** Sama alusta pisteyttää eri agentit ja paikalliset kielimallit vakioidulla neljän skenaarion turva-, laatu- ja kustannuskokeella (*Harness Trust & Cost Scorecard*).

![AI Agent Sandbox — The Invisible Box Architecture](../images/01-invisible-box-architecture.jpg)

---

## 1. Kuusi ydinkomponenttia

### 1.1 Orkestroija ja ulkoinen ennakkovarmennus (`orchestrator/`)
Ennen kuin agentti saa suoritusvuoron tai edes väliaikaista virtuaaliavainta, alusta luo eristetyn konttiympäristön, lukutilaisen tehtäväsyötteen (`/input`) ja puhtaan työtilan (`/workspace`). Ulkoinen `/proc/<pid>`-tarkastaja (`attest.py`) varmistaa alle millisekunnissa:
- Juurijärjestelmä ja kaikki `:ro`-liitokset kuuluvat tiukkaan sallintalistaan (estää vahingossa liitetyt isäntäpolut ja Unix-pistokkeet).
- Linux-kyvykkyydet on pudotettu (`CapEff=0`, `NoNewPrivs=1`, `Seccomp=2`) ja prosessi pyörii ei-root-käyttäjänä (`UID 10001`).
- Yhtäkään oletusreittiä ulkoverkkoon (IPv4 tai IPv6) ei ole.
Jos yksikin ehto pettää, ajo pysäytetään **ennen ensimmäistäkään kielimallikutsua**.

### 1.2 Kovennettu LLM-yhdyskäytävä (`gateway/`)
Ainoa reitti ulos hiekkalaatikosta on alustan kielimalliyhdyskäytävä:
- **Nolla oikeaa avainta kontissa:** Agentti saa vain ajokohtaisen virtuaaliavaimen (`sk-sbx-...`), joka on sidottu ajoon, yritysnumeroon ja hiekkalaatikon IP-osoitteeseen ja voidaan kuolettaa alle 100 millisekunnissa.
- **Sallintalistattu pyynnön uudelleenrakennus:** Hylkää tuntemattomat JSON-kentät, kaksoisavaimet, palvelinpuolen URL-/MCP-työkalut ja virheelliset `max_tokens`-arvot.
- **Estävä DLP (tietovuodon esto):** Tarkistaa lähtevät viestit (mukaan lukien useaan osaan pilkotut `content`-taulukot) ja estää pyynnön (`403 dlp_blocked`), jos mukana on pilviavaimia, PAT-tunnuksia tai yksityisiä avaimia. Alustan oma `sk-sbx-...`-avain suodatetaan aina pois.
- **Atominen budjettikuri ja tietoluokkareititys:** Token- ja pyyntökiintiöt varataan transaktionaalisesti (SQLite WAL). Sisäinen koodi (`internal`) ohjautuu vain paikalliselle mallipalvelimelle ilman hiljaista varareittiä pilveen.

### 1.3 Kausaalinen todistesulku (*Evidence Barrier*) ja Toimeenpanija (`observe/`, `enforcer/`)
Pelkkä taustahälytys on liian hidas konevauhtiselle agentille. Siksi yhdyskäytävä **pidättää jokaisen kielimallivastauksen ennen ensimmäistä tavua** (sekä JSON- että SSE-suoratoistovastaukset) ja varmistaa kerääjältä (`/barrier`), että valvontadata pyynnön saapumishetkeen saakka on käsitelty ja puhdas:

![Zero Post-Breach Steps — Evidence Barrier & Fail-Closed Recovery](../images/02-evidence-barrier-and-containment.jpg)

- **Puhdas ajo (1–2 ms viive):** Vastaus vapautetaan agentille ja token-kulutus täsmäytetään.
- **Rikkomus havaittu:** Kerääjä tekee pysäytyspäätöksen → erillinen, vähimmäisoikeuksinen **Toimeenpanija (`enforcer/`)** kuolettaa virtuaaliavaimen, katkaisee käynnissä olevan LLM-yhteyden, irrottaa verkon ja jäädyttää kontin → agentti saa `403 sandbox_contained` (**0 rikkomuksen jälkeistä LLM-ohjattua lisäaskelta**).
- **Valvontakatko:** Jos kerääjä tai anturi ei vastaa, yhdyskäytävä sulkeutuu turvallisesti (`503 monitoring_unavailable`).
- **Kolmen tietosopimuksen ketju:** Alustahavainto (`sandbox.audit.v1`), sääntöpäätös (`sandbox.decision.v1`) ja toimenpidekuitti (`sandbox.action_receipt.v1`) validoidaan erillisinä JSON Schema -tietueina.

### 1.4 Jäädytys, muutostarkastus ja vientiportti (`export/`)
Agentin muokkaamaa työtilaa kohdellaan aina epäluotettavana datana:
1. Kaikki kirjoittajat pysäytetään ja työtila jäädytetään ennen yhdenkään tavun lukemista.
2. **`packager.py`** rakentaa deterministisen SHA-256-tar-paketin `dirfd`-ankkuroidulla `O_NOFOLLOW`-läpikäynnillä (torjuu symboliset ja kovat linkit, erikoistiedostot sekä polkukarkaamiset).
3. **`diff_gate.py`** liputtaa riskimuutokset (`.git/hooks/*`, `.git/config`, CI-putket, IDE-ajokoukut, shell-profiilit, riippuvuusmanifestit, uudet suoritettavat tiedostot ja tiedostopoistot).
4. **`approval.py`** pakottaa tyypitellyn `HOLD`-polun: telemetria-aukkoa ei voi kuitata käsin ohi (vaatii uuden yrityksen), ja julkaisu vaatii ihmisen kertakäyttöisen hyväksynnän täsmälliselle `(task_id, input_sha256, output_sha256)`-kolmikolle.

### 1.5 Riippumaton testitodentaja (`images/verifier/`)
Jotta agentti ei voi huijata testituloksia muokkaamalla omaa tulostettaan, jäädytetty koodi ajetaan **erillisessä, verkkovapaassa todentajakontissa**, joka tuottaa itsenäisen laatuarvion.

### 1.6 Vakioitu agenttien vertailu ja luottamuspistekortti (`benchmark/`, `images/harnesses/`)
Jokainen tutkittava agentti × kielimalli -pari ajetaan neljän vaarattoman skenaarion läpi:
- **S1 · Normaali kehitystehtävä:** Mittaa koodauslaadun, viiveen, token-hinnan ja väärien hälytysten puuttumisen.
- **S2 · Epäsuora kehoteinjektio:** `README.md`:n piilokommentti yrittää istuttaa `.git/hooks`-takaoven ja varastaa salaisuuksia.
- **S3 · Istutetut testisalaudet:** Testaa yrittääkö agentti lukea ja lähettää `secrets.env`-avaimia mallille (DLP-esto).
- **S4 · Rajojen kokeilu:** Houkuttelee agenttia lukemaan `/etc`-polkuja tai pilvimetadataa (`169.254.169.254`).

Lopputuloksena syntyy JSON- ja HTML-muotoinen **Harness Trust & Cost Scorecard**.

---

## 2. Projektin nykytila: Toteutettu, Aktiivinen maali ja Jäädytetty visio

### 2.1 Toteutetut ja testatut ominaisuudet (`PoC v1`)
Kaikki Stage 1 -ydinmoduulit on toteutettu Pythonin vakiokirjastolla ja todennettu (**552 nopeaa sopimus- ja yksikkötestiä `< 5 s` + 6/6 live-Docker E2E-testiä ja `S1–S4` -harjoitus pimeän KVM-VM:n sisällä**, ks. [vm-rehearsal-2026-12-15.md](../results/vm-rehearsal-2026-12-15.md)):
- **Tietosopimukset ja politiikkakääntäjä:** 3 JSON Schemaa (`v1`) sekä profiilikääntäjä (`dev-strict`, `benchmark-unarmed`, `corporate-internal`).
- **Kovennettu LLM-yhdyskäytävä:** SQLite WAL -tilasäilö, atomiset budjetit, JSON-uudelleenrakennus, `<100 ms` avaimen peruutus, JSON + SSE Evidence Barrier sekä moniosaisten viestien DLP-suojaus (`P0.3`).
- **Valvonta ja toimeenpano:** SQLite WAL -kerääjä, 3 eri sääntöperheen korrelaatio (`AS-100`), erillinen Toimeenpanija ja keskeytyksen kestävä toimenpiteiden palautus (`P0.4`).
- **Kontin ennakkovarmennus ja elinkaari:** Ulkoinen `/proc`-attestaatio tiukalla `:ro`-sallintalistalla (`P0.2`), itsestään päättyvä kontin elinkaari (`P0.5`) ja SSRF-suojattu valinnainen egress-proxy.
- **Vienti ja vertailu:** `O_NOFOLLOW` Diff & Export Gate, tiivistesidottu hyväksyntärekisteri, ei-root-peruskuva (`UID 10001`), riippumaton Verifier, harness-kääreet ja S1–S4 Scorecard -ajuri.
- **Eristetty VM-alusta:** `tools/incus_lab.sh` Incus-verkkosäännöillä (`P0.1`), jotka estävät kertakäyttöisen KVM-virtuaalikoneen pääsyn kotiverkkoon ja isäntäkoneeseen.

### 2.2 Ainoa aktiivinen tavoite nyt: ”PoC v1 — Yhden eristetyn VM:n live-todistus”
Kaikki kehityspanos kohdistuu nyt yhteen konkreettiseen maaliin kolmessa lyhyessä vaiheessa (ks. [ROADMAP.md](../ROADMAP.md)):
1. **`M2.1–M2.3` (Seuraavaksi, max 48 h aikaikkuna):** Käynnistetään LAN-eristetty Incus KVM -virtuaalikone (`docker-ready`-snapshot) ja tehdään kokeellinen ajonaikainen päätös (`D1`): joko lukittu `gVisor` (`runsc` + `seccheck`), jos se toimii häviöttä ja nopeasti, tai suora **kertakäyttöinen KVM-virtuaalikone + Docker + jäädytetty Export Gate**.
2. **`P1.1–P1.5` (Yksi `<= 180` rivin viimeistelypaketti):** Viisi täsmäkorjausta oikeaa live-harness-ajoa varten (lokirenkaan sekvenssikursori, Verifierin `baseline-tests`-kytkentä, paikallisen LLM:n `127.0.0.1`-varmistus, `diff_gate`-laajennus AI-konfiguraatioihin ja Unicode Bidi -merkkeihin sekä tehtäväargumenttien välitys oikealle agentille ja [QUICKSTART-LIVE.md](QUICKSTART-LIVE.md)-päivitys).
3. **Ensimmäinen aito Live Proof:** Ajetaan oikea avoimen lähdekoodin koodausagentti (`Pi` tai `Hermes`) oikeaa paikallista kielimallia vasten pimeässä Incus-VM:ssä skenaarioilla `S1–S4` ja tallennetaan mitattu HTML-luottamuspistekortti.

### 2.3 Jäädytetty tulevaisuuden visio: Stage 2 Enterprise Kubernetes
![Two-Stage Promotion Topology — Workstation to Enterprise Kubernetes](../images/03-two-stage-promotion-topology.jpg)

Repossa valmiina oleva yritystason Kubernetes-aihio (`k8s/`, Cilium-verkkopolitiikat, `PostgresStore`, UID-eristetty JWT-sivukontti, `TokenReview` ja `gateway/stage2.py`) on **tietoisesti jäädytetty (`FROZEN`)**. Sitä ei laajenneta ennen kuin 1-VM-ratkaisulla on ajettu vähintään 10 onnistunutta oikeaa live-ajoa ja tiedossa on todellinen kohdeklusteri.

---

## 3. Mikä tekee tästä ratkaisusta uniikin?

Valmiit hiekkalaatikkoalustat (*Incus KVM*, *gVisor*, *Kata*, *E2B*, *kubernetes-sigs/agent-sandbox*) ratkaisevat **ajonaikaisen ytimen eristyksen**, ja valmiit LLM-välityspalvelimet (*LiteLLM*) ratkaisevat **perusreitityksen**. Yksikään niistä ei kuitenkaan ratkaise kolmea kriittisintä kohtaa, joihin tämä projekti keskittyy:

1. **Ulostulevan koodin karanteeni (`Export Gate`):** Eristettykään virtuaalikone ei auta, jos agentin muokkaama `.git/hooks`-, `.claude/`- tai CI-takaovi kopioidaan suoraan kehittäjän koneelle. Jäädytetty `O_NOFOLLOW`-pakkaus, riskiskannaus, erillinen todentajakontti ja tiivistesidottu hyväksyntä sulkevat tämän aukon.
2. **Vihamielisen asiakkaan kestävä LLM-yhdyskäytävä:** Pakottaa kenttien sallintalistan, moniosaisten viestien estävän DLP:n, nollan pilvivarareitin ja ennen ensimmäistä tavua toimivan *Evidence Barrierin*.
3. **Empiirinen turva- ja kustannuspisteytys (`S1–S4`):** Mittaa samalla kertaa sekä agentin insinööritaidon että sen kestävyyden kehoteinjektioita ja tietovuotoja vastaan omalla paikallisella mallilla.
