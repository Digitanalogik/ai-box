> **STATUS: FROZEN FUTURE VISION (`AGENTS.md` §4 #1).** Stage-2 Kubernetes paths (`k8s/`, `gateway/stage2.py`, `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`) are frozen until `PoC v1` completes `>= 10` live VM runs and a target cluster exists. Do NOT edit Stage-2 files.

# Enterprise Kubernetes Promotion Guide (Stage 1 → Stage 2)

This guide defines how the personal workstation prototype (**Stage 1**) promotes cleanly — with the **exact same policy compiler, 3 audit schemas, hardened gateway, and export gate** — onto a closed corporate Kubernetes cluster with an internal local GPU inference server (**Stage 2**).

![Two-Stage Promotion Topology — Workstation to Enterprise Kubernetes](images/03-two-stage-promotion-topology.jpg)

---

## 1. Stage-by-Stage Component Mapping

| Subsystem | Stage 1 (Ubuntu Workstation) | Stage 1.5 (Incus Lab VM) | Stage 2 (Corporate Kubernetes) |
|---|---|---|---|
| **Workload Isolation** | Docker `--read-only`, `cap-drop ALL`, `no-new-privileges` | Pinned `gVisor` (`runsc`) or `Kata` (empirical `D1` test) | Dedicated tainted sandbox node pool (`RuntimeClass: gvisor` or `kata`) |
| **Lifecycle** | Per-attempt container + isolated `/24` bridge | Per-attempt `runsc` / `k3s` Job | Per-attempt `batch/v1 Job` (`backoffLimit: 0`, `restartPolicy: Never`) + `ReadWriteOncePod` PVC |
| **LLM Gateway Auth** | Per-run ephemeral virtual key (`sk-sbx-...`) bound to sandbox IP | Same or projected JWT test | Ephemeral key **or** optional UID-isolated `llm-auth-sidecar` + `TokenReview` (audience + Pod UID + active attempt) |
| **Gateway State** | `SQLiteStore` (WAL, `BEGIN IMMEDIATE`) | `SQLiteStore` / `PostgresStore` | **HA 2+ Replicas** backed by transactional **PostgreSQL** (`PostgresStore`) |
| **Network Isolation** | Docker `--internal` `/24` per run (no internet egress) | `Cilium` single-node `k3s` rehearsal | Default-deny `NetworkPolicy` + `CiliumNetworkPolicy` (DNS & deny-wins quarantine) + `CiliumClusterwideNetworkPolicy` (`HostFirewall`) |
| **Runtime Telemetry** | Level 0 (`/proc` attestation + Gateway + Diff Gate) | Real `runsc seccheck` remote sink + drop counters | Node `seccheck` DaemonSet (or guest sensor if `Kata`) + `Hubble` dropped-flow stream + `OTel` disk-queued collector → SIEM |
| **Model Backend** | Mock LLM or local `llama.cpp` / `vLLM` / `AIMO` | Mock / local inference | Closed corporate local GPU AI server (`data_class: internal`), zero unintended cloud failover |
| **Export Path** | Local deterministic tar + `approve` CLI | Same | Human digest-bound approval → controller pushes feature branch / PR to corporate Git using controller-only credentials |

---

## 2. Four K8s Manifest Blockers to Fix in M4 (Flaw `F12`)

During our audit of Claude PoC v4's draft `k8s/*.yaml` manifests, we identified four concrete blockers that **must** be fixed before applying them to any cluster:

1. **Gateway `CrashLoopBackOff` on `readOnlyRootFilesystem: true`:**
   - The draft `k8s/30-platform.yaml` sets `readOnlyRootFilesystem: true` with zero `volumeMounts`, while the gateway writes SQLite and audit logs to disk.
   - **M4 fix:** Swap `Store` to **PostgreSQL** (`DATABASE_URL` secret), emit structured audit JSON to `stdout` / mounted `emptyDir` for `OTel` collection, and mount `/tmp` as memory-backed `emptyDir`.
2. **Gateway Egress Blocked Internal AI Server & PostgreSQL:**
   - The draft `k8s/40-network.yaml` restricted `llm-gateway` egress solely to `egress-proxy:3128` and `kube-dns:53`, blocking local inference and database access.
   - **M4 fix:** Remove the default internet `egress-proxy` from sandbox paths (`D8`), and explicitly allow `llm-gateway` egress ONLY to: (a) the corporate local GPU inference endpoint, (b) `PostgresStore`, (c) `kube-apiserver` (`TokenReview`), and (d) `kube-dns`.
3. **Projected ServiceAccount Token Readable by Agent Tools:**
   - Mounting `/var/run/agent-identity/token` inside the agent container exposes the rotating JWT to every shell tool running under UID `10001`.
   - **M4 fix (Optional Enterprise Hardening):** Mount the projected JWT **only** inside a tiny `llm-auth-sidecar` container (`shareProcessNamespace: false`). The agent connects to `http://127.0.0.1:8080/v1` with a placeholder key; the sidecar attaches the real JWT and forwards to `llm-gateway`.
4. **Runtime vs. Sensor Mismatch (`gVisor` vs. Host eBPF):**
   - Host eBPF (`Tetragon` / `Falco`) cannot inspect syscalls handled inside gVisor's Sentry.
   - **M4 fix:** Pair `runtimeClassName: gvisor` strictly with the validated M2 `seccheck` DaemonSet receiver (or guest telemetry if M2's empirical `D1` decision selects `Kata`/microVM). Keep host eBPF only for the `agent-platform` namespace and `runc` pools.

---

## 3. Pre-Corporate Rehearsal on Local `k3s` + `Cilium` (M4.3)

Never test new `HostFirewall` or `CiliumNetworkPolicy` manifests directly on your corporate cluster first:

1. Boot `agent-sandbox-lab` via `tools/incus_lab.sh create` and snapshot `pre-k3s`.
2. Install single-node `k3s` with Flannel disabled (`--flannel-backend=none --disable-network-policy`) and install `Cilium` (`hubble.enabled=true`, `hostFirewall.enabled=true` in audit mode first).
3. Deploy `agent-platform` (`llm-gateway` ×2 + `PostgreSQL` + `OTel` collector) and `agent-sandboxes` (`ResourceQuota` for 4 concurrent jobs, `PodSecurity: restricted`).
4. Run the full 4-scenario benchmark suite + 4-parallel-workspace load test + Job teardown/evidence-preservation drill (`5.10`, `6.1`, `6.2`, `6.6`).
5. Promote the validated Helm/Kustomize bundle to your employer's closed Kubernetes cluster.

See [ROADMAP.md](ROADMAP.md) (Milestones **M4.1–M4.3**) and [testing.md](testing.md) for the exact step-by-step gates.
