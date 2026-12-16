# 3-Tier Safe Testing Strategy & Incus KVM Lab Runbook

This testing model keeps your daily-driver Ubuntu workstation clean while letting you verify real container isolation, kernel runtimes (`runsc`, `seccheck`), and live third-party coding harnesses safely inside a LAN-isolated disposable KVM VM.

---

## 1. The 3 Testing Tiers

| Tier | Command / Scope | Privileges & Boundary | What It Verifies |
|---|---|---|---|
| **Tier 1 · Unprivileged Fast Suite** | `make check` | None (pure Python, temp dirs, `<5 s`) | 552 tests covering all 3 v1 JSON Schemas (`audit_event`, `decision`, `action_receipt`), gateway rebuilder/budget/multi-part DLP/barrier, SQLite WAL collector & enforcer, `O_NOFOLLOW` diff/export gate, preflight parser, worktree helper, traceability & recursive doc links. |
| **Tier 2 · Unarmed Docker Suite (VM-First)** | `make test-docker` | Rootful Docker (`DOCKER_HOST=unix:///var/run/docker.sock`) inside the LAN-isolated Incus KVM VM, or host `docker` group for **unarmed synthetic probes only** (`mode="rootless"` is **unsupported** in PoC v1 per `FBL-03`/`CBN-01`) — **no `iptables`, `mount -o loop`, `bpftrace`, or `sudo`**. | Real containers on isolated `--internal` `/24` networks, `llm-gateway` + `mock-llm` or `127.0.0.1`-bound local AI, `/proc` attestation (incl. `ro-host-bind` rejection), JSON & SSE Evidence Barrier, blocking DLP, `.git/hooks` hold, and IPv6-mapped SSRF block (6/6 E2E). **Host limit:** Docker `--internal` does not block host services on `0.0.0.0`, and `docker` group is root-equivalent — reserve untrusted repos and third-party harnesses strictly for Tier 3 KVM. |
| **Tier 3 · Disposable LAN-Isolated Incus KVM VM** | `tools/incus_lab.sh` | Root **inside the disposable VM only** (host `/dev/kvm`), isolated by Incus `agent-sandbox-offline` / `online` ACLs (`P0.1` 7/7 live-verified). | Pinned `runsc` installation & live `make preflight`, real `seccheck` Unix-socket EROFS visibility & drop-rate benchmark (`M2`), and real third-party coding harnesses (`Pi`/`Hermes`) + local model live runs (`P1`). |

---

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

## 4. `M2` Empirical `D1` Spike Checklist (Hard 48h Timebox)

Run inside `agent-sandbox-lab` from the `docker-ready` snapshot:

1. **Snapshot before changes:** `bash tools/incus_lab.sh snapshot pre-runsc`.
2. **Install pinned upstream `runsc`** and populate its version + SHA-256 in `sensor/gvisor/pinned.json`.
3. **Run live preflight:**
   ```bash
   python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc
   ```
   Confirm `"status": "metadata_verified"` with zero missing trace points (`F01`/`F02` already closed in `M0.2`).
4. **Run unarmed `lab/vm0/canary.c` + `<=200 LOC` `seccheck` Unix-socket reader:**
   - Verify visible and silent `EROFS` denials emit external observations (`errno=30`).
   - Verify `ignore_setup_error: false` refuses container startup when the receiver socket is absent.
   - Measure `runsc trace list` drop counters and p50/p95 overhead under a realistic unarmed `pytest` + `git` run.
5. **Write 1-page empirical `D1` decision (`docs/adr/0001-runtime-d1-decision.md`):**
   - **Go `gVisor`** if `dropped == 0` and overhead `< 2–3×`.
   - **No-Guilt Pivot** to **Disposable Incus KVM VM + Docker + RO mounts + frozen Export Gate** if `seccheck` drops frames or breaks developer tools past 48h.

---

## 5. Legacy Local Linux Canary (`make lab`)

The original Phase-0 unprivileged `bubblewrap` canary matrix remains runnable on Linux hosts that allow unprivileged user namespaces (synthetic C probe only; never attach real repos or keys):

```bash
make lab        # 10 repeats of visible/silent/control/mutate cases in lab/matrix.py
make verify     # Tier 1 unit tests + make lab
```

See [ROADMAP.md](ROADMAP.md) §5 for active `M2` / `P1` exit gates, [fi/QUICKSTART-LIVE.md](fi/QUICKSTART-LIVE.md) for Finnish copy-paste commands, and [k8s-deployment.md](k8s-deployment.md) *(FROZEN — Future Vision)* for deferred Stage-2 `k3s` + `Cilium` rehearsal notes.
