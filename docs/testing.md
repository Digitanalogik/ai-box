# 3-Tier Safe Testing Strategy & Incus KVM Lab Runbook

This testing model keeps your daily-driver Ubuntu 26.04 workstation completely clean while still letting you verify real kernel runtimes (`runsc`, `seccheck`, `eBPF`) and Kubernetes (`k3s` + `Cilium`) before deploying to your corporate cluster.

---

## 1. The 3 Testing Tiers

| Tier | Command / Scope | Privileges / Host Changes | What It Verifies |
|---|---|---|---|
| **Tier 1 · Unprivileged Fast Suite** | `make check` | None (pure Python, temp dirs) | All 3 JSON Schemas (`audit_event`, `decision`, `action_receipt`), gateway rebuilder/budget/DLP/barrier, SQLite WAL collector & enforcer, diff/export gate (`O_NOFOLLOW`), preflight parser, worktree helper, traceability. Runs in <5 s. |
| **Tier 2 · Unarmed Docker Suite (VM-First)** | `make test-docker` *(M1.5)* | **Supported in PoC v1:** rootful Docker (`DOCKER_HOST=unix:///var/run/docker.sock`) inside the LAN-isolated Incus KVM VM (`tools/incus_lab.sh`), or host `docker` group for **unarmed synthetic probes only** (`mode="rootless"` is **unsupported** in PoC v1 per `FBL-03`/`CBN-01`) — **NO `iptables`, NO `mount -o loop`, NO `bpftrace`, NO `sudo`** | Real containers on isolated `--internal` `/24` networks, `llm-gateway` + `mock-llm` or local `AIMO`/`llama.cpp`, `/proc` attestation, unarmed synthetic probes (read-only write attempts, fake secret exfil, README prompt injection). Note: Docker `--internal` blocks internet routing but does **not** block host `0.0.0.0` services on the bridge gateway IP without host firewall rules, and rootful `docker` group is root-equivalent — reserve **untrusted/hostile** workloads strictly for Tier 3 LAN-isolated Incus KVM (`tools/incus_lab.sh`) or Stage 2 Corporate K8s + Cilium HostFirewall. |
| **Tier 3 · Disposable Incus KVM Lab VM** | `tools/incus_lab.sh` *(M2 & M4)* | Root **inside the disposable VM only** (host `/dev/kvm`) | Pinned `runsc` installation & live `make preflight`, real `seccheck` Unix-socket drop-rate benchmark, optional cgroup-scoped eBPF, host firewall rules, and single-node `k3s` + `Cilium` enterprise rehearsal. |

---

## 2. Why Incus for Tier 3 (Temporary Testing Only)

On Ubuntu 26.04 (Linux 7.0 kernel with `/dev/kvm`), **Incus** provides native KVM virtual machines without out-of-tree kernel modules (`vboxdrv` breakage), gives ~2-second named snapshots (`incus snapshot create/restore`), includes built-in `incus exec` (no SSH key juggling), and is trivially deleted once M2 and M4 rehearsals are complete.

---

## 3. One-Time Incus Setup on Ubuntu 26.04 Host

```bash
# Install Incus and QEMU/KVM backend:
sudo apt update && sudo apt install -y incus incus-client qemu-system-x86

# Add your user to the incus-admin group (re-login or run `newgrp incus-admin`):
sudo usermod -aG incus-admin "$USER"
newgrp incus-admin

# Minimal one-time initialization (accept defaults; dir or zfs storage pool):
incus admin init --minimal

# Verify host readiness without creating anything:
bash tools/incus_lab.sh check

# Note (if Docker is installed on the same Ubuntu host): Docker sets iptables `-P FORWARD DROP`.
# To allow `tools/incus_lab.sh online` package installs (while Incus ACLs still block host/LAN):
# sudo iptables -I DOCKER-USER -i incusbr0 -j ACCEPT
# sudo iptables -I DOCKER-USER -o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```

---

## 4. Disposable Lab VM Lifecycle (`tools/incus_lab.sh`)

`tools/incus_lab.sh` is strictly scoped to a single explicitly named VM (`agent-sandbox-lab`) with a dedicated marker config (`user.agent_sandbox_lab=true`) and **refuses to modify or delete any other Incus instance**.

```bash
# 1. Create clean Ubuntu 24.04 KVM VM (4 vCPU, 4 GiB RAM, 20 GiB disk) and wait for agent:
bash tools/incus_lab.sh create

# 2. Take a clean baseline snapshot right away (2 seconds):
bash tools/incus_lab.sh snapshot clean-base

# 3. Open an interactive root shell inside the VM (or run M2 runsc / M4 k3s rehearsal):
bash tools/incus_lab.sh shell

# 4. Experiment freely (install runsc, test seccheck, test k3s + Cilium).
#    If anything gets messy, roll back to clean-base in 2 seconds:
bash tools/incus_lab.sh restore clean-base

# 5. When M2/M4 rehearsal is done, remove the temporary VM cleanly:
bash tools/incus_lab.sh destroy
```

---

## 5. M2 Empirical `D1` Spike Checklist (Inside `agent-sandbox-lab`)

1. **Snapshot before changes:** `bash tools/incus_lab.sh snapshot pre-runsc`.
2. **Install pinned upstream `runsc`** and verify SHA-256 against `sensor/gvisor/pinned.json`.
3. **Run live preflight:**
   ```bash
   python3 -B -m tools.runsc_preflight --runsc /usr/local/bin/runsc
   ```
   Confirm `"status": "metadata_verified"` with zero missing points (since nonexistent `ftruncate` was removed in M0.2).
4. **Run unarmed `canary.c` + real `seccheck` Unix-socket receiver:**
   - Verify visible and silent `EROFS` write denials produce external observations (`errno=30`).
   - Verify `ignore_setup_error: false` refuses container startup when the receiver socket is absent.
   - Measure `runsc trace list` sink drop counters under a realistic unarmed `pytest` + `git` run.
5. **Write empirical `D1` decision (`docs/adr/0001-runtime-d1-decision.md`):**
   - If `seccheck` catches denials cleanly with zero drops under realistic load → proceed with **gVisor**.
   - If `seccheck` drops events or breaks toolchain compatibility → pivot Stage 2 runtime to **Kata Containers / per-task microVM**.

---

## 6. Legacy Local Linux Canary (`make lab`)

The original unprivileged `bubblewrap` canary matrix remains runnable on Linux hosts that permit unprivileged user namespaces:

```bash
make lab        # 10 repeats of visible/silent/control/mutate cases in lab/matrix.py
make verify     # Tier 1 unit tests + make lab
```

See [ROADMAP.md](ROADMAP.md) for exact Milestone exit gates and [k8s-deployment.md](k8s-deployment.md) for M4 `k3s` + `Cilium` rehearsal instructions.
