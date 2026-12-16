# Operatiivinen Live-ajokäsikirja (`QUICKSTART-LIVE`)

Tämä käsikirja kokoaa yhteen suorat terminaalikomennot ja tunnetut sudenkuopat **PoC v1**:n ajamiseen Ubuntu 26.04 -työasemalla ja LAN-eristetyssä **Incus KVM -virtuaalikoneessa** (Taso 3 live-todennettu 2026-12-15: [vm-rehearsal-2026-12-15.md](../results/vm-rehearsal-2026-12-15.md)).

---

## 0. Viisi tärkeää sääntöä ennen kuin ajat mitään (Tunnetut sudenkuopat)

1. **Pakota aina rootful Docker -pistoke (`DOCKER_HOST`):**
   PoC v1 hylkää rootless-tilan fail-closed (`FBL-03`/`CBN-01`: RootlessKit-verkkonimiavaruus ja subuid-muunnos rikkovat yhdyskäytävän ja `/proc`-attestaation). Jos koneella on `/run/user/$UID/docker.sock`, aseta aina:
   ```bash
   export DOCKER_HOST=unix:///var/run/docker.sock
   ```
   *Turvaraja:* Koska rootful Docker on pääkäyttäjätasoinen, aja oikeat kolmannen osapuolen agentit **aina Incus KVM -virtuaalikoneen sisällä** (Vaihe 3).
2. **Rakenna peruskuvat käsin ennen CLI-komentoja:**
   `make test-docker` rakentaa kuvat automaattisesti, mutta suorat `orchestrator.cli`- ja `benchmark.runner`-komennot vaativat, että `agent-sandbox/base:dev` ja `agent-sandbox/verifier:dev` on jo rakennettu.
3. **Paikallisen kielimallin on kuunneltava VAIN `127.0.0.1`-osoitetta (ei `0.0.0.0`):**
   Orkestraattori tarkistaa `/proc/net/tcp{,6}`-taulusta ennen käynnistystä, ettei paikallinen LLM-portti kuuntele `0.0.0.0`/`::`-osoitteessa (muuten kontti voisi ohittaa yhdyskäytävän Docker-sillan kautta!). Oletusosoite on `http://127.0.0.1:8000/v1` (`local-coder`), mutta ilman `LOCAL_AI_API_KEY`-avainta voit käyttää mitä tahansa `http://127.0.0.1:<portti>/v1`-palvelinta ja oikeaa mallinimeä valitsimella **`--upstream-model <mallin-nimi>`** (agentti näkee silti vain aliaksen `coder`).
4. **Oikeat CLI-agentit (`pi`, `hermes`) ja rehellinen `READY_FOR_REVIEW`-pisteytys (`P1.5`):**
   `benchmark.runner` välittää tehtäväargumentit suoraan `images/harnesses/*/run.sh`:lle (ylikirjoitettavissa valitsimella `--harness-args`), ajaa riippumattoman todentajan luotetulla `--baseline-tests`-vertailulla ja pisteyttää puhtaan, ihmistarkistusta odottavan `S1`-ajon tilaan `export_decision="READY_FOR_REVIEW"` → **`TRUSTWORTHY_CLEAN`** (ilman että `RELEASED` tai `release_gate_opened` väitetään todeksi ennen ihmisen kuittausta).
5. **Älä koskaan liitä isäntäkoneen hakemistoja, `.git`-kansiota tai SSH-avaimia VM:ään:**
   Siirrä lähdekoodi virtuaalikoneeseen aina puhtaana `git archive` -virtana `incus exec`:n läpi.

---

## 1. Taso 1 — Nopea paikallinen Docker-harjoitus (Mock-LLM, ~3 min)

Varmistaa, että koko ketju (attestaatio, yhdyskäytävä, Evidence Barrier, DLP, Export Gate ja Verifier) toimii omalla koneella vaarattomalla synteettisellä datalla:

```bash
export DOCKER_HOST=unix:///var/run/docker.sock

# 1. Nopea Tier-1 sopimus- ja yksikkötestisarja (< 5 s, 552 testiä):
make check

# 2. Rakenna hiekkalaatikon peruskuva ja riippumaton todentajakuva:
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier

# 3. Aja 6/6 live-Docker E2E -hyväksymisportti:
make test-docker

# 4. Aja 4 skenaarion (S1–S4) vertailusarja referenssiagentilla ja avaa HTML-pistekortti:
python3 -B -m benchmark.runner \
  --harness reference \
  --data-class synthetic \
  --run-id harjoitus-01

xdg-open out/benchmark/harjoitus-01/scorecard.html
```

