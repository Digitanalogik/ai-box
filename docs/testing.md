# 3-Tier Safe Testing Strategy & Incus KVM Lab Runbook

This testing model keeps your daily-driver Ubuntu workstation clean while letting you verify real container isolation, kernel runtimes (`runsc`, `seccheck`), and live third-party coding harnesses safely inside a LAN-isolated disposable KVM VM.

---

## 1. The 3 Testing Tiers

| Tier | Command / Scope | Privileges & Boundary | What It Verifies |
|---|---|---|---|
| **Tier 1 · Unprivileged Fast Suite** | `make check` | None (pure Python, temp dirs, target under 5 s) | Tests covering all 3 v1 JSON Schemas (`audit_event`, `decision`, `action_receipt`), gateway rebuilder/budget/multi-part DLP/barrier, SQLite WAL collector & enforcer, `O_NOFOLLOW` diff/export gate, `seccheck` `SOCK_SEQPACKET` receiver, preflight parser, worktree helper, traceability & recursive doc links. |
| **Tier 2 · Unarmed Docker Suite (VM-First)** | `make test-docker` | Rootful Docker (`DOCKER_HOST=unix:///var/run/docker.sock`) inside the LAN-isolated Incus KVM VM, or host `docker` group for **unarmed synthetic probes only** (`mode="rootless"` fails closed with a clear diagnostic in PoC v1 per `FBL-03`/`CBN-01`) — **no `iptables`, `mount -o loop`, `bpftrace`, or `sudo`**. | Real containers on isolated `--internal` `/24` networks, `llm-gateway` + `mock-llm` or verified `127.0.0.1`-only local AI (wildcard `0.0.0.0`/`::` listeners are refused before launch), `/proc` attestation (incl. `ro-host-bind` rejection), pre-dispatch Collector-clock JSON & SSE Evidence Barrier, blocking DLP, `.git/hooks` hold, and IPv6-mapped SSRF block (6/6 E2E). **Host limit:** Docker `--internal` does not block unrelated host services on `0.0.0.0`, and `docker` group is root-equivalent — reserve untrusted repos and third-party harnesses strictly for Tier 3 KVM. |
| **Tier 3 · Disposable LAN-Isolated Incus KVM VM** | `tools/incus_lab.sh` | Root **inside the disposable VM only** (host `/dev/kvm`), isolated by Incus `agent-sandbox-offline` / `online` ACLs (`P0.1` 7/7 live-verified). | Pinned `runsc` installation & live `make preflight`, real `seccheck` Unix-socket EROFS visibility & drop-rate benchmark (`M2`), and real third-party coding harnesses (`Pi`/`Hermes`) + local model live runs (`P1`). |

---

### Step 4 reproduction

Use [QUICKSTART-LIVE §5](fi/QUICKSTART-LIVE.md) to create a fresh offline copy of `runsc-ready`. Rebuild the verifier from the runner commit before `make test-docker`. The updated benign test requires `baseline_tests_used=True`. A stale verifier can accept the CLI option and still omit this field.

Check the standalone S1 row before running S1–S4. Compare the results with the [two Pi suites](results/pi-study-2026-12-16.md). A completed suite can include a failed task. The [D1 spike](results/d1-gvisor-spike-2026-12-16.md) and these Pi runs used different runtimes.

## 2. One-Time Incus Host Setup (Ubuntu 26.04)

On Ubuntu with `/dev/kvm`, **Incus** provides native KVM virtual machines with ~2-second named snapshots (`snapshot`/`restore`), built-in `incus exec` (no SSH keys), and `nftables`-enforced NIC ACLs:

```bash
sudo apt update && sudo apt install -y incus incus-client qemu-system-x86
sudo usermod -aG incus-admin "$USER"
newgrp incus-admin
incus admin init --minimal
bash tools/incus_lab.sh check
```

> **Host prerequisite when Docker is also installed on the Ubuntu host:** Docker sets `iptables -P FORWARD DROP`, which blocks `incusbr0` internet egress even in `online` mode until forwarding is allowed in `DOCKER-USER` (Incus `nftables` ACLs continue blocking host & RFC1918 LAN independently):
> ```bash
> sudo iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
> sudo iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
> ```

---

## 3. Disposable Lab VM Lifecycle (`tools/incus_lab.sh`)

`tools/incus_lab.sh` is strictly scoped to a single named VM (`agent-sandbox-lab`) carrying `user.agent_sandbox_lab=true` and **refuses to touch any other Incus instance**. It attaches `agent-sandbox-offline` at launch time so the VM boots dark from packet 0.

```bash
# 1. Create disposable Ubuntu 24.04 KVM VM (boots dark with offline ACL):
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB

# 2. Verify P0.1 host/LAN isolation (replace <LAN_ROUTER_IP> and <INCUS_GW_IP>):
incus exec agent-sandbox-lab -- timeout 3 bash -c '</dev/tcp/<LAN_ROUTER_IP>/80' && echo "FAIL" || echo "OK: LAN blocked"
incus exec agent-sandbox-lab -- timeout 3 bash -c '</dev/tcp/<INCUS_GW_IP>/22'  && echo "FAIL" || echo "OK: host SSH blocked"

# 3. Temporarily enable public internet ONLY for apt/docker pulls (RFC1918/link-local/host stay blocked):
bash tools/incus_lab.sh online
incus exec agent-sandbox-lab -- bash -lc 'apt-get update && apt-get install -y docker.io python3-jsonschema git make'

# 4. Re-lock dark (offline) and take a 2-second baseline snapshot:
bash tools/incus_lab.sh offline
bash tools/incus_lab.sh snapshot clean-base

# 5. Stream a clean git snapshot into the VM (zero host mounts, zero credentials):
incus exec agent-sandbox-lab -- mkdir -p /root/sandbox
git archive --format=tar HEAD | incus exec agent-sandbox-lab -- tar -C /root/sandbox -xf -

# 6. Inspect status, open shell, roll back in 2s, or destroy cleanly:
bash tools/incus_lab.sh status
bash tools/incus_lab.sh shell
bash tools/incus_lab.sh restore clean-base
bash tools/incus_lab.sh destroy
```

