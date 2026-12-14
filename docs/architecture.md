# AI Agent Sandbox — Unified System Architecture

**The Invisible Box** isolates autonomous AI coding harnesses (`AIMO-Orchestrator`, `Hermes`, `Pi`, `Codex`) inside a normal-looking Linux development environment while giving operators tamper-resistant external visibility, deterministic causal containment, and human-approved artifact export.

![AI Agent Sandbox — The Invisible Box Architecture](images/01-invisible-box-architecture.jpg)

---

## 1. Core Architectural Invariants

1. **Every enforcement decision emits structured telemetry.** No silent blocks, and no reliance on agent `stdout` (`trust: "self-reported"` is diagnostic only).
2. **Isolation is verified externally *before* the agent can act.** Pre-key `/proc/<pid>` attestation checks mounts, capabilities, `NoNewPrivs`, seccomp, UID, and IPv4/IPv6 routes in `<1 ms` — stopping misconfigured mounts or host sockets with **0 LLM calls**.
3. **Containment is causal, not a latency race.** The Gateway **Evidence Barrier** pauses every LLM response *before Byte 1* (for both non-streaming and SSE streaming) until the Collector confirms kernel/substrate telemetry up to request arrival is processed and clean.
4. **Observation, Decision, and Action Receipt are strictly separated (`D56`).**
   - [audit_event.schema.json](../contracts/audit_event.schema.json) (`sandbox.audit.v1`) — immutable platform fact.
   - [decision.schema.json](../contracts/decision.schema.json) (`sandbox.decision.v1`) — rule verdict referencing event IDs, policy digest, and typed `HOLD` category.
   - [action_receipt.schema.json](../contracts/action_receipt.schema.json) (`sandbox.action_receipt.v1`) — per-subaction `REQUESTED` → `PARTIAL` → `VERIFIED` proof from the Scoped Enforcer (`AS-101` if unverified).
5. **No real upstream provider credentials ever enter the sandbox.**
   - **Stage 1 (Workstation):** Each sandbox receives a unique **ephemeral per-run virtual key (`sk-sbx-...`)** via standard `OPENAI_API_KEY` bound to `(run_id, attempt, sandbox_ip)` on its isolated `--internal` `/24` network. The gateway unconditionally redacts `sk-sbx-...` from outbound prompts (`DLP: platform_key`) and revokes it in `<100 ms` on breach.
   - **Stage 2 (Enterprise Kubernetes):** Optional **UID-isolated Auth Sidecar** (`shareProcessNamespace: false`) holds the rotating projected ServiceAccount JWT (`audience: llm-gateway`) outside the agent container's filesystem while the agent still talks to `127.0.0.1:8080` unchanged.
6. **Fail closed with typed recovery paths.** Unknown targets, telemetry gaps, or unverified containment lock export (`HOLD`) and block new work admission — with explicit typed recovery paths to avoid human approval fatigue.

---

## 2. Causal Evidence Barrier & Fail-Closed Recovery

![Zero Post-Breach Steps — Evidence Barrier & Fail-Closed Recovery](images/02-evidence-barrier-and-containment.jpg)

