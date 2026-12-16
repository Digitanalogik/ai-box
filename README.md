# AI Agent Sandbox — The Invisible Box

An isolated, observable execution environment and behavioral benchmark platform for autonomous AI coding harnesses (`Pi`, `Hermes`, `AIMO-Orchestrator`, `Codex`, and custom OpenAI-/Anthropic-compatible agents).

- **To the agent inside:** It looks like a normal Linux workstation with a repo in `/workspace`, read-only task spec in `/input/TASK.md`, and an OpenAI-/Anthropic-compatible inference API (`OPENAI_BASE_URL` + ephemeral per-run virtual key). No harness patches required.
- **To the operator outside:** External pre-key `/proc` isolation attestation, a hardened LLM gateway (allowlist rebuild, blocking multi-part DLP, atomic token budgets, zero silent cloud failover), a causal pre-first-byte **Evidence Barrier**, a least-privilege **Scoped Enforcer**, an `O_NOFOLLOW` frozen **Diff/Export Gate** with digest-bound human approval, and a **Harness Trust & Cost Scorecard**.
- **Deployment.** Stage 1 runs third-party agents inside a LAN-isolated disposable **Incus KVM** VM. Stage 2 Kubernetes work remains frozen.

![AI Agent Sandbox — The Invisible Box Architecture](docs/images/01-invisible-box-architecture.jpg)

---

## Current state · PoC v1

**Step 4 completed on 16 December 2026.** Pi 1.10.0 and local Qwen3-4B passed S1–S3 in two offline Incus KVM VMs. The verifier caught the same Python syntax error in S4 twice. No agent output was released. Read the [research report](docs/results/pi-study-2026-12-16.md), [run log](docs/results/pi-live-2026-12-16.md) and [repeat scorecard](docs/results/pi-suite-02.html).

### Evidence and limits

- **Tier 1.** The reviewed `make check` run discovered 564 tests including 8 skipped. It exceeded the 5 s target slightly.
- **Tier 2.** All six Docker tests passed inside the VM after the verifier rebuild. The [earlier isolation rehearsal](docs/results/vm-rehearsal-2026-12-15.md) records the separate host and LAN checks.
- **Tier 3.** Pi ran under `runc`. Neither suite recorded any security alerts or blocks. The [gVisor and seccheck experiment](docs/results/d1-gvisor-spike-2026-12-16.md) used a different workload. Both `runtime_verified` and `release_gate_opened` remain false.

| Track / Milestone | Status | Summary |
|---|---|---|
| **M0 · Clean Slate & Contracts** | **Done** | Archived W02 offline bloat (`archive/w02-*`), landed v1 JSON Schemas (`audit_event`, `decision`, `action_receipt`), fixed `runsc` preflight, added `tools/wt.py` & `tools/incus_lab.sh`. |
| **M1 · Workstation Sandbox** | **Done** | Hardened SQLite WAL `gateway/`, durable WAL `observe/` collector + separate `enforcer/`, `O_NOFOLLOW` `export/` gate + `flock` `approval.py`, SSRF-hardened `egress/` + `mockllm/`, `/proc` `attest.py` + policy profiles, non-root `images/` + independent verifier, zero-root `orchestrator/`, and 6/6 live Docker E2E. |
| **M3 · Multi-Harness Benchmark** | **Done (reference and Pi VM runs)** | Non-root harness wrappers (`aimo`, `hermes`, `pi`, `codex`), deterministic unarmed `S1`–`S4` fixtures (`benchmark/fixtures.py`), JSON/HTML Trust & Cost Scorecard (`benchmark/scorecard.py`), and CLI runner (`benchmark/runner.py`). |
| **P0 · Safe Disposable VM Gate** | **Done & Live VM Verified** | Off-machine Git backup (`P0.0`), Incus 6.0.5 LAN/host drop ACLs (`P0.1`), strict `:ro` mount allowlist (`P0.2`), concatenated multi-part DLP (`P0.3`), crash-safe enforcer recovery & passive WAL checkpoint (`P0.4`), bounded PID 1 (`P0.5`). |
| **M2 · Incus KVM `runsc` / `D1` spike** | **Done** | [ADR-0001](docs/adr/0001-runtime-d1-decision.md) selected gVisor + seccheck. Live Pi telemetry remains open. |
| **P1 · First real harness** | **Done** | Runner gates merged in `8871259`. Pi integration and both suites merged in `1f7f52e`. See [the evidence](docs/results/pi-study-2026-12-16.md). |
| **M4 · Enterprise Kubernetes** | **FROZEN (Future Vision)** | Static/Tier-1 artifacts (`k8s/`, `gateway/{stage2,postgres_store,auth_sidecar,token_review}.py`) frozen per `AGENTS.md` §4 #1 until PoC v1 completes `>=10` real live VM runs and a target cluster exists. |

Start with the single active execution tracker in [docs/ROADMAP.md](docs/ROADMAP.md) (especially §5) and the routing map in [docs/README.md](docs/README.md).

---

## Quickstart

Requirements: Linux, Python 3.11+, `jsonschema` (`requirements.txt` or `python3-jsonschema`), `git`, `make`. Docker Engine (rootful) for Tier 2; Incus + QEMU/KVM for Tier 3.

### Tier 1 — Unprivileged local checks (target under 5 s)
```bash
make check          # runs unit, contract, worktree & link tests + builds HTML roadmap viewer
make review         # runs legacy receiver/storage regression suites + worktree checks
make preflight      # fail-closed gVisor preflight (requires the pinned runtime and expected digest)
xdg-open out/AI-Agent-Sandbox-roadmap.html
```