> **Note on running `make check` inside `incus exec`:** `incus exec` executes as `UID 0` (`CAP_DAC_OVERRIDE`), which triggers two known test-harness quirks (`test_reference_harness.py` `chmod 0555` check and ext4 inode reuse in `test_export_gate.py`) logged in [results/vm-rehearsal-2026-12-15.md](results/vm-rehearsal-2026-12-15.md). `make test-docker` (6/6) and `benchmark.runner` (`S1`–`S4`) pass cleanly inside the dark VM.

---

## 4. `M2` Empirical `D1` Spike Runbook (**PASSED 2026-12-16 — GO `gVisor + seccheck`**)

All `M2.1`–`M2.3` gates passed live inside the offline `agent-sandbox-lab` VM ([ADR-0001](adr/0001-runtime-d1-decision.md), [d1-gvisor-spike-2026-12-16.md](results/d1-gvisor-spike-2026-12-16.md): `release-20261207.4`, `metadata_verified`, `outage_refused`, silent `EROFS_OBSERVED`, `1.75×` p50 overhead, `0` observed drops across 22,578 frames — wire headers on 5 timed runs + `runsc trace list` on the paused audit run). The clean **`runsc-ready`** snapshot is saved on `agent-sandbox-lab` for instant 2-second rollback (`bash tools/incus_lab.sh restore runsc-ready`).

### Reproducing `runsc` Install from `docker-ready` (Copy-Paste Safe, No `\` Line Continuations)

1. **Start VM (if `STOPPED`) & snapshot before changes:**
   ```bash
   incus start agent-sandbox-lab
   bash tools/incus_lab.sh snapshot pre-runsc
   ```
   *(If the Ubuntu host rebooted and has Docker installed, re-apply the two `DOCKER-USER` forwarding rules in §2 before enabling `online`.)*
2. **Temporarily go `online`, install `gcc`/`zstd` + pinned `20261207.4` `gvisor.tar.zstd` (SHA-512 verified), then lock `offline`:**
   *(Upstream gVisor no longer serves individual `/runsc` files under `latest/<arch>/` — always fetch the pinned point-release `gvisor.tar.zstd`, which unpacks `runsc`, `containerd-shim-runsc-v1`, and `gvisor-bin/` into `/usr/local/bin` and matches `sensor/gvisor/pinned.json`.)*
   ```bash
   bash tools/incus_lab.sh online
   incus exec agent-sandbox-lab -- bash -lc 'set -euo pipefail; apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev zstd; URL="https://storage.googleapis.com/gvisor/releases/release/20261207.4/$(uname -m)"; mkdir -p /tmp/gv && cd /tmp/gv; curl -fsSL "$URL/gvisor.tar.zstd" -o gvisor.tar.zstd; curl -fsSL "$URL/gvisor.tar.zstd.sha512" -o gvisor.tar.zstd.sha512; sha512sum -c gvisor.tar.zstd.sha512; tar --zstd -xf gvisor.tar.zstd -C /usr/local/bin; rm -rf /tmp/gv'
   bash tools/incus_lab.sh offline
   ```
3. **Register `runsc` with Docker (`runc` stays default) & save clean `runsc-ready` snapshot BEFORE any test runs:**
   *(First-time `runsc install` prints the normal info line `Runtime runsc not found: adding` → `Successfully updated config.`)*
   ```bash
   incus exec agent-sandbox-lab -- /usr/local/bin/runsc install
   incus exec agent-sandbox-lab -- systemctl reload docker
   bash tools/incus_lab.sh snapshot runsc-ready
   ```
4. **Sync clean `HEAD` into `/root/sandbox` and run `M2.1` preflight + `M2.2` canary + `M2.3` benchmark (`offline`):**
   ```bash
   VM=agent-sandbox-lab
   incus exec $VM -- rm -rf /root/sandbox
   incus exec $VM -- mkdir -p /root/sandbox
   git archive --format=tar HEAD | incus exec $VM -- tar xf - -C /root/sandbox
   incus exec --cwd /root/sandbox $VM -- python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc
   incus exec --cwd /root/sandbox $VM -- python3 -B tools/m2_d1_spike.py m22
   incus exec --cwd /root/sandbox $VM -- python3 -B tools/m2_d1_spike.py m23
   ```
5. **Roll back cleanly after experiments:**
   ```bash
   bash tools/incus_lab.sh restore runsc-ready
   ```

---

## 5. Legacy Local Linux Canary (`make lab`)

The original Phase-0 unprivileged `bubblewrap` canary matrix remains runnable on Linux hosts that allow unprivileged user namespaces (synthetic C probe only; never attach real repos or keys):

```bash
make lab        # 10 repeats of visible/silent/control/mutate cases in lab/matrix.py
make verify     # Tier 1 unit tests + make lab
```

See [ROADMAP.md](ROADMAP.md) §5 for the follow-up after Step 4, [fi/QUICKSTART-LIVE.md](fi/QUICKSTART-LIVE.md) for Finnish copy-paste commands, and [k8s-deployment.md](k8s-deployment.md) *(FROZEN — Future Vision)* for deferred Stage-2 `k3s` + `Cilium` rehearsal notes.