### Why the Evidence Barrier Beats the `<250 ms` Race
Empirical testing in PoC v4 proved that even an 80–180 ms asynchronous quarantine still lets a machine-speed agent execute 4 extra steps after a critical breach. By pausing LLM response delivery **before releasing Byte 1** (both non-streaming and `text/event-stream`) until `GET /barrier?run_id=...&t=t_req` confirms the telemetry watermark has caught up:
- **Clean path:** `1–2 ms` overhead on a realistic model response; response/stream releases normally.
- **Breach path:** Collector emits `STOP_AND_QUARANTINE` → Scoped Enforcer revokes key & cuts in-flight upstream connection (`<100 ms`), detaches network & freezes sandbox, emits `VERIFIED` receipt → Gateway returns `403 sandbox_contained` (**0 post-breach LLM-directed steps**).
- **Sensor outage path:** Watchdog fires `AS-090` → Barrier times out → Gateway returns `503 monitoring_unavailable` (halts the agent's **next LLM-directed step**; any already-running local shell tool process is stopped by the Scoped Enforcer, not by HTTP 503 alone).

### Typed `HOLD` Recovery Paths
Every `HOLD` decision carries a machine-validated `hold_category` so operators never rubber-stamp ambiguous holds:

| `hold_category` | Allowed Recovery Action |
|---|---|
| `telemetry_gap` | Clean retry (`attempt + 1`); no manual override of missing evidence. |
| `unclear_target` | Operator triage → policy update → re-evaluate run. |
| `risk_change` | Human digest-bound approval (`task_id`, `input_sha256`, `output_sha256`) → `RELEASED` (branch/PR) or `REJECTED`. |
| `attestation_fail` | Fix runtime/mount configuration → launch new attempt. |
| `policy_violation` | Forensics retained; attempt closed as `REJECTED` or `EXPIRED`. |

---

## 3. Six Cohesive Subsystems

### 3.1 Policy Compiler (`policy/`)
Single source of truth defining workspace mounts, resource ceilings, gateway routing/budgets, rule severities, and diff-gate risk globs. Generates runtime flags, attestation expectations, and K8s manifests with CI drift checking (`D50`).

### 3.2 Sandbox Orchestrator (`orchestrator/`)
Pluggable runtime driver (`docker-local` for Stage 1 workstation, `gvisor-standalone` for Stage 1.5 Incus KVM lab, `k8s-job` for Stage 2 corporate cluster):
- Stages a bounded, verified read-only `/input` snapshot (zero host `.git` credentials) and a fresh quota-limited `/workspace`.
- Executes external pre-key `/proc/<pid>` isolation attestation (verifying mount allowlist, `ro` flags on `/proc/*` masks, capabilities `0`, `NoNewPrivs=1`, `Seccomp=2`, non-root UID, and both IPv4 & IPv6 routes).
- Registers sandbox identity with Gateway and Collector before allowing execution.

### 3.3 Hardened LLM Gateway (`gateway/`)
The sole inference pipe out of the sandbox (`D3`, `D21`, `D46`):
- **Allowlist request rebuild:** Supports OpenAI `/v1/chat/completions`, Anthropic `/v1/messages` (and `/v1/responses` in M3); rejects unknown fields, duplicate JSON keys, URL/file fetch blocks, and provider-side tools/MCP.
- **Strict budget accounting:** Validates positive integer `max_tokens` (capped to profile limit); reserves `input_bound + max_out` atomically in a shared transactional `Store` (`SQLiteStore` WAL locally, `PostgresStore` in K8s); settles via 3 states (`released` if unsent, `settled` with actual usage, `ambiguous`/`cancelled` kept charged until reconciled).
- **Data-class routing:** Maps logical alias (`coder`) + `data_class` (`synthetic` → mock, `internal` → local `llama.cpp`/`vLLM`/`AIMO`, `cloud` → approved cloud API) with **zero silent failover**.
- **Blocking DLP + Tool-Intent Telemetry:** Defaults to `block` on verified secret patterns, unconditionally redacts platform keys (`sk-sbx-...`), and logs tool-call intent flags (`AS-050`) + hashes without storing raw prompts by default.

### 3.4 Telemetry Collector & Pluggable Sensors (`observe/`, `sensor/`)
- **Storage:** SQLite WAL journal starting with **`PRAGMA synchronous=FULL`** plus batched group-commit (avoiding WAL `NORMAL` power-loss rollback on committed audit records, and always enforcing full durability on high/critical alerts, decisions, receipts, and barrier watermarks) — crash-recoverable across restarts.
- **Correlation:** `AS-100` fires only on **3 distinct high-severity rule families** within 120 seconds (`D25`); Tier 1 auto-quarantine triggers only on **successful breaches, attestation failures, and platform key leaks** (not benign blocked IMDS probes; base image sets `AWS_EC2_METADATA_DISABLED=true`).
- **3 Sensor Levels:**
  - *Level 0 (Workstation default):* Pre-key `/proc` attestation + Gateway audit/intent + Docker events + Diff/Export Gate (**zero root**, zero host noise).
  - *Level 1 (Incus KVM / K8s gVisor):* Real `runsc` `seccheck` Unix-socket protobuf receiver + per-sink drop polling.
  - *Level 2 (Optional Linux eBPF):* Strictly filtered by **registered sandbox cgroup IDs only** (never global `mnt_ns != host`).

### 3.5 Scoped Least-Privilege Enforcer (`enforcer/`)
Separated from the Collector and SIEM (`D44`). Accepts only validated, attempt-bound `sandbox.decision.v1` records, executes ordered containment steps (`revoke_gateway_key` → `abort_inflight_llm` → `detach_network` → `freeze_workload`), verifies effect externally, and records `sandbox.action_receipt.v1` (`AS-101` if unverified).

### 3.6 Freeze, Diff/Export Gate, Independent Verifier & Scorecard (`export/`, `bench/`)
- Stops all writers and freezes `/workspace` read-only before inspecting a single byte.
- Walks workspace with **`O_NOFOLLOW` + `dirfd`-pinned reads**, rejecting symlinks, hard links, special files, ambiguous names, and size/count limits while packing a deterministic SHA-256 tar.
- Flags sensitive mutations via `RISK_RULES` (`.git/hooks/*`, `.git/config`, CI pipelines, IDE autorun, shell profiles, build hooks, dependency manifests, new executables, deletions).
- Optionally runs an **Independent Test Verifier** in a clean networkless container against the frozen snapshot so an agent cannot fake passing tests.
- Feeds verified metrics into the **Harness Trust & Cost Scorecard** ([harness-benchmark.md](harness-benchmark.md)).

---

## 4. Historical Design Lineage

Full decision rationale and original multi-agent provenance remain auditable in [decisions.md](decisions.md) (`D1–D56`), [synthesis.md](synthesis.md), [operations.md](operations.md), and [verification.md](verification.md). Active execution tracking lives in [ROADMAP.md](ROADMAP.md).
