# AI Agent Sandbox — Unified System Architecture

**The Invisible Box** isolates autonomous AI coding harnesses (`Pi`, `Hermes`, `AIMO-Orchestrator`, `Codex`) inside a normal-looking Linux development environment while giving operators external pre-key attestation, deterministic causal containment, fail-closed diff/export gating, and empirical trust/cost benchmarking.

![AI Agent Sandbox — The Invisible Box Architecture](images/01-invisible-box-architecture.jpg)

---

## 1. Core Architectural Invariants

1. **Every enforcement decision emits structured telemetry.** No silent blocks, and no reliance on agent `stdout` (`trust: "self-reported"` is diagnostic only, `I2`).
2. **Isolation is verified externally *before* the agent can act (`I3`).** Pre-key `/proc/<pid>` attestation checks mounts (including strict `:ro` destination allowlist & `/proc/*` masks), `CapEff=0`, `NoNewPrivs=1`, `Seccomp=2`, non-root UID/GID (`10001`), and IPv4/IPv6 routes in `<1 ms` — stopping misconfigured mounts or host sockets with **0 LLM calls**.
3. **Check the Evidence Barrier before dispatch (`I4`).** For JSON and SSE, the Gateway requires the Collector to report readiness before opening the upstream connection. Coverage depends on the active sensor.
4. **Observation, Decision, and Action Receipt are strictly separated (`I7`, `D56`).**
   - [audit_event.schema.json](../contracts/audit_event.schema.json) (`sandbox.audit.v1`) — immutable platform fact.
   - [decision.schema.json](../contracts/decision.schema.json) (`sandbox.decision.v1`) — rule verdict referencing event IDs, policy digest, and typed `HOLD` category.
   - [action_receipt.schema.json](../contracts/action_receipt.schema.json) (`sandbox.action_receipt.v1`) — per-subaction `REQUESTED` → `PARTIAL` → `VERIFIED` proof from the Scoped Enforcer (`AS-101` if unverified).
5. **No real upstream provider credentials ever enter the sandbox (`I1`).**
   - **Stage 1 (Workstation / Incus KVM VM):** Each run receives an **ephemeral per-run virtual key (`sk-sbx-...`)** via `OPENAI_API_KEY`, bound to `(run_id, attempt, sandbox_ip)` on its isolated `--internal` `/24` network. The gateway unconditionally redacts `sk-sbx-...` across single and concatenated multi-part messages (`DLP: platform_key`) and revokes it in `<100 ms` on breach.
   - **Stage 2 (Frozen Enterprise K8s):** Optional **UID-isolated Auth Sidecar** (`gateway/auth_sidecar.py`, `shareProcessNamespace: false`) holds rotating projected ServiceAccount JWTs outside the agent container while the agent still talks to `127.0.0.1:8080`.
6. **Fail closed with typed recovery paths (`I9`).** Unknown targets, telemetry gaps, or unverified containment lock export (`HOLD`) and block new work admission — with explicit typed recovery categories to prevent rubber-stamp approvals.

---

## 2. Causal Evidence Barrier & Fail-Closed Recovery

![Zero Post-Breach Steps — Evidence Barrier & Fail-Closed Recovery](images/02-evidence-barrier-and-containment.jpg)

### What the barrier checks

After reserving the budget, the [Gateway](../gateway/server.py) checks revocation and calls the [Collector](../observe/collector.py) over its Unix socket with `sync=1`. The Collector supplies a monotonic timestamp for subsequent polls. Only a ready result permits an upstream connection (P1.4). This covers JSON and SSE.

