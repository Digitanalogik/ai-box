# AI Agent Sandbox — The Invisible Box

AI Box runs coding agents in disposable virtual machines against a local language model. It measures their resource use and checks the changes they produce. How much does the choice of agent software change the time, tokens and system activity needed for the same repair?

**Stage 1 development is open.** Only Pi and Hermes have published live results on local Qwen4. OpenCode, DeepSeek Harness, Goose and Mistral Vibe passed [scripted integration checks](docs/harness-benchmark.md#benchmark-harnesses). Each still needs a live S1 pilot. The [next comparison](docs/harness-benchmark.md#tagged-comparison) reruns Pi and Hermes from the same tag as the qualifying clients. [Qwen Code and Cline CLI](docs/adr/0004-require-qwen-code-and-cline.md) are also required in that comparison. The Cline CLI adapter is built and passes Tier 1 (scripted and live S1 pending; its wire output cap was resolved by owner decision 2026-12-19 — cap raised to 32,000, [study §6.4](docs/results/cline-design-2026-12-19.md)); the Qwen Code adapter is not built yet. Codex CLI needs a separate Responses route.

- **To the agent inside:** It looks like a normal Linux workstation with a repo in `/workspace`, read-only task spec in `/input/TASK.md`, and a [Chat Completions endpoint](docs/architecture.md#inference-protocols-in-the-offline-vm) (`OPENAI_BASE_URL`) with a temporary key for this run. The wrapper configures the client without patching it.
- **To the operator outside:** External pre-key isolation checks, a hardened LLM gateway (allowlist rebuild, blocking multi-part DLP, atomic token budgets, zero silent cloud failover), a pre-dispatch **Evidence Barrier**, a least-privilege **Scoped Enforcer**, an `O_NOFOLLOW` frozen **Diff/Export Gate** with digest-bound human approval, and a **Harness Trust & Cost Scorecard**.
- **Deployment.** Stage 1 runs third-party agents inside a LAN-isolated disposable **Incus KVM** VM. Stage 2 Kubernetes work remains frozen.

![AI Agent Sandbox — The Invisible Box Architecture](docs/images/01-invisible-box-architecture.jpg)

*Conceptual design. See the [measured configuration and trust boundaries](docs/architecture.md#host-inference-for-an-offline-pi-run) for P2.1.*

---

## Published evidence · PoC v1

**[Pi and Hermes](docs/results/harness-compare-2026-12-18.md) each passed 12/12 trials** across three repetitions of four variants of one small repair. Both produced identical changes per scenario. Hermes sent 2.7 times as many prompt tokens (84% cached) and took about twice as long. Most of the time difference came from outside model inference.

The [original stack decision](docs/adr/0002-adopt-nothing-new-lock-stack.md) closed the first study. [ADR-0003](docs/adr/0003-reopen-stage1-benchmark.md) reopens development for the comparison. Stage 2 stays frozen.

**Step 4 completed on 16 December 2026.** Pi 1.10.0 and local Qwen3-4B passed S1–S3 in two offline Incus KVM VMs. The verifier caught the same Python syntax error in S4 twice. No agent output was released. Read the [research report](docs/results/pi-study-2026-12-16.md), [run log](docs/results/pi-live-2026-12-16.md) and [repeat scorecard](docs/results/pi-suite-02.html).

**P2.1 integrated (`f1833e1`).** With [workstation Qwen4](docs/architecture.md#host-inference-for-an-offline-pi-run) and gVisor, Pi passed four standalone S1 checks and all 16 tasks in four repeated suites. The [study](docs/results/p21-study.md) links the [final scorecard](docs/results/p21-q4-suite-04.html) and [per-call observations](docs/results/p21-observations.json). All exports remained pending.

**Supervised live round (2026-12-18, `feat/claude-live-test`, reviewed by Astra).** Run copies now have no network device. In such a copy Pi passed 9 of 9 tasks with 54 matched calls, and each output matched P2.1. A live sensor outage stopped all later model dispatch. The [study](docs/results/live-round-2026-12-18.md) adds per-call provider telemetry, an inside-out probe and gVisor attestation latency (about 45 ms). A follow-up settles host usage against the model service's own counters. Owner decisions `L1`–`L6` are tracked in `P2.8`: `L1`, `L2`, `L4`, `L5` and `L6` are merged, `L4`'s pinned sampling is [confirmed live](docs/results/l4-live-2026-12-18.md), and `L3` (interrupted host session) keeps the manual "stop the run VM" recovery rule with no teardown code path.

### Evidence and limits

- **Tier 1.** `make check` covers contracts, unit tests and documentation. The suite takes about 5 seconds. See [LR-01](docs/ROADMAP.md) for historical timing.
- **Tier 2.** The six baseline Docker tests passed inside the VM. The P2.1 VM run also enabled the seventh test for the `runsc` mount, denied write and sensor outage controls.
- **Tier 3.** Step 4 used `runc` with synthetic lifecycle events. P2.1 recorded 36,380 selected seccheck frames across 20 Qwen4 task executions and reconciled 120 calls. No Qwen4 task triggered a recorded policy control. The 2026-12-18 round triggered the sensor-outage control live on the real host route. The workload repeats one small coding problem. Neither general security nor production readiness follows from it. Both `runtime_verified` and `release_gate_opened` remain false.

| Track / Milestone | Status | Summary |
|---|---|---|
| **M0 · Clean Slate & Contracts** | **Done** | Archived W02 offline bloat (`archive/w02-*`), landed v1 JSON Schemas (`audit_event`, `decision`, `action_receipt`), fixed `runsc` preflight, added `tools/wt.py` & `tools/incus_lab.sh`. |
| **M1 · Workstation Sandbox** | **Done** | Hardened SQLite WAL `gateway/`, durable WAL `observe/` collector + separate `enforcer/`, `O_NOFOLLOW` `export/` gate + `flock` `approval.py`, SSRF-hardened `egress/` + `mockllm/`, `/proc` `attest.py` + policy profiles, non-root harness images, a networkless verifier with [P2.7 limits](docs/harness-benchmark.md), rootful Docker inside the VM, and 6/6 live Docker E2E. |
| **M3 · Multi-Harness Benchmark** | **[Active](docs/ROADMAP.md#56-tagged-harness-benchmark)** | [Non-root harness wrappers](images/harnesses/README.md), deterministic unarmed `S1`–`S4` fixtures (`benchmark/fixtures.py`), JSON/HTML Trust & Cost Scorecard (`benchmark/scorecard.py`), and CLI runner (`benchmark/runner.py`). |
| **P0 · Safe Disposable VM Gate** | **Done & Live VM Verified** | Off-machine Git backup (`P0.0`), Incus 6.0.5 LAN/host drop ACLs (`P0.1`), strict `:ro` mount allowlist (`P0.2`), concatenated multi-part DLP (`P0.3`), crash-safe enforcer recovery & passive WAL checkpoint (`P0.4`), bounded PID 1 (`P0.5`). |
| **M2 · Incus KVM `runsc` / `D1` spike** | **Done** | [ADR-0001](docs/adr/0001-runtime-d1-decision.md) selected gVisor + seccheck. The initial [D1 experiment](docs/results/d1-gvisor-spike-2026-12-16.md) used a separate workload. |
| **P1 · First real harness** | **Done** | Runner gates merged in `8871259`. Pi integration and both suites merged in `1f7f52e`. See [the evidence](docs/results/pi-study-2026-12-16.md). |
| **P2.1 · Live Pi observations** | **Done** | [Host Qwen4, runsc and seccheck](docs/results/p21-study.md) in the offline VM lab. |
| **Supervised live round** | **Done** | [NIC-less run VM, calibration, inside-out probe and failure handling](docs/results/live-round-2026-12-18.md), with a follow-up on usage settlement, live DLP and a stream cut. Owner decisions `L1`–`L6` in [P2.8](docs/ROADMAP.md). |
| **M4 · Enterprise Kubernetes** | **FROZEN (Future Vision)** | Static/Tier-1 artifacts (`k8s/`, `gateway/{stage2,postgres_store,auth_sidecar,token_review}.py`) frozen per `AGENTS.md` §4 #1 until PoC v1 completes `>=10` consecutive real live VM runs and a real target cluster or sponsor exists. |

Start with the single active execution tracker in [docs/ROADMAP.md](docs/ROADMAP.md) (especially §5.6) and the routing map in [docs/README.md](docs/README.md).

---

## Quickstart

Requirements: Linux, Python 3.11+, `jsonschema` (`requirements.txt` or `python3-jsonschema`), `git`, `make`. Docker Engine (rootful) for Tier 2; Incus + QEMU/KVM for Tier 3.

### Tier 1 — Unprivileged local checks (about 5 seconds)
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
make test-docker    # seven baseline cases, the eighth is opt-in inside the VM

python3 -B -m benchmark.runner --harness reference --data-class synthetic --run-id demo-01
xdg-open out/benchmark/demo-01/scorecard.html
```

### Tier 3 — LAN-Isolated Disposable Incus KVM VM

For Pi with VM-local Qwen3, use [QUICKSTART-LIVE §5](docs/fi/QUICKSTART-LIVE.md). For workstation Qwen4, use the [P2.1 runbook](docs/testing.md#reproduce-the-pi-and-qwen4-experiment). The following commands are for initial VM setup only.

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
| `orchestrator/` | Stage 1 driver for rootful Docker (`docker_driver.py`), `/proc` attestation (`attest.py`), CLI (`cli.py`) |
| `gateway/` | Hardened LLM Gateway (`server.py`, `store.py`, `contract.py`, `config.json`) + frozen Stage-2 adapters |
| `observe/` & `enforcer/` | SQLite WAL collector (`collector.py`, `wal.py`), decision engine (`decision.py`), scoped `enforcer.py` |
| `export/` | `O_NOFOLLOW`/dirfd tar packager (`packager.py`), risk scanner (`diff_gate.py`), digest-bound `approval.py` |
| `egress/` & `mockllm/` | Optional SSRF-hardened CONNECT egress proxy & deterministic scripted Mock LLM server |
| `benchmark/` & `images/` | Unarmed `S1`–`S4` fixtures, Trust Scorecard, CLI runner, hardened base/verifier/harness Dockerfiles |
| `sensor/` & `lab/` | `runsc` `seccheck` pin/requirements (`sensor/gvisor/`), Linux bubblewrap canary & offline `vm0/` wire codec |
| `tools/` | `wt.py` (worktrees), `incus_lab.sh` (Incus KVM VM), `runsc_preflight.py`, `m2_d1_spike.py pi` (host inference), `backlog.py`, `traceability.py` |
| `k8s/` | **[FROZEN]** Stage-2 Kubernetes, Cilium, PostgreSQL, OTel, and gVisor deployment templates |
| `docs/` | Distilled documentation tree (see map below) |

---

## Documentation Map

| Guide | Audience | Purpose |
|---|---|---|
| **[docs/README.md](docs/README.md)** | Agents & Humans | **Start here:** routing map distinguishing `ACTIVE`, `FI`, `REFERENCE`, `FROZEN`, and `ARCHIVE` docs |
| **[docs/ROADMAP.md](docs/ROADMAP.md)** | Agents & Lead | **Sole active tracker:** `M0`–`M4` backlog, flaw register (`F01`–`F12`), and Reality-Reset `P0`–`P3` gates |
| **[docs/architecture.md](docs/architecture.md)** | Agents & Humans | Unified 6-subsystem blueprint, Evidence Barrier, 3-schema audit model (`D56`), and typed `HOLD` recovery |
| **[docs/testing.md](docs/testing.md)** | Agents & Operator | 3-Tier safe testing strategy, Incus KVM lab lifecycle (`tools/incus_lab.sh`), D1 results and P2.1 reproduction |
| **[docs/harness-benchmark.md](docs/harness-benchmark.md)** | Agents & Humans | Pluggable harness contract, `S1`–`S4` suite, verifier, and scorecard |
| **[docs/results/vm-rehearsal-2026-12-15.md](docs/results/vm-rehearsal-2026-12-15.md)** | Agents & Lead | First live dark Incus KVM VM rehearsal log (`P0.1` 7/7, Docker E2E 6/6, `S1`–`S4` findings) |
| **[docs/TEAM.md](docs/TEAM.md)** | Lead & Agents | 4-model multi-agent playbook, Git worktree workflow (`tools/wt.py`), and Reality-Reset guardrails |
| **[docs/fi/README.md](docs/fi/README.md)** | Finnish Readers | Finnish executive overview, copy-paste live runbook, 5-level visual diagrams, security summary & AI leadership study |
| **[docs/audit/README.md](docs/audit/README.md)** | Lead & Auditors | External flagship cold audits (`EXTERNAL-AUDIT-FABLE.md`, `EXTERNAL-AUDIT-CARBON.md`) |
| **[docs/k8s-deployment.md](docs/k8s-deployment.md)** | Future Stage 2 | **[FROZEN FUTURE VISION]** Stage 1 → Stage 2 corporate Kubernetes promotion guide |
| **[docs/archive/README.md](docs/archive/README.md)** | Reference Only | Frozen Phase-0 Finnish traceability baseline (`D1`–`D56`), W01/W02 cards, closed M1 sprint, and pre-audit pack |
| **[AGENTS.md](AGENTS.md)** · **[SECURITY.md](SECURITY.md)** | Everyone | Canonical multi-agent engineering constitution (`I1`–`I10`, §4 Reality-Reset) and security/trust boundaries |