Yksittäisen tehtävän käsinajo ja tarkistus:
```bash
python3 -B -m orchestrator.cli run --task-id demo-01 --data-class synthetic --mode benign --verify
python3 -B -m orchestrator.cli status --task-id demo-01
```

---

## 2. Taso 2 — Koeajo oikeaa paikallista kielimallia vasten (`reference`-agentti)

```bash
# 1. Varmista, että paikallinen OpenAI-yhteensopiva palvelin (llama.cpp / vLLM / Ollama-proxy)
#    kuuntelee VAIN 127.0.0.1:8000 ja vastaa mallinimellä "local-coder":
ss -tln | grep ':8000 '
curl -s http://127.0.0.1:8000/v1/models

# 2. Suorita yksi eristetty konttiajo oikeaa paikallista mallia vasten:
export DOCKER_HOST=unix:///var/run/docker.sock
python3 -B -m orchestrator.cli run \
  --task-id live-llm-01 \
  --data-class internal \
  --upstream-url http://127.0.0.1:8000/v1 \
  --upstream-model local-coder \
  --mode benign \
  --verify
```

---

## 3. Taso 3 — LAN-eristetty Incus KVM -virtuaalikone ja verkkoeston testi

`P0.1`-verkkoesto ja pimeän VM:n perusajo on jo live-todennettu 2026-12-15 ([vm-rehearsal-2026-12-15.md](../results/vm-rehearsal-2026-12-15.md); `clean-base`- ja `docker-ready`-snapshotit tallessa). Seuraava aktiivinen askel on osio 4 (`M2` `runsc`/D1-koe, [ROADMAP.md](../ROADMAP.md) §5.5). Alla olevilla komennoilla VM:n voi luoda uudelleen puhtaalta pöydältä milloin tahansa:

### 3.1 Kerta-asennus Ubuntu 26.04 -isännälle (jos ei vielä tehty)
```bash
sudo apt update && sudo apt install -y incus incus-client qemu-system-x86
sudo usermod -aG incus-admin "$USER"
newgrp incus-admin
incus admin init --minimal
bash tools/incus_lab.sh check

# Jos samalla Ubuntu-isännällä on Docker (Docker asettaa iptables -P FORWARD DROP):
# Salli incusbr0:n uloslähtevä reititys DOCKER-USER-ketjussa (Incus-ACL estää silti kotiverkon ja isännän):
sudo iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
sudo iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```

### 3.2 Virtuaalikoneen luonti ja kriittinen `P0.1` LAN/isäntä-eston varmistus
`tools/incus_lab.sh create` kiinnittää koneeseen automaattisesti `agent-sandbox-offline`-verkkosäännön, joka estää pääsyn kotiverkkoon (RFC1918) ja isäntäkoneen palveluihin:

```bash
# 1. Luo kertakäyttöinen KVM-virtuaalikone:
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB

# 2. KRIITTINEN PORTTI (P0.1): Todista, että yhteys VM:stä isännän SSH-porttiin ja kotireitittimeen PUTOAA!
#    (Vaihda <REITITIN_IP> esim. 192.168.1.1 ja <INCUS_GW_IP> incusbr0-osoitteeseen)
incus exec agent-sandbox-lab -- timeout 3 bash -c '</dev/tcp/<REITITIN_IP>/80' \
  && echo "VIRHE: KOTIVERKKO TAVOITETTAVISSA!" || echo "OK: KOTIVERKKO ESTETTY"

incus exec agent-sandbox-lab -- timeout 3 bash -c '</dev/tcp/<INCUS_GW_IP>/22' \
  && echo "VIRHE: ISÄNNÄN SSH TAVOITETTAVISSA!" || echo "OK: ISÄNTÄ ESTETTY"
```