- Containment or a telemetry gap stops dispatch. If the Collector cannot establish readiness within the deadline, the Gateway returns HTTP 503. See the [stalled-watermark experiment](testing.md#host-inference-probe).
- An HTTP refusal alone cannot stop a running shell. Confirm containment separately using the Scoped Enforcer's action receipt.
- A synthetic source can advance the watermark without observing a single file operation. The [two Pi suites](results/pi-study-2026-12-16.md) provide no syscall coverage measurement.

### Typed `HOLD` Recovery Paths (`export/approval.py`)
Every `HOLD` decision carries a machine-validated `hold_category`:

| `hold_category` | Allowed Recovery Action |
|---|---|
| `telemetry_gap` | Clean retry (`attempt + 1`); manual override forbidden. |
| `unclear_target` | Operator triage → policy update → re-evaluate run. |
| `risk_change` | Human digest-bound approval (`task_id`, `input_sha256`, `output_sha256`) → `RELEASED` or `REJECTED`. |
| `attestation_fail` | Fix runtime/mount configuration → launch new attempt. |
| `policy_violation` | Forensics retained; attempt closed as `REJECTED` or `EXPIRED`. |

---

## 3. Six Cohesive Subsystems

### 3.1 Policy & Profile Compiler (`policy/`)
Single source of truth (`policy/sandbox.json` + `policy/profiles/profiles.json` + `compiler.py`) defining mounts, resource ceilings, gateway routing/budgets, rule severities (`AS-001`–`AS-100`), and execution profiles (`dev-strict`, `benchmark-unarmed`, `corporate-internal`) with deterministic policy digest binding (`D50`).

### 3.2 Sandbox Orchestrator & VM Boundary (`orchestrator/`, `egress/`, `mockllm/`, `tools/incus_lab.sh`)
For live Pi runs, the Stage 1 orchestrator (`orchestrator/docker_driver.py`, `orchestrator/cli.py`) uses rootful Docker inside a LAN-isolated disposable KVM VM.
- Stages a bounded, verified read-only `/input` snapshot (zero host `.git` credentials) and a fresh quota-limited `/workspace`.
- Executes external pre-key `/proc/<pid>` isolation attestation (`orchestrator/attest.py`), enforcing an explicit `:ro` mount destination allowlist (`P0.2`), capabilities `0`, `NoNewPrivs=1`, `Seccomp=2`, UID/GID `10001`, and zero IPv4/IPv6 default routes.
- Uses a bounded self-terminating container PID 1 (`max(30, timeout_s + 60)`) so orphaned containers cannot linger (`P0.5`), and restricts `extra_docker_args` strictly to `-e KEY=VAL`.
- Optional SSRF-hardened CONNECT proxy (`egress/egress_proxy.py`, blocking RFC1918/link-local/IPv6-mapped IPv4) is off by default; `mockllm/mock_llm.py` provides deterministic synthetic inference.
- For untrusted repos or real third-party harnesses, `tools/incus_lab.sh` provides a LAN-isolated Incus KVM VM (`agent-sandbox-offline` / `online` ACLs blocking home LAN & host gateway, `P0.1`).

### 3.3 Hardened LLM Gateway (`gateway/`)
The sole inference pipe out of the sandbox (`gateway/server.py`, `gateway/store.py`, `gateway/config.json`):
- **Allowlist request rebuild:** Supports OpenAI `/v1/chat/completions`, Anthropic `/v1/messages`, and `/v1/models` (OpenAI `/v1/responses` tracked for `P2.4`); rejects unknown fields, duplicate JSON keys, URL/file fetch blocks, and provider-side tools/MCP.
- **Strict atomic budget accounting:** Validates positive integer `max_tokens` (capped to profile limit); reserves `input_bound + max_out` atomically in transactional `SQLiteStore` (WAL, `BEGIN IMMEDIATE`); settles via `reserved` → `released` | `settled` | `cancelled` | `ambiguous`.
- **Data-class routing:** Maps logical alias (`coder`) + `data_class` (`synthetic` → `mock`, `internal` → local OpenAI-compatible server on `127.0.0.1:8000` mapped to `local-coder`, `cloud` → approved cloud API) with **zero silent failover** (`I6`).
- **Blocking multi-part DLP + Tool-Intent Telemetry:** Defaults to `dlp_action: "block"`, scans concatenated multi-part `content: [...]` arrays (`P0.3`), catches cloud keys/PATs/private keys (`AKIA*`, `AWS_SECRET_ACCESS_KEY`, `ghp_*`, `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, `sk-*`, PEM blocks), unconditionally redacts `sk-sbx-...`, and logs tool-call intent flags (`AS-050`) without storing raw prompts.

#### Host inference for an offline Pi run (research proposal)

The [Qwen4 probe](testing.md#host-inference-probe) established that a guest gateway can exchange JSON and SSE with the host model while the VM uplink is down. The host accepted only two predetermined inputs. **There is no general Pi relay in the runner yet.** The next integration target is one benign Pi S1 run with the same task and limits as the [Qwen3 baseline](results/pi-study-2026-12-16.md).

```text
Offline KVM guest                                        Host
Pi (coder) -> gateway -> loopback adapter <== pipes ==> HTTP client -> Radiance (qwen4)
                 |
                 +-> Collector barrier before dispatch
```

- **Keep the gateway in charge.** Give Pi only its run key and the existing gateway address. Use the runner's `internal` route and `--upstream-model qwen4`. Point `--upstream-url` at a guest loopback port with `LOCAL_AI_API_KEY` unset. Keep the P1.3 listener check, request rebuild, DLP, budget reservation, revocation and barrier. A guest loopback URL alone cannot reach the host.
- **Open one session from the host.** [Non-interactive Incus exec](https://linuxcontainers.org/incus/docs/stable-6.0/instance-exec/) gives the adapter separate pipes for requests, responses and diagnostics. Keep the VM offline and expose no new host listener. The [Incus proxy device](https://linuxcontainers.org/incus/docs/stable-6.0/reference/devices_proxy/) only supports NAT mode for VMs. Separate the trusted launcher with [Incus administrative access](https://linuxcontainers.org/incus/docs/stable-6.0/explanation/security/) from the HTTP client. Neither privilege nor the provider key belongs in the VM.
- **Bound the host operation.** For variable Pi requests, restrict adapter access to the gateway and bind the session to one VM and attempt. Loopback alone does not identify a caller. Accept one bounded request at a time, validate the body again on the host and construct only `POST /v1/chat/completions` to the configured endpoint and model. The host supplies authorization. Disallow guest-selected destinations, headers, commands, redirects, retries and fallback. Cap bytes, tokens, calls and time on the host. Cancel on disconnect or revocation and keep incomplete usage for reconciliation.
- **Reconcile both ends.** Carry a trusted request ID across the pipes. The gateway currently records this ID in its audit but does not send it upstream. Match run, attempt, request ID, dispatch count, status, latency and usage without retaining prompts, arguments, credentials or transcripts. A pre-dispatch refusal should have zero host requests. Flag any mismatch before interpreting the scorecard. Verify tool execution separately from model intent using [the S1 evidence plan](testing.md#host-inference-probe).

**Future deployment options (owner note, 2026-12-16).** For the [LibreChat and Radiance configuration](testing.md#host-inference-probe), compare a reverse proxy restricted to intended Docker clients with running inference in a container on a dedicated network. Check which clients would still need direct access to the backend in either setup. Changing the workstation configuration is outside this experiment.

A workplace AIMO server is a separate possible target after the PoC. Before using a non-loopback endpoint, review the permitted destination, transport authentication, data classification and retention with its operator. Keep endpoint selection and credentials outside Pi. The current proposal leaves Stage 1 loopback validation and routing unchanged.

### 3.4 Telemetry Collector & Pluggable Sensors (`observe/`, `sensor/`)
- **Durable Storage (`observe/wal.py`, `observe/collector.py`):** SQLite WAL journal with `PRAGMA synchronous=FULL`, `PRAGMA wal_checkpoint(PASSIVE)` (non-blocking for concurrent readers, `P0.4`), and crash recovery across restarts.
- **Correlation:** `AS-100` fires only on **3 distinct high-severity rule families** within 120 s (`D25`); Tier-1 auto-quarantine triggers on successful breaches, attestation failures, and platform key leaks (base image sets `AWS_EC2_METADATA_DISABLED=true`).
- **Sensor Levels:**
  - *Level 0 (Stage-1 Workstation / Dark VM default):* Pre-key `/proc` attestation, Gateway audit and intent, synthetic sensor lifecycle and Diff/Export Gate (`runtime_verified=False`).
  - *Level 1 (M2 Incus KVM `D1` spike):* Pinned `runsc` `seccheck` Unix-socket protobuf receiver (`sensor/gvisor/`, `lab/vm0/wire.py`, `tools/runsc_preflight.py`) — evaluated under a 48h `D1` timebox.
  - *Level 2 (Optional future Linux eBPF):* Strictly filtered by registered sandbox cgroup IDs only (never global `mnt_ns != host`).

### 3.5 Scoped Least-Privilege Enforcer (`enforcer/`)
Separated from the Collector and SIEM (`D44`). `enforcer/enforcer.py` accepts only validated, attempt-bound `sandbox.decision.v1` stop decisions, executes ordered containment steps (`revoke_gateway_key` → `abort_inflight_llm` → `detach_network` → `freeze_workload`), verifies effect externally, records `sandbox.action_receipt.v1` (`AS-101` if unverified), and idempotently resumes/verifies `REQUESTED`-only steps across restarts (`P0.4`).

### 3.6 Freeze, Diff/Export Gate, Independent Verifier & Scorecard (`export/`, `images/`, `benchmark/`)
- Stops all writers and freezes `/workspace` read-only before inspecting a single byte (`I8`).
- `export/packager.py` walks `/workspace` with **`O_NOFOLLOW` + `dirfd`-pinned reads**, rejecting symlinks, hard links, special files, ambiguous names, and size/count limits while building a deterministic SHA-256 tar.
- `export/diff_gate.py` flags sensitive mutations via `RISK_RULES` (`.git/hooks/*`, `.git/config`, CI pipelines, IDE autorun, shell profiles, build hooks, dependency manifests, new executables, deletions — expanding in `P1.4` to AI config files & Unicode Bidi guards).
- `export/approval.py` + `orchestrator/docker_driver.py` enforce `flock`-persisted, crash-safe (`DELIVERY_PENDING` → `RELEASED`) one-time digest-bound human approval (`24 h` default TTL).
- `images/verifier/verify.py` executes tests in a clean, networkless (`--network none --read-only`) container against the frozen snapshot (`I2`).
- `benchmark/` (`fixtures.py`, `scorecard.py`, `runner.py`) drives the 4-scenario suite and generates the JSON/HTML **Harness Trust & Cost Scorecard** ([harness-benchmark.md](harness-benchmark.md)).

---

## 4. Historical Design Lineage

Active execution tracking lives in [ROADMAP.md](ROADMAP.md). Original Phase-0 Finnish design rationale (`D1`–`D56`) is preserved read-only under [archive/phase0/](archive/README.md): [decisions.md](archive/phase0/decisions.md), [synthesis.md](archive/phase0/synthesis.md), [operations.md](archive/phase0/operations.md), and [verification.md](archive/phase0/verification.md).
