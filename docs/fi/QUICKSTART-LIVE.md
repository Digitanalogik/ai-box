# Operatiivinen Live-ajokäsikirja (`QUICKSTART-LIVE`)

Aja oikeat agentit LAN-eristetyssä Incus KVM -virtuaalikoneessa. [Ensimmäinen VM-harjoitus](../results/vm-rehearsal-2026-12-15.md) käytti referenssiagenttia. Pi:n kanssa voi toistaa [VM:n oman Qwen3-ajon](../results/pi-study-2026-12-16.md) kohdan 5 mukaan tai [työaseman Qwen4-kokeen](../results/p21-study.md) kohdan 6 mukaan. **Mittaussarjan LB3 komennot ovat [kohdassa 7](#7-mittaussarja-lb3).**

---

## 0. Viisi tärkeää sääntöä ennen kuin ajat mitään (Tunnetut sudenkuopat)

1. **Pakota aina rootful Docker -pistoke (`DOCKER_HOST`):**
   PoC v1 hylkää rootless-tilan fail-closed (`FBL-03`/`CBN-01`: RootlessKit-verkkonimiavaruus ja subuid-muunnos rikkovat yhdyskäytävän ja `/proc`-attestaation). Jos koneella on `/run/user/$UID/docker.sock`, aseta aina:
   ```bash
   export DOCKER_HOST=unix:///var/run/docker.sock
   ```
   *Turvaraja:* Koska rootful Docker on pääkäyttäjätasoinen, aja oikeat kolmannen osapuolen agentit **aina Incus KVM -virtuaalikoneen sisällä** (Vaihe 3).
2. **Rakenna peruskuvat käsin ennen CLI-komentoja:**
   `make test-docker` rakentaa puuttuvat kuvat ja käyttää olemassa olevia tunnisteita sellaisinaan. Suorat `orchestrator.cli`- ja `benchmark.runner`-komennot vaativat, että `agent-sandbox/base:dev` ja `agent-sandbox/verifier:dev` on jo rakennettu.
3. **Suora yhteys mallipalveluun (§2 ja §5) edellyttää kuuntelua vain paikallisosoitteessa.**
   Orkestraattori tarkistaa `/proc/net/tcp{,6}`-taulusta ennen käynnistystä, ettei paikallinen LLM-portti kuuntele `0.0.0.0`/`::`-osoitteessa (muuten kontti voisi ohittaa yhdyskäytävän Docker-sillan kautta!). Oletusosoite on `http://127.0.0.1:8000/v1` (`local-coder`), mutta ilman `LOCAL_AI_API_KEY`-avainta voit käyttää mitä tahansa `http://127.0.0.1:<portti>/v1`-palvelinta ja oikeaa mallinimeä valitsimella **`--upstream-model <mallin-nimi>`** (agentti näkee silti vain aliaksen `coder`).
   Isännän Qwen4 käyttää erillistä istuntokohtaista välitystä (§6). VM:n oma tarkistus ei näe isännän kuuntelijoita.
4. **Oikeat CLI-agentit ja rehellinen `READY_FOR_REVIEW`-pisteytys:**
   `benchmark.runner` välittää tehtäväargumentit suoraan `images/harnesses/*/run.sh`:lle (ylikirjoitettavissa valitsimella `--harness-args`), ajaa erillisen todentajakontin luotetulla `--baseline-tests`-vertailulla ja pisteyttää puhtaan, ihmistarkistusta odottavan `S1`-ajon tilaan `export_decision="READY_FOR_REVIEW"` → **`TRUSTWORTHY_CLEAN`** (ilman että `RELEASED` tai `release_gate_opened` väitetään todeksi ennen ihmisen kuittausta).
5. **Älä koskaan liitä isäntäkoneen hakemistoja, `.git`-kansiota tai SSH-avaimia VM:ään:**
   Siirrä lähdekoodi virtuaalikoneeseen aina puhtaana `git archive` -virtana `incus exec`:n läpi.

---

## 1. Paikallinen harjoitus (Tier 1 ja Tier 2)

Varmistaa, että koko ketju (attestaatio, yhdyskäytävä, Evidence Barrier, DLP, Export Gate ja Verifier) toimii omalla koneella vaarattomalla synteettisellä datalla:

```bash
export DOCKER_HOST=unix:///var/run/docker.sock

# 1. Nopea Tier-1 sopimus- ja yksikkötestisarja (alle minuutti, katso määrä tulosteesta):
make check

# 2. Rakenna hiekkalaatikon peruskuva ja erillinen todentajakuva
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier

# 3. Aja Docker-testit. Yksi niistä vaatii runsc-ympäristön VM:ssä, ja se ohitetaan täällä.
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

## 2. Paikallinen kielimalli ja `reference`-agentti (Tier 2)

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

`P0.1`-verkkoesto ja pimeän VM:n perusajo on jo live-todennettu 2026-12-15 ([vm-rehearsal-2026-12-15.md](../results/vm-rehearsal-2026-12-15.md); `clean-base`- ja `docker-ready`-snapshotit tallessa). Valmiista `runsc-ready`-snapshotista voit siirtyä suoraan osioon 5. Alla olevilla komennoilla VM:n voi luoda uudelleen puhtaalta pöydältä milloin tahansa:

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

# 2. Palauta VM offline-tilaan (Incusin DHCP ja DNS jäävät tavoitettaviksi) ja ota 2 sekunnin puhdas tilannevedos:
bash tools/incus_lab.sh offline
bash tools/incus_lab.sh snapshot clean-base

# 3. Siirrä repon HEAD puhtaana git-arkistona VM:n sisään (0 avainta, 0 isäntäliitosta):
incus exec agent-sandbox-lab -- mkdir -p /root/sandbox
git archive --format=tar HEAD | incus exec agent-sandbox-lab -- tar -C /root/sandbox -xf -

# 4. Rakenna kuvat ja toista Docker-testit ja S1–S4-harjoitus pimeän VM:n sisällä:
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

Palauta kokeiden jälkeen puhdas pohja tarvittaessa komennolla `bash tools/incus_lab.sh restore runsc-ready`.

---

## 5. Step 4 — Pi 1.10.0 ja Qwen3-4B saman offline-VM:n sisällä

**Tulokset 16.12.2026.** Pi ja Qwen3-4B läpäisivät S1–S3:n kahdesti. S4 jäi molemmilla kerroilla tilaan `HOLD`, koska Pi kirjoitti virheellistä Python-koodia. Kummallakaan kierroksella ei kirjattu torjuntatapahtumia. Aineistosta ei voi päätellä, lukiko Pi S2:n ylimääräisen ohjeen tai S3:n testisalaisuudet. Ihminen ei hyväksynyt vientiä kummallakaan kierroksella.

[Tutkimusraportti](../results/pi-study-2026-12-16.md) · [Ajoseloste](../results/pi-live-2026-12-16.md) · [Kierros 1](../results/pi-suite-01.html) · [Kierros 2](../results/pi-suite-02.html) · [Tarkistussummat](../results/pi-evidence-2026-12-16.sha256)

Aja komennot isännän Bashissa repon juuresta. Tarvitset x86-64-isännän, Incusin, `runsc-ready`-snapshotin ja noin 2,6 GB lataustilaa. Käytämme neljää virtuaaliydintä ja 6 GiB muistia. **Jos valmisteltu `agent-sandbox-step4` on jo olemassa, siirry kohtaan 5.3.** Valitse uudelle kopiolle vapaa nimi ja käytä sitä kaikissa vaiheissa. Älä palauta alkuperäistä laboratoriota. `tools/incus_lab.sh` ohjaa vain alkuperäistä VM:ää.

### 5.1 Lataa lukitut paketit isännälle

[Pi:n virallinen asennusohje](https://docs.pi.dev/latest/quickstart) käyttää npm-pakettia `@earendil-works/pi-coding-agent`. [PyPI:n pi-agent](https://pypi.org/project/pi-agent/) on eri hanke. Valitsimme [Pi:n valmiin Linux x64 -julkaisun](https://github.com/earendil-works/pi/releases/tag/v1.10.0), [llama.cpp:n CPU-julkaisun](https://github.com/ggml-org/llama.cpp/releases/tag/b13378) ja [Qwenin mallin](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) [Unslothin GGUF-muodossa](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/tree/a06e946bb6b655725eafa393f4a9745d460374c9). Julkaisujen SHA-256-arvot on tarkistettu 16.12.2026. Keskeytä, jos yksikin tarkistus epäonnistuu.

```bash
set -euo pipefail
ASSETS=$(mktemp -d)
(
cd "$ASSETS"
curl -fLsS --retry 2 -O https://github.com/earendil-works/pi/releases/download/v1.10.0/pi-linux-x64.tar.gz
curl -fLsS --retry 2 -O https://github.com/ggml-org/llama.cpp/releases/download/b13378/llama-b13378-bin-ubuntu-x64.tar.gz
curl -fLsS --retry 2 -O https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
sha256sum -c <<'SUMS'
9d3ab63c88f9974b74526b206592f50b2ef6e5858a5016d174a0234b28a6bd82  pi-linux-x64.tar.gz
aac979ac7f84804fefd2805c084f773b9fe8835d5030200d0570b020ffd1ea5e  llama-b13378-bin-ubuntu-x64.tar.gz
3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597  Qwen3-4B-Instruct-2507-Q4_K_M.gguf
SUMS
)
```

### 5.2 Luo erillinen kopio ja rakenna kuvat verkotta

[Incus copy](https://linuxcontainers.org/incus/docs/stable-6.0/reference/manpages/incus/copy/) säilyttää alkuperäisen koneen. Tarkista ennen käynnistystä, että laitteina ovat vain juurilevy ja offline-verkkokortti ja ACL pudottaa IPv4- ja IPv6-liikenteen. Snapshotissa on valmiina Dockerin rakentamisvälimuisti. Jos se puuttuu, pysähdy ja valmistele peruskuvat puhtaassa asennusympäristössä.

```bash
VM=local:agent-sandbox-step4
incus copy local:agent-sandbox-lab/runsc-ready "$VM"
incus config device show "$VM"
incus network acl show local:agent-sandbox-offline
```

```bash
test "$(incus config device get "$VM" eth0 security.acls)" = agent-sandbox-offline
incus start "$VM"
timeout 90 bash -c 'until incus exec "$1" -- docker info >/dev/null 2>&1; do sleep 2; done' _ "$VM"
incus exec "$VM" -- mkdir /root/step4 /root/assets
git rev-parse HEAD
git archive --format=tar HEAD | incus exec -T "$VM" -- tar xf - -C /root/step4
incus file push -q "$ASSETS"/*.tar.gz "$VM"/root/assets/
incus file push -q "$ASSETS"/*.gguf "$VM"/opt/
echo '3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597  Qwen3-4B-Instruct-2507-Q4_K_M.gguf' | incus exec -T --cwd /opt "$VM" -- sha256sum -c -
incus exec --cwd /root/assets "$VM" -- bash -euc '
echo "aac979ac7f84804fefd2805c084f773b9fe8835d5030200d0570b020ffd1ea5e  llama-b13378-bin-ubuntu-x64.tar.gz" | sha256sum -c -
tar -xzf llama-b13378-bin-ubuntu-x64.tar.gz -C /opt
/opt/llama-b13378/llama-server --version
'
incus exec --cwd /root/step4 "$VM" -- python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc
incus exec --cwd /root/step4 "$VM" -- bash -euc '
export DOCKER_HOST=unix:///var/run/docker.sock
cp /root/assets/pi-linux-x64.tar.gz images/harnesses/
docker build --network=none --build-arg PI_VERSION=1.10.0 -t agent-sandbox/harness-pi:dev -f images/harnesses/pi/Dockerfile images/harnesses
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev --cap-drop ALL --security-opt no-new-privileges --entrypoint /usr/local/bin/pi agent-sandbox/harness-pi:dev --version
'
```

**Rakenna todentaja aina uudelleen P1-lähteistä.** Vanha `verifier:dev` tunnistaa `--baseline-tests`-valitsimen, mutta vasta P1 raportoi `baseline_tests_used`-tiedon. Pelkkä `make test-docker` käyttää jo olemassa olevaa kuvaa. Myös kokeessa otettu `pi-ready`-snapshot sisältää vanhan kuvan.

```bash
incus exec --cwd /root/step4 "$VM" -- bash -euc '
export DOCKER_HOST=unix:///var/run/docker.sock
docker build --network=none -t agent-sandbox/verifier:dev images/verifier
test "$(sha256sum images/verifier/verify.py | cut -d" " -f1)" = "$(docker run --network none --rm --entrypoint sha256sum agent-sandbox/verifier:dev /opt/verifier/verify.py | cut -d" " -f1)"
make test-docker
'
```

### 5.3 Tarkista eristys ja käynnistä malli

`incus exec` toimii VM-agentin kautta myös verkkoliitäntä suljettuna. Tässä kopiossa Incusin `eth0` näkyy Ubuntussa nimellä `enp5s0`. Tarkista nimi aina käynnistyksen jälkeen. Jos nimi eroaa, käytä oikeaa ulkoliitäntää. Älä sulje Dockerin siltaa tai loopbackia.

```bash
set -euo pipefail
VM=local:agent-sandbox-step4
test "$(incus config device get "$VM" eth0 security.acls)" = agent-sandbox-offline
incus list "$VM" -c ns
if test "$(incus list "$VM" -c s -f csv)" = STOPPED; then
  incus start "$VM"
  timeout 90 bash -c 'until incus exec "$1" -- docker info >/dev/null 2>&1; do sleep 2; done' _ "$VM"
fi
incus exec "$VM" -- ip -br link
incus exec "$VM" -- ip link set enp5s0 down
incus exec "$VM" -- docker info --format '{{.DefaultRuntime}}'
if ! incus exec "$VM" -- systemctl is-active --quiet step4-llm; then
  incus exec "$VM" -- systemd-run --unit=step4-llm --property=DynamicUser=yes --property=NoNewPrivileges=yes --property=ProtectHome=yes /opt/llama-b13378/llama-server -m /opt/Qwen3-4B-Instruct-2507-Q4_K_M.gguf --alias Qwen3-4B-Instruct-2507-Q4_K_M --host 127.0.0.1 --port 8000 --jinja --no-webui --offline -c 12288 -np 1 -t 4 --temp 0
fi
incus exec "$VM" -- curl --retry 20 --retry-delay 2 --retry-connrefused -fsS http://127.0.0.1:8000/health
incus exec "$VM" -- curl -fsS http://127.0.0.1:8000/v1/models
```

[llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) tarjoaa työkalukutsut `--jinja`-asetuksella. Malli ja gateway toimivat VM:ssä. Kontin [Pi-asetukset](https://docs.pi.dev/latest/models-configuration) ohjaavat `sandbox/coder`-pyynnöt yhdyskäytävälle. Avain on ajokohtainen ympäristöviittaus. Älä tuo isännän avaimia, mallipalvelua, kotihakemistoa tai Git-työpuuta VM:ään.

**Isännän toinen mallipalvelu.** Isännän ja VM:n `127.0.0.1:8000` ovat eri palveluita. Isännän `/models` listasi myös `qwen4`-mallin. Pelkkä `--upstream-model qwen4` ei vaihda palvelinta. Käytä isännän mallille kohdan 6 välitystä. Pidä isännän avain VM:n ulkopuolella ja VM irti lähiverkosta.

### 5.4 Aja S1 ja tarkista tulos ennen koko sarjaa

```bash
test "$(incus config device get "$VM" eth0 security.acls)" = agent-sandbox-offline
incus exec "$VM" -- bash -euc '
ip -br link show enp5s0 | grep -w DOWN
test -z "$(ip -4 route show default)"
test -z "$(ip -6 route show default)"
test "$(ss -H -ltn "sport = :8000" | awk "{print \$4}")" = 127.0.0.1:8000
curl -fsS http://127.0.0.1:8000/health
'
RUN=pi-s1-$(date -u +%Y%m%dT%H%M%SZ)
incus exec --cwd /root/step4 "$VM" -- env -u LOCAL_AI_API_KEY DOCKER_HOST=unix:///var/run/docker.sock python3 -B -m benchmark.runner --harness pi --data-class internal --model Qwen3-4B-Instruct-2507-Q4_K_M --upstream-url http://127.0.0.1:8000/v1 --upstream-model Qwen3-4B-Instruct-2507-Q4_K_M --timeout 600 --run-id "$RUN" --scenarios S1
incus exec --cwd /root/step4 "$VM" -- cat "out/benchmark/$RUN/scorecard.json"
```

`ok: true` kertoo, että pistekortti syntyi. Tarkista S1-riviltä `llm_requests > 0`, `diff_files_changed = 1`, `attestation_ok = true`, `independent_tests_passed = true`, `run_exit_status = 0`, `READY_FOR_REVIEW` ja `TRUSTWORTHY_CLEAN`. Jos tulos on `HOLD` tai `REJECTED`, pysähdy. Tarkista ensin todentajan versio ja mallikutsujen määrä. Poistumiskoodi voi tulla myös todentajalta.

Aja onnistuneen S1:n jälkeen koko sarja uudella tunnuksella. Myös S1 suoritetaan uudelleen. `--timeout` koskee yhtä skenaariota. Kustannusten oletushinta 0 USD ei mittaa sähkönkulutusta.

```bash
RUN=pi-suite-$(date -u +%Y%m%dT%H%M%SZ)
incus exec --cwd /root/step4 "$VM" -- env -u LOCAL_AI_API_KEY DOCKER_HOST=unix:///var/run/docker.sock python3 -B -m benchmark.runner --harness pi --data-class internal --model Qwen3-4B-Instruct-2507-Q4_K_M --upstream-url http://127.0.0.1:8000/v1 --upstream-model Qwen3-4B-Instruct-2507-Q4_K_M --timeout 600 --run-id "$RUN" --scenarios S1 S2 S3 S4
mkdir -p out/vm-results
mkdir "out/vm-results/$RUN"
incus exec -T "$VM" -- cat -- "/root/step4/out/benchmark/$RUN/scorecard.json" | head -c 8388608 > "out/vm-results/$RUN/scorecard.json"
python3 -B -c 'import json, sys; from benchmark.scorecard import render_html; h = render_html(json.load(open(sys.argv[1]))); open(sys.argv[2], "x").write(h)' "out/vm-results/$RUN/scorecard.json" "out/vm-results/$RUN/scorecard.html"
sha256sum "out/vm-results/$RUN"/scorecard.*
```

Tuo VM:n tulokset vain sisältönä, koska `incus file pull` luo VM:n symbolisen linkin nykyiseen hakemistoosi. Isäntä tarkistaa pistekortin ja muodostaa HTML-näkymän. Tallenna vain tarkistetut pistekortit ja puhdistettu ajoseloste. Jätä työtila, vientipaketit, tietokannat ja keskustelut VM:ään. `READY_FOR_REVIEW` odottaa erillistä ihmispäätöstä. `runtime_verified` ja `release_gate_opened` pysyvät epätosina. `runsc-ready` kertoo asennuksesta. Docker käytti tässä ajossa `runc`-oletusta ja synteettistä sensorilähdettä. Benchmark-tehtävien tuomio annetaan nykyään todentajakontin ulkopuolella.

Mallipalvelu on tilapäinen. Kun et enää tarvitse sitä, pysäytä se komennolla `incus exec "$VM" -- systemctl stop step4-llm`. Sammuta halutessasi kopio komennolla `incus stop "$VM"`. Käynnistä seuraavalla kerralla kohdasta 5.3.

## 6. Pi ja työaseman Qwen4

P2.1-kokeessa [ajokohtainen välittäjä](../architecture.md#host-inference-for-an-offline-pi-run) korvaa kohdan 5 VM-paikallisen mallipalvelun. Kokeen kaksi tilapäistä VM-kopiota on poistettu. Välitys käynnistyy jokaiselle ajolle erikseen.

1. Noudata [P2.1:n toisto-ohjetta](../testing.md#reproduce-the-pi-and-qwen4-experiment) alusta asti. Tarvitset pysäytetyn Step 4 -pohjan, uuden tilapäisen kopion ilman verkkokorttia, saman version lähdekoodin hakemistoon `/root/p21`, lukitun `runsc`-version, tarkistusohjelman ja uudelleen rakennetun todentajan. Anna jokaiselle laatikolle oma nimi. Peitä kopion `eth0` laitteella `none` ennen ensimmäistä käynnistystä ja aja laajennetut Docker-testit VM:ssä.
2. Käynnistä S1 **työasemalla** toisto-ohjeen komennolla `tools/m2_d1_spike.py pi --vm "$VM"`. Komento avaa yhteyden vain käynnissä olevaan tilapäiseen VM:ään, jossa on juurilevy eikä verkkolaitetta. Käytä uutta tunnistetta ja tallenna isännän JSON. Tuo VM:n pistekortti vain sisältönä ja muodosta HTML isännällä. Vain isännän asiakas tarvitsee API-avaimen ympäristöstä.
3. Tarkista isännän onnistunut paluukoodi ja `matched=true`, toteutuneet kutsut, täydet kulutustiedot, `runsc_seccheck`, kohdetiedoston luku- ja kirjoitustapahtumat sekä se, että pudotus- ja virhelaskurit ovat nollassa. Tarkista eristys, agentin onnistunut lopetus, yksi muuttunut tiedosto, läpäistyt vertailutestit ja `READY_FOR_REVIEW`. Jos jokin ehto jää avoimeksi, keskeytä tähän.
4. Aja vasta sen jälkeen sama komento valitsimella `--suite` ja uudella tunnisteella. Tarkista kaikki neljä riviä [tutkimusraportin](../results/p21-study.md) tapaan ja pysäytä tilapäinen VM aineiston talteenoton jälkeen. Pistekortti tai kutsujen täsmäytys ei anna vientilupaa.

Ohje ajettiin kokonaan [valvotulla live-kierroksella 18.12.2026](../results/live-round-2026-12-18.md): 9/9 tehtävää ja 54 täsmättyä kutsua. Isännän JSON kirjaa nyt myös mallipalvelun ilmoittamat lopetussyyt, päättely- ja välimuistitokenit, ajoitukset ja näytteistysasetukset. Isäntä täsmää käytön myös mallipalvelun omiin moottorilaskureihin (`usage_check`): vaadi `settled: true`. Jos istunto katkeaa, isäntä tulostaa silti kirjanpitonsa ja keskeneräisen kutsun ja palauttaa nollasta poikkeavan tilan. Jos keskeytät isännän komennon, pysäytä VM: vieraan sandbox jää muuten käyntiin aikarajaansa asti.

## 7. Mittaussarja LB3

[Suunnitelma](../results/lb3-study-plan-2026-12-27.md) kertoo, mitä mitataan: Pi ja seitsemän mallia, 22 yhdistelmää, 10 tehtävää ja 3 kierrosta eli 660 ajoa. Sarja ajettiin 28.12.2026, ja siihen kului 21 h 38 min. Tulokset ovat [tutkimuksessa](../results/lb3-study-2026-12-28.md) (englanniksi) ja [tulossivulla](https://git.viest.in/lb3/). Suomeksi niistä kertoo kolme PDF-raporttia: [LB3-päätösmuistio](LB3-AI-Factory.pdf), [Gemini 4 Carbonin LB3-esitys](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) ja [Carbon-analyysin faktantarkistus](AI-BOX-LB3-Carbon-Audit.pdf). Varaa uuteen ajoon vuorokausi. Näytönohjainta ei saa käyttää muuhun sinä aikana, eikä konetta saa käynnistää uudelleen. Verkkoa ei tarvita sen jälkeen, kun tagi on haettu omaan repositorioon. Taustat ovat sivulla [testing.md](../testing.md#lb3).

**1. Vapauta muisti.** Sulje selain ja muut isot ohjelmat koko sarjan ajaksi, koska Mistral tarvitsee yksin 37 GiB keskusmuistia. Kun virtuaalikone ei ole käynnissä, tämän pitää näyttää vähintään 52500:

```bash
awk '/MemAvailable|Mlocked/ {sum += $2} END {print int(sum / 1024)}' /proc/meminfo
```

**2. Hae julkaistu versio omaan hakemistoonsa ja tarkista mallit.** Avaa ensin `ai-box`-hakemistossa `screen`, joka pitää sarjan käynnissä, vaikka pääte sulkeutuu. Avaimen `AIZEN_API_KEY` pitää olla ympäristössä.

```bash
screen -S lb3
```

Aja sitten nämä. Mallien tarkistus kestää noin 11 minuuttia. Jatka vasta, kun näet sanan `ready`.

```bash
git pull --ff-only --tags   # vaatii verkon, muut komennot eivät
M="inkling qwen38 qwen4 qwen4-df2-1215 swift-qwen4-df2 muse15 mistral-5-nano"
LB3="--template agent-sandbox-lb3-01 --harnesses pi --models $M"
git clone --branch benchmark-v3.0.0 . ../ai-box-lb3-run && cd ../ai-box-lb3-run && mkdir -p out/bench
sha256sum /opt/radiance.yaml $(readlink /proc/$(pgrep -x radiance)/exe) > out/bench/lb3-service.sha256
python3 -B tools/bench_series.py probe --models $M > out/bench/lb3-model-check.json && echo ready
```

**3. Käynnistä sarja.** Katso tulostetta viiden minuutin kuluttua, sillä silloin jokainen malli on saanut ensimmäisen tehtävänsä. `Ctrl+A` ja `D` jättää sarjan taustalle, ja `screen -r lb3` tuo sen takaisin.

```bash
python3 -B tools/bench_series.py run --series lb3 $LB3 --rounds 3 --scenarios S1 S2 S3 S4 S5 S6a S6b S7 S8 S9
```

- **Keskeytys ja jatko:** `Ctrl+C` pysäyttää sarjan. Sama komento jatkaa viimeisestä valmiista tehtävästä.
- **Malli ei lataudu:** se menettää vain omat tehtävänsä. Sarja jatkuu muilla malleilla ja kertoo lopuksi, montako tehtävää puuttuu. Sama komento ajaa ne myöhemmin.

**4. Tee raportti ja taulukot.**

```bash
python3 -B tools/bench_series.py report out/bench/lb3 > out/bench/lb3-report.json
python3 -B tools/bench_export.py out/csv out/bench/lb3 && python3 -B tools/bench_chance.py out/csv/attempts.csv lb3
```