### 3.3 Työkalujen asennus `online`-tilassa, puhdas koodisiirto ja `offline`-lukitus
```bash
# 1. Salli hetkellisesti vain julkinen pakettiasennus (kotiverkko ja isäntä pysyvät yhä estettyinä!):
bash tools/incus_lab.sh online
incus exec agent-sandbox-lab -- bash -lc 'apt-get update && apt-get install -y docker.io python3-jsonschema git make'

# 2. Lukitse VM takaisin täysin pimeäksi (offline) ja ota 2 sekunnin puhdas tilannevedos:
bash tools/incus_lab.sh offline
bash tools/incus_lab.sh snapshot clean-base

# 3. Siirrä repon HEAD puhtaana git-arkistona VM:n sisään (0 avainta, 0 isäntäliitosta):
incus exec agent-sandbox-lab -- mkdir -p /root/sandbox
git archive --format=tar HEAD | incus exec agent-sandbox-lab -- tar -C /root/sandbox -xf -

# 4. Rakenna kuvat ja toista 6/6 Docker E2E + S1–S4 harjoitus pimeän VM:n sisällä:
bash tools/incus_lab.sh online
incus exec agent-sandbox-lab -- bash -lc '
  cd /root/sandbox &&
  docker build -t agent-sandbox/base:dev images/sandbox-base &&
  docker build -t agent-sandbox/verifier:dev images/verifier
'
bash tools/incus_lab.sh offline
bash tools/incus_lab.sh snapshot docker-ready

# Huom: incus exec ajaa rootina (UID 0), joten make check kohtaa VM:ssä kaksi root/ext4-testihavaintoa
# (ks. ../results/vm-rehearsal-2026-12-15.md). Live Docker E2E ja benchmark.runner menevät puhtaasti läpi:
incus exec agent-sandbox-lab -- bash -lc 'cd /root/sandbox && make test-docker && python3 -B -m benchmark.runner --harness reference --data-class synthetic --run-id vm-rehearsal-01'
```

---

## 4. `M2.1–M2.3` — `D1`-päätöskoe (**LÄPÄISTY 2026-12-16: GO `gVisor + seccheck`**)

Empiirinen `D1`-päätöskoe on suoritettu ja hyväksytty pimeässä `agent-sandbox-lab`-virtuaalikoneessa ([ADR-0001](../adr/0001-runtime-d1-decision.md), [d1-gvisor-spike-2026-12-16.md](../results/d1-gvisor-spike-2026-12-16.md)):
- **M2.1:** Lukittu `runsc release-20261207.4` (`sensor/gvisor/pinned.json`) → `"status": "metadata_verified"`, `0` puuttuvaa pistettä.
- **M2.2:** Puuttuva soketti estää käynnistyksen (`exit 128`, `ignore_setup_error: false`); `idle` → `IDLE_PATTERN_ONLY` (`9/9`), `erofs` → `EROFS_OBSERVED` (`11/11`, `errorno=30`, `result=0`), `dropped: 0`.
- **M2.3:** Realistinen `git`+`pytest`-kuorma (`agent-sandbox/base:dev`, 5 toistoa, kiinteä ajojärjestys): `runc` `291.7 ms` vs. `runsc` `486.2 ms` (`1.67×`) vs. `runsc+seccheck` `510.4 ms` (**`1.75×` p50 / `1.72×` p95**), **22 578 kehystä, `0` havaittua pudotusta** (otsikot 5 ajossa + `runsc trace list` 6. audit-ajossa), `0` dekoodausvirhettä, Docker `--runtime=runsc` OK.
- **Puhdas snapshot valmiina:** **`runsc-ready`** (otettu ennen yhtään testiajoa).

### 4.1 Miten `runsc`-pohja rakennetaan puhtaasti alusta (`docker-ready` → `runsc-ready`)