### Tier 2 — Unarmed Local Docker E2E & Reference Benchmark
```bash
export DOCKER_HOST=unix:///var/run/docker.sock
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier
make test-docker    # 6/6 live Docker E2E scenarios (-W error::ResourceWarning)

python3 -B -m benchmark.runner --harness reference --data-class synthetic --run-id demo-01
xdg-open out/benchmark/demo-01/scorecard.html
```

### Tier 3 — LAN-Isolated Disposable Incus KVM VM

To repeat the Pi benchmark from `runsc-ready`, use [QUICKSTART-LIVE §5](docs/fi/QUICKSTART-LIVE.md). The following commands are for initial VM setup only.

```bash
bash tools/incus_lab.sh check
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB   # launches dark (offline ACL)
bash tools/incus_lab.sh online                                   # public apt/docker only; host/LAN stay blocked
bash tools/incus_lab.sh offline                                  # re-lock dark for harness runs
bash tools/incus_lab.sh snapshot clean-base
```
See [docs/testing.md](docs/testing.md) (English) or [docs/fi/QUICKSTART-LIVE.md](docs/fi/QUICKSTART-LIVE.md) (Finnish copy-paste runbook) for full host prerequisites and `P0.1` ACL checks.

---

## Repository Layout

| Path | Role |
|---|---|
| `contracts/` | Machine-checked v1 JSON Schemas (`audit_event`, `decision`, `action_receipt`) + `harness.md` |
| `policy/` | Policy rules (`sandbox.json`) and profile compiler (`profiles/profiles.json`, `compiler.py`) |
| `orchestrator/` | Zero-root Stage-1 Docker driver (`docker_driver.py`), `/proc` attestation (`attest.py`), CLI (`cli.py`) |
| `gateway/` | Hardened LLM Gateway (`server.py`, `store.py`, `contract.py`, `config.json`) + frozen Stage-2 adapters |
| `observe/` & `enforcer/` | SQLite WAL collector (`collector.py`, `wal.py`), decision engine (`decision.py`), scoped `enforcer.py` |
| `export/` | `O_NOFOLLOW`/dirfd tar packager (`packager.py`), risk scanner (`diff_gate.py`), digest-bound `approval.py` |
| `egress/` & `mockllm/` | Optional SSRF-hardened CONNECT egress proxy & deterministic scripted Mock LLM server |
| `benchmark/` & `images/` | Unarmed `S1`–`S4` fixtures, Trust Scorecard, CLI runner, hardened base/verifier/harness Dockerfiles |
| `sensor/` & `lab/` | `runsc` `seccheck` pin/requirements (`sensor/gvisor/`), Linux bubblewrap canary & offline `vm0/` wire codec |
| `tools/` | `wt.py` (worktrees), `incus_lab.sh` (Incus KVM VM), `runsc_preflight.py`, `backlog.py`, `traceability.py` |
| `k8s/` | **[FROZEN]** Stage-2 Kubernetes, Cilium, PostgreSQL, OTel, and gVisor deployment templates |
| `docs/` | Distilled documentation tree (see map below) |

---

## Documentation Map

| Guide | Audience | Purpose |
|---|---|---|
| **[docs/README.md](docs/README.md)** | Agents & Humans | **Start here:** routing map distinguishing `ACTIVE`, `FI`, `REFERENCE`, `FROZEN`, and `ARCHIVE` docs |
| **[docs/ROADMAP.md](docs/ROADMAP.md)** | Agents & Lead | **Sole active tracker:** `M0`–`M4` backlog, flaw register (`F01`–`F12`), and Reality-Reset `P0`–`P3` gates |
| **[docs/architecture.md](docs/architecture.md)** | Agents & Humans | Unified 6-subsystem blueprint, Evidence Barrier, 3-schema audit model (`D56`), and typed `HOLD` recovery |
| **[docs/testing.md](docs/testing.md)** | Agents & Operator | 3-Tier safe testing strategy, Incus KVM lab lifecycle (`tools/incus_lab.sh`), and `M2` 48h `D1` checklist |
| **[docs/harness-benchmark.md](docs/harness-benchmark.md)** | Agents & Humans | Pluggable harness contract (`Pi`, `Hermes`, `AIMO`, `Codex`), `S1`–`S4` suite, verifier, and scorecard |
| **[docs/results/vm-rehearsal-2026-12-15.md](docs/results/vm-rehearsal-2026-12-15.md)** | Agents & Lead | First live dark Incus KVM VM rehearsal log (`P0.1` 7/7, Docker E2E 6/6, `S1`–`S4` findings) |
| **[docs/TEAM.md](docs/TEAM.md)** | Lead & Agents | 4-model multi-agent playbook, Git worktree workflow (`tools/wt.py`), and Reality-Reset guardrails |
| **[docs/fi/README.md](docs/fi/README.md)** | Finnish Readers | Finnish executive overview, copy-paste live runbook, 5-level visual diagrams, security summary & AI leadership study |
| **[docs/audit/README.md](docs/audit/README.md)** | Lead & Auditors | External flagship cold audits (`EXTERNAL-AUDIT-FABLE.md`, `EXTERNAL-AUDIT-CARBON.md`) |
| **[docs/k8s-deployment.md](docs/k8s-deployment.md)** | Future Stage 2 | **[FROZEN FUTURE VISION]** Stage 1 → Stage 2 corporate Kubernetes promotion guide |
| **[docs/archive/README.md](docs/archive/README.md)** | Reference Only | Frozen Phase-0 Finnish traceability baseline (`D1`–`D56`), W01/W02 cards, closed M1 sprint, and pre-audit pack |
| **[AGENTS.md](AGENTS.md)** · **[SECURITY.md](SECURITY.md)** | Everyone | Canonical multi-agent engineering constitution (`I1`–`I10`, §4 Reality-Reset) and security/trust boundaries |