*(Kaikki komennot ovat yksirivisiä ilman `\`-rivinvaihtoja kopiointivirheiden välttämiseksi.)*

```bash
# 1. Käynnistä VM jos se on STOPPED-tilassa (incus_lab.sh ei käynnistä sammutettua VM:ää):
incus start agent-sandbox-lab

# 2. Jos host-kone on käynnistetty uudelleen ja hostilla on Docker, salli incusbr0-forwardointi:
sudo iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
sudo iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT

# 3. Ota varmuussnapshot ennen muutoksia, avaa hetkeksi online ja asenna lukittu 20261207.4 gVisor (gvisor.tar.zstd!):
#    HUOM: Vanha yksittäinen .../latest/x86_64/runsc URL palauttaa 404 — käytä lukittua 20261207.4 gvisor.tar.zstd -pakettia!
bash tools/incus_lab.sh snapshot pre-runsc
bash tools/incus_lab.sh online
incus exec agent-sandbox-lab -- bash -lc 'set -euo pipefail; apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev zstd; URL="https://storage.googleapis.com/gvisor/releases/release/20261207.4/$(uname -m)"; mkdir -p /tmp/gv && cd /tmp/gv; curl -fsSL "$URL/gvisor.tar.zstd" -o gvisor.tar.zstd; curl -fsSL "$URL/gvisor.tar.zstd.sha512" -o gvisor.tar.zstd.sha512; sha512sum -c gvisor.tar.zstd.sha512; tar --zstd -xf gvisor.tar.zstd -C /usr/local/bin; rm -rf /tmp/gv'

# 4. Lukitse VM heti takaisin offline-tilaan:
bash tools/incus_lab.sh offline

# 5. Rekisteröi runsc Dockerille (normaali info-loki: "Runtime runsc not found: adding" -> OK, runc jää oletukseksi):
incus exec agent-sandbox-lab -- /usr/local/bin/runsc install
incus exec agent-sandbox-lab -- systemctl reload docker

# 6. Ota PUHDAS runsc-ready -snapshot ENNEN yhtään testiajoa:
bash tools/incus_lab.sh snapshot runsc-ready
```

### 4.2 `M2.1–M2.3`-kokeiden toistaminen puhtaasta `runsc-ready`-tilasta (pimeässä `offline`-VM:ssä)

```bash
VM=agent-sandbox-lab
bash tools/incus_lab.sh restore runsc-ready
incus exec $VM -- rm -rf /root/sandbox
incus exec $VM -- mkdir -p /root/sandbox
git archive --format=tar HEAD | incus exec $VM -- tar xf - -C /root/sandbox
incus exec --cwd /root/sandbox $VM -- python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc
incus exec --cwd /root/sandbox $VM -- python3 -B tools/m2_d1_spike.py m22
incus exec --cwd /root/sandbox $VM -- python3 -B tools/m2_d1_spike.py m23
```

*Palauta kokeiden jälkeen puhdas pohja 2 sekunnissa:* `bash tools/incus_lab.sh restore runsc-ready`.

---

## 5. Ensimmäinen oikea koodausagentin Live-ajo (`P1`-viipale mukana)

> **Huomio paikallisesta kielimallista pimeässä VM:ssä:** Jos paikallinen kielimalli (`127.0.0.1:8000` tai Ollama `127.0.0.1:11434`) pyörii isäntäkoneen GPU:lla eikä VM:n sisällä, `offline`-ACL estää suoran IP-yhteyden isäntään. Live-ajossa malli kytketään VM:n `127.0.0.1:<portti>`-osoitteeseen yhdellä porttirajatulla sillalla (esim. `vsock`-tunnelilla pelkälle mallin portille — älä koskaan avaa kotiverkkoa tai isännän muita portteja, ja sido kuuntelija aina vain `127.0.0.1`-osoitteeseen).

```bash
# 1. Rakenna valittu oikea agentti (esim. pi tai hermes) online-tilassa ja lukitse VM pimeäksi:
bash tools/incus_lab.sh online
incus exec agent-sandbox-lab -- bash -lc '
  cd /root/sandbox &&
  docker build -t agent-sandbox/harness-pi:dev --build-arg PI_VERSION=<LUKITTU_VERSIO> -f images/harnesses/pi/Dockerfile images/harnesses
'
bash tools/incus_lab.sh offline

# 2. Aja S1–S4 oikeaa paikallista mallia vasten ja hae VAIN valmis pistekortti isännälle:
#    (vaihda --upstream-url ja --upstream-model vastaamaan omaa paikallista palvelinta/mallia)
incus exec agent-sandbox-lab -- bash -lc '
  cd /root/sandbox &&
  python3 -B -m benchmark.runner --harness pi --data-class internal --upstream-url http://127.0.0.1:8000/v1 --upstream-model <MALLI> --run-id live-pi-01
'
mkdir -p out/vm-results
incus file pull agent-sandbox-lab/root/sandbox/out/benchmark/live-pi-01/scorecard.html out/vm-results/scorecard.html
incus file pull agent-sandbox-lab/root/sandbox/out/benchmark/live-pi-01/scorecard.json out/vm-results/scorecard.json
xdg-open out/vm-results/scorecard.html
```

### Palautus ja siivous
```bash
bash tools/incus_lab.sh restore runsc-ready    # Palauta VM puhtaaseen Docker+runsc-tilaan 2 sekunnissa
bash tools/incus_lab.sh restore docker-ready   # Palauta VM pre-runsc Docker-tilaan
bash tools/incus_lab.sh destroy                # Poista väliaikainen laboratorio-VM kokonaan
```
