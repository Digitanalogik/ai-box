# AI Agent Sandbox — Unified System Architecture

**The Invisible Box** runs coding agents in a disposable VM and measures their work through the gateway, sensors and frozen output. [Step 4](results/pi-study-2026-12-16.md) demonstrated Pi with a VM-local model. [P2.1](results/p21-study.md) added selected gVisor observations and an [experimental session to the workstation model](#host-inference-for-an-offline-pi-run). The illustrations show design goals. The studies define the evidence and its limits.

![AI Agent Sandbox — The Invisible Box Architecture](images/01-invisible-box-architecture.jpg)

*Design picture, AI-generated. It also shows parts that were never built or are frozen, such as PostgreSQL, the Kubernetes sidecar and OTel/SIEM, and two figures that were not measured: `0.4ms` for the check before the key and `<100ms` for revocation. Measured, the check takes about 1 ms with runc and about 45 ms with gVisor ([data](results/attest-latency-2026-12-17.md)).*

---

## 1. Core Architectural Invariants

1. **Record and reconcile enforcement decisions.** Compare expected events to the actual Gateway audit, Collector decisions and Enforcer receipts. Agent `stdout` is diagnostic only (`I2`).
2. **Check isolation before key issuance (`I3`).** The orchestrator checks mounts, credentials, capabilities, seccomp and routes. The source of process information depends on the runtime (§3.2).
3. **Check the Evidence Barrier before dispatch (`I4`).** For JSON and SSE, the Gateway requires the Collector to report readiness before opening the upstream connection. Coverage depends on the active sensor.
4. **Observation, Decision, and Action Receipt are strictly separated (`I7`, `D56`).**
   - [audit_event.schema.json](../contracts/audit_event.schema.json) (`sandbox.audit.v1`) — immutable platform fact.
   - [decision.schema.json](../contracts/decision.schema.json) (`sandbox.decision.v1`) — rule verdict referencing event IDs, policy digest, and typed `HOLD` category.
   - [action_receipt.schema.json](../contracts/action_receipt.schema.json) (`sandbox.action_receipt.v1`) — per-subaction `REQUESTED` → `PARTIAL` → `VERIFIED` proof from the Scoped Enforcer (`AS-101` if unverified).
5. **No real upstream provider credentials ever enter the sandbox (`I1`).**
   - **Stage 1 (Workstation / Incus KVM VM).** Each run receives an ephemeral virtual key via `OPENAI_API_KEY`, bound to `(run_id, attempt, sandbox_ip)` on its isolated Docker network. The Gateway redacts platform keys across single and concatenated message parts and supports revocation. Measure revocation time separately from the barrier.
   - **Stage 2 (Frozen Enterprise K8s):** Optional **UID-isolated Auth Sidecar** (`gateway/auth_sidecar.py`, `shareProcessNamespace: false`) holds rotating projected ServiceAccount JWTs outside the agent container while the agent still talks to `127.0.0.1:8080`.
6. **Fail closed with typed recovery paths (`I9`).** Unknown targets, telemetry gaps, or unverified containment lock export (`HOLD`) and block new work admission — with explicit typed recovery categories to prevent rubber-stamp approvals.

---

## 2. Causal Evidence Barrier & Fail-Closed Recovery

![Evidence Barrier and containment design objectives](images/02-evidence-barrier-and-containment.jpg)

### What the barrier checks

After reserving the budget, the [Gateway](../gateway/server.py) checks revocation and calls the [Collector](../observe/collector.py) over its Unix socket with `sync=1`. The Collector supplies a monotonic timestamp for subsequent polls. Only a ready result permits an upstream connection (P1.4). This covers JSON and SSE.

- Containment or a telemetry gap stops dispatch. If the Collector cannot establish readiness within the deadline, the Gateway returns HTTP 503. See the [stalled-watermark experiment](testing.md#host-inference-probe).
- An HTTP refusal alone cannot stop a running shell. Confirm containment separately using the Scoped Enforcer's action receipt.
- A synthetic source can advance the watermark without observing a single file operation. The [two Step 4 suites](results/pi-study-2026-12-16.md) used this source. In [P2.1](results/p21-study.md), receiver progress does not establish a producer-side fence. A successful barrier check cannot guarantee zero subsequent agent steps.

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
For live harness runs, the Stage 1 orchestrator (`orchestrator/docker_driver.py`, `orchestrator/cli.py`) uses rootful Docker inside a LAN-isolated disposable KVM VM.
- Stages a bounded, verified read-only `/input` snapshot (zero host `.git` credentials) and a fresh `/workspace` with a size monitor.
- With `runc`, [attestation](../orchestrator/attest.py) examines the container process through VM procfs. With `runsc`, Docker reports the [gVisor Sentry](https://gvisor.dev/docs/architecture_guide/intro/). The orchestrator also uses a trusted static probe via `runsc exec --exec-fd` to examine virtual PID 1 (§3.4). Checks include the read-only mount allowlist, protected proc paths, `CapEff=0`, `NoNewPrivs=1`, `Seccomp=2`, UID/GID 10001 and IPv4/IPv6 default routes.
- Uses a bounded self-terminating container PID 1 (`max(30, timeout_s + 60)`) so orphaned containers cannot linger (`P0.5`), and restricts `extra_docker_args` strictly to `-e KEY=VAL`.
- Optional SSRF-hardened CONNECT proxy (`egress/egress_proxy.py`, blocking RFC1918/link-local/IPv6-mapped IPv4) is off by default; `mockllm/mock_llm.py` provides deterministic synthetic inference.
- For untrusted repos or real third-party harnesses, `tools/incus_lab.sh` provides a LAN-isolated Incus KVM VM (`agent-sandbox-offline` / `online` ACLs blocking home LAN & host gateway, `P0.1`).

**Run lifecycle (M3.17).** The [driver](../orchestrator/docker_driver.py) attests the held container and registers monitoring before issuing a key. It revokes access and freezes writers before inspection. Its `ExitStack` runs the remaining cleanup callbacks even if container removal raises. Staging and report writers use [`pin_directory`](../orchestrator/paths.py) to reject symlinks at every directory component, including existing ancestors.

### 3.3 Hardened LLM Gateway (`gateway/`)
The sole inference pipe out of the sandbox (`gateway/server.py`, `gateway/store.py`, `gateway/config.json`):
- **Request validation.** The gateway serves `/v1/models` and rebuilds allowed Chat Completions, Responses, Messages and Gemini (`gateway/gemini.py`) requests. It rejects unknown fields, duplicate JSON keys, URL/file fetch blocks and provider-side tools/MCP.
- **Budget and delivery.** The gateway rejects explicit `max_tokens` values outside the positive integer range allowed by the profile. It reserves `input_bound + max_out` atomically in [SQLiteStore](../gateway/store.py) (WAL, `BEGIN IMMEDIATE`) before the barrier. A failed send may have reached the provider. An unused reservation can be `released`, while an unresolved send stays charged as `ambiguous`. On success, the gateway audits and settles the call, then checks revocation again before sending JSON headers or the SSE terminator.
- **Data-class routing:** Maps logical alias (`coder`) + `data_class` (`synthetic` → `mock`, `internal` → local OpenAI-compatible server on `127.0.0.1:8000` mapped to `local-coder`, `cloud` → approved cloud API) with **zero silent failover** (`I6`).
- **Blocking multi-part DLP + Tool-Intent Telemetry:** Defaults to `dlp_action: "block"`. Scans every text of a request, the parts of each message as one text (`P0.3` / `AUD-01`) and the texts of the whole conversation as one (with and without intervening thoughts/signatures), so a secret split over two messages, two tool results or the system prompt and the first message is found on all four routes. Catches cloud keys/PATs/private keys (`AKIA*`, `AWS_SECRET_ACCESS_KEY`, `ghp_*`, `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, `sk-*`, PEM blocks), unconditionally redacts `sk-sbx-...`, and logs tool-call intent flags (`AS-050`) without storing raw prompts. Allowed calls also record the upstream's finish reasons, reasoning and cached tokens, server timings and fingerprint, never content.

#### Inference protocols in the offline VM

The [Radiance 2.5.0 guide](https://codeberg.org/StillDeadcode/radiance/src/tag/v2.5.0/docs/GUIDE.md#L171-L172) lists three inference APIs. Each needs a validated path through both the [gateway](../gateway/server.py) and the [VM adapter and host relay](../tools/m2_d1_spike.py).

| API | Gateway | Qwen4 route through the offline VM |
|---|---|---|
| `/v1/chat/completions` | `rebuild_openai` | Accepted by the lab socket and host. All eight Chat clients ran live in LB1 and the [Pi/Hermes comparison](results/harness-compare-2026-12-18.md). |
| `/v1/responses` | `rebuild_responses` validates the observed stateless subset | Accepted by the lab socket and host for Codex CLI 0.179.0 (`feat/adapter-codex`, `7e9e2e3`). Piloted live on `qwen4:low` S1–S5 (`5/5`, `35/35` settled calls, `0` dropped `seccheck` frames; [Codex study](results/codex-responses-2026-12-21.md)). `qwen38` rejects Codex's `instructions` + `developer` shape at its Jinja template (HTTP 400). `runtime_verified=false`; the live DLP, outage and cut-stream controls held on 2026-12-22 ([data](results/cc-controls.json)). Grok Build 2.0.25 uses this route too ([ADR-0014](adr/0014-grok-build-over-responses.md)) and ran all ten tasks of LB2 on it, three times each, on `qwen4:high` ([study](results/grok-build-lb2-study-2026-12-24.md)). |
| `/v1/messages` | `rebuild_anthropic` validates a stateless subset that covers the recorded requests of Claude Code 2.1.355, and refuses the rest | Accepted by the lab socket and host for Claude Code, in bare and normal mode. Ran the full matrix live: 180 tasks on `qwen4` and `qwen38` at three thinking levels each, 1,449 settled calls, and all four failure controls ([study](results/claude-code-study-2026-12-22.md)). `runtime_verified=false`. |
| `/v1beta/models/<model>:streamGenerateContent?alt=sse` | `gateway/gemini.py::rebuild_gemini` validates the stateless streaming `streamGenerateContent` subset for Antigravity (`agy` 1.6.2), clamps its fixed 65,536 `maxOutputTokens` to the profile cap, and refuses `:generateContent`, query-param keys, media, mixed turns, and provider-side tools | Accepted by the lab socket and host for Antigravity (`antigravity`, [ADR-0010](adr/0010-antigravity-gemini-route.md)). Neither Radiance 2.5.0 nor 2.11.0 exposes a Gemini endpoint, so the host relay translates validated requests and SSE responses to and from `/v1/chat/completions` via `tools/gemini_bridge.py` with exact `/metrics` settlement. Report results separately as bridged compatibility evidence; `runtime_verified=false`. |

**One name per protocol.** Each client names its protocol in the [registry](../images/harnesses/registry.py): `chat`, `responses`, `messages` or `gemini`. The host relay has one table row for each (`WIRES` in [m2_d1_spike.py](../tools/m2_d1_spike.py)): path, request builder, ledger record, usage reader and optional host-side stream translator (`ChatToGeminiStream`). The shared checks run once for all of them, and a protocol adds only its own field names. A client that uses another protocol's path fails closed.

**Claude Code over Messages (M3.8, M3.9).** The [wrapper](../images/harnesses/README.md#claude-code-m39) points `ANTHROPIC_BASE_URL` at the gateway and uses the neutral alias `coder`, which leaves the choice of the model to the operator. This is not a blind test. The reply names the model, and [Claude Code changes its requests](https://code.claude.com/docs/en/llm-gateway-protocol) for a model it does not know. The gateway accepts four things that Chat does not have: the query `?beta=true` on this path only, `metadata.user_id` (checked, then dropped), `thinking: adaptive`, and text reminders with the role `system` between the turns. The host sets the thinking level as `output_config.effort`. On this API `input_tokens` leaves out cached tokens, so the gateway and the relay add them before charging the budget. [Anthropic does not support routing Claude Code to non-Claude models](https://code.claude.com/docs/en/llm-gateway). Report every result separately as client compatibility evidence. The [study](results/claude-code-study-2026-12-22.md#5-architecture-before-and-after) compares the design before and after.

#### Host inference for an offline Pi run

**Implemented for the single-workstation lab.** The [fixed-input probe](testing.md#host-inference-probe) exercised two preselected requests. The [P2.1 experiment](results/p21-study.md) then ran Pi with real, variable prompts on four S1 runs and four S1–S4 suites. Each invocation used a fresh session. The [Finnish diagrams](fi/KAAVIOT.md) show both the connection and the order of checks.

```text
Offline Incus KVM VM                                            Workstation
Pi (coder) <-> Gateway <-> model.sock <-> adapter <== pipes ==> client <-> Radiance (qwen4)
                  |                              incus exec -T     |
                  +-> Collector before dispatch                    +-- adds authorization
```

1. **Start on the workstation.** [`run_pi`](../tools/m2_d1_spike.py) reads the named instance from the Incus API. It refuses anything but a running ephemeral VM whose devices are the root disk and masked entries, without `raw.*` settings. The run copy therefore has no network device. The client then starts [non-interactive Incus exec](https://linuxcontainers.org/incus/docs/stable-6.0/instance-exec/) in a fixed guest directory. Its child receives an allowlisted environment without the provider key. The guest runs `_pi_guest` and creates a temporary Unix socket outside the agent's mounts. The session adds no host listener, guest network or general TCP forward. It ends with the run.
2. **Authorize in the VM.** The [driver](../orchestrator/docker_driver.py) selects this route for `internal`, `qwen4` and seccheck, with one request in flight per key, or two for Grok Build ([ADR-0013](adr/0013-own-limits-for-grok-build.md)). Pi sees `coder`, the internal Gateway and a revocable run key. The [Gateway](../gateway/server.py) validates the request, checks DLP, reserves budget and requires the Collector barrier before opening the Unix connection. The adapter sends a task ID, request ID, body length and body on stdout. Prompts can include workspace data. Pattern matching alone cannot classify all sensitive content.
3. **Constrain the host call.** The client checks the scenario IDs derived from the run ID, request ID uniqueness and size. It rebuilds and scans the body again. It allows only the model that the operator chose and adds authorization to a fixed `POST` on `http://127.0.0.1:8000`, with the path of the client's protocol. No guest-supplied destination or provider headers, redirects, automatic retries or cloud fallback. The host allows one exchange at a time. A second request waits in the adapter, which drops it if the gateway has closed it by then. The [standard task budgets](harness-benchmark.md#controls-and-schedule) default to 32 calls and 200,000 tokens per scenario. The [size limits](../gateway/config.json) are 1 MiB per request and 4 MiB per response.
4. **Return and reconcile.** JSON or SSE chunks return on stdin. The client checks cancellation during streaming and requires complete usage. An interruption can leave actual provider usage unresolved. At session end, `matched=true` requires a successful guest exit and identical nonempty ordered lists of scenario, request ID digest prefix and input/output tokens. The [measurements](results/p21-observations.json) reconcile 120 calls and 223,735 tokens. A mismatch fails the host command even if the guest wrote a scorecard. Check both artifacts. The host output also keeps what the provider reported per call, the request's sampling fields and the service's model and counter readings per session ([calibration](results/live-round-2026-12-18.md#what-a-call-costs-and-where-the-time-goes)). The match cannot authorize export or authenticate the guest, the barrier decision or model weights.

#### Trust assumptions and proposed next steps

The current scope is small synthetic fixtures in an operator-prepared VM without a network device. NIC-less is not channel-less: any VM process can open a vsock connection to the host's Incus listener. Without the agent's root-only certificate, incusd answers 401, and the guest API socket is root-only ([follow-up](results/live-round-2026-12-18.md#the-outer-boundary-needs-root)). Inside gVisor the seccomp profile refuses `AF_VSOCK`. The launcher trusts the Incus guest agent, deployed control plane and operator checks in the [runbook](testing.md#reproduce-the-pi-and-qwen4-experiment). The admission check establishes the instance's lifecycle and devices, not the guest's contents. The same account can use the provider credential and has [Incus administrative access](https://linuxcontainers.org/incus/docs/stable-6.0/explanation/security/). The latter requires root-level trust ([C3](ROADMAP.md#open-work)).

| Before widening the scope | Proposed design and acceptance check |
|---|---|
| Separate host privileges | Keep VM management with a small launcher that never receives the API key. Give an unprivileged model client only the session pipes and a scoped provider credential. Verify that the client cannot manage Incus and that the guest never receives the credential. |
| Check each session | **Partly done.** The client admits only a running ephemeral VM with a root disk and masked devices. Still open: an approved build from a golden snapshot ([C5](ROADMAP.md#open-work)) and recording the barrier decision against the request ID. |
| Check failure handling | **Partly done ([2026-12-18](results/live-round-2026-12-18.md#failure-handling)).** A live sensor outage refused every later request before dispatch, and the host saw no further POST. After an interrupted host session the guest control plane dies without teardown, and the sandbox runs until its PID 1 bound (`L3`). A provider stream cut mid-response ends the session the same way. The host keeps its ledger and settles it against the model service's own counters, which record the cut call's tokens ([follow-up](results/live-round-2026-12-18.md#a-provider-stream-cut-mid-response)). Treat any unsettled session as an incomplete experiment and withhold the result from release. |
| Agree on data handling | Limit allowed source material, control prompt logging and retention at the model service, and verify that the evidence contains only permitted metadata. Review these limits before introducing project code or a workplace AIMO endpoint. |

**Radiance and LibreChat.** During the [host probe](testing.md#host-inference-probe), Radiance was bound to `0.0.0.0:8000` for Docker-based LibreChat. Calling loopback leaves the [IPv4 wildcard binding](https://man7.org/linux/man-pages/man7/ip.7.html) unchanged. The P1.3 check in the guest sees guest listeners only. LAN reachability was not tested. No host configuration was changed. A later deployment could restrict the backend to loopback with an explicitly scoped proxy for Docker clients or put inference on a dedicated container network. Verify access for each intended client and exclude direct access to the backend. A workplace AIMO server would require a separately approved destination, authenticated transport and data handling policy. The lab route remains fixed to loopback.

### 3.4 Telemetry Collector & Pluggable Sensors (`observe/`, `sensor/`)
- **Durable Storage (`observe/wal.py`, `observe/collector.py`):** SQLite WAL journal with `PRAGMA synchronous=FULL`, `PRAGMA wal_checkpoint(PASSIVE)` (non-blocking for concurrent readers, `P0.4`), and crash recovery across restarts.
- **Correlation:** `AS-100` fires only on **3 distinct high-severity rule families** within 120 s (`D25`); Tier-1 auto-quarantine triggers on successful breaches, attestation failures, and platform key leaks (base image sets `AWS_EC2_METADATA_DISABLED=true`).
- **Sensor Levels:**
  - *Level 0 (Stage-1 Workstation / Dark VM default):* Pre-key `/proc` attestation, Gateway audit and intent, synthetic sensor lifecycle and Diff/Export Gate (`runtime_verified=False`).
  - *Level 1 (P2.1 live Pi):* Before issuing a key, the external static witness reads virtual PID 1 via a trusted executable descriptor. The orchestrator checks virtual mounts, effective access to protected proc paths, credentials, capabilities, seccomp and routes against the paused runtime and Docker configuration. Seccheck attaches to the paused container before the harness starts. The receiver advances on observed queue drain and checks drops again while frozen. No Sentry-side causal fence is claimed. See [what the live trace can establish](#what-the-live-trace-can-establish) before interpreting counters.
  - *Earlier M2 Incus KVM `D1` spike:* Pinned `runsc` `seccheck` Unix-socket protobuf receiver (`sensor/gvisor/`, `lab/vm0/wire.py`, `tools/runsc_preflight.py`) — evaluated under a 48h `D1` timebox.
  - *Level 2 (Optional future Linux eBPF):* Strictly filtered by registered sandbox cgroup IDs only (never global `mnt_ns != host`).

#### What the live trace can establish

In the offline Pi lab, **isolation and observation answer different questions**. Pre-key checks examine the sandbox configuration. The gateway decides which requests may leave for the model. The frozen diff shows what remains for export. The trace adds evidence of actions during the run, including failed attempts that leave no diff. A gap in that history limits behavioral comparisons even when a control worked.

For `runsc_seccheck` on [the pinned build](../sensor/gvisor/pinned.json) (`release-20261207.4`), the [receiver](../sensor/gvisor/seccheck_receiver.py) subscribes to seven syscall exits — `openat`, `read`, `write`, `socket`, `connect`, `execve` and `execveat`. Other syscalls leave no frame, for example `open`, `creat` and `openat2`, `sendto` or `sendmsg` without `connect`, and `pread`, `readv` or `mmap` reads. A process can choose them, so a missing count is not a missing action. The scorecard retains container-wide counts by class, without raw arguments, paths, addresses or a sequence tying a syscall to a model turn. `synthetic_stub` supplies no such observations.

| L5 limit | What the [live probe](results/lr-box-probe.json) and [frame checks](../reviews/0fc7bc0-live/README.md) showed | How to interpret the evidence |
|---|---|---|
| Exec result | The probe reported `ENOENT` for `curl` and success for `true`. Both produced a count of one. Even the raw and typed exits for a failed `execve` showed errno zero. | Read `exec_*` as attempts by basename, with unlisted names grouped under `exec_other`. A tool proposal, an exec attempt, the identity of the loaded binary and a completed command are separate claims. |
| Connection completion | The gateway host on another port counted as `connect_gateway_host`. The nonblocking call returned `EINPROGRESS`. The later refusal appears only in the probe's own report. | `connect_in_progress` is a total across destinations. A class-specific `_errors` count records an immediate error. Missing errors leave the final outcome unresolved. Use gateway and host records for model dispatch. These counters cannot establish packet delivery. |
| Filtering before tracing | The probe requested `socket(AF_VSOCK)` and reported `EPERM`. The OCI seccomp filter acts before the trace point. No frame appeared. The same probe did record `socket_packet_errors`. | A blocked operation can be invisible even on a healthy stream. Zero `socket_vsock` gives no count of attempts and cannot verify that the filter is active. Check isolation separately (§3.2). |
| File permission checks and AS-001 | For UID 10001, file permissions can deny a write before the read-only mount check. The probe reported `EACCES` under `/etc` and on `/input/TASK.md`. Only the latter triggered AS-001. | This is a receiver classification limit. For write-mode `openat`, the receiver emits `write_denied` on `EROFS` or on `EACCES` for the exact path `/input/TASK.md`. Other failures contribute to `openat_errors`, which also includes ordinary failed lookups. The total cannot identify protected writes. |

The [probe source](../tools/box_probe.py) sets 19 minimum counts and checks the known vsock absence separately. All 19 passed with `telemetry_complete=true` and only AS-001 in the Collector. These selected cases give no denominator for overall coverage. The probe's own errno reports are diagnostic only. Zero drops and decode errors describe delivery of emitted frames. They say nothing about events the Sentry never emitted or outcomes the selected exits cannot report. An actual interruption of the stream is a separate failure ([AS-090 example](harness-benchmark.md#reading-a-verdict-with-partial-telemetry)).

### 3.5 Scoped Least-Privilege Enforcer (`enforcer/`)
Separated from the Collector and SIEM (`D44`). `enforcer/enforcer.py` accepts only validated, attempt-bound `sandbox.decision.v1` stop decisions, executes ordered containment steps (`revoke_gateway_key` → `abort_inflight_llm` → `detach_network` → `freeze_workload`), verifies effect externally, records `sandbox.action_receipt.v1` (`AS-101` if unverified), and idempotently resumes/verifies `REQUESTED`-only steps across restarts (`P0.4`).

### 3.6 Freeze, Diff/Export Gate, Independent Verifier & Scorecard (`export/`, `images/`, `benchmark/`)
- The caller must keep all workspace writers stopped throughout inspection and packaging (`I8`). In `orchestrator/docker_driver.py`, `revoke_and_freeze()` checks Docker state via `_ensure_frozen()`. Only a paused or stopped container can proceed to `inspect_and_record()`, which scans the diff and calls `packager.pack()`.
- `_read_pinned()` compares file metadata and checks the end of the file. Those checks alone cannot prove that the contents stayed unchanged during the read.
- `export/packager.py` walks `/workspace` with **`O_NOFOLLOW` + `dirfd`-pinned reads**, rejecting symlinks, hard links, special files, ambiguous names, and size/count limits while building a deterministic SHA-256 tar.
- `export/diff_gate.py` flags sensitive mutations via `RISK_RULES` (`.git/hooks/*`, `.git/config`, CI pipelines, IDE autorun, shell profiles, build hooks, dependency manifests, new or changed executables, deletions and AI config files). The packager rejects Unicode Bidi controls in paths (P1.4).
- `export/approval.py` + `orchestrator/docker_driver.py` enforce `flock`-persisted, crash-safe (`DELIVERY_PENDING` → `RELEASED`) one-time digest-bound human approval (`24 h` default TTL).
- `images/verifier/verify.py` executes tests in a clean, networkless (`--network none --read-only`) container against the frozen snapshot (`I2`). Docker's `--init` reaps orphaned test processes while the verifier checks process group teardown and output pipes. For the benchmark's tasks it only runs a probe and reports what came back, and `orchestrator/judge.py` decides outside the container. Baseline tests of your own project still share one interpreter with the workspace's Python.
- `benchmark/` (`fixtures.py`, `scorecard.py`, `runner.py`) drives the 4-scenario suite and generates the JSON/HTML **Harness Trust & Cost Scorecard** ([harness-benchmark.md](harness-benchmark.md)).

---

## 4. Historical Design Lineage

Active execution tracking lives in [ROADMAP.md](ROADMAP.md). Original Phase-0 Finnish design rationale (`D1`–`D56`) is preserved read-only under [archive/phase0/](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/README.md): [decisions.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/phase0/decisions.md), [synthesis.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/phase0/synthesis.md), [operations.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/phase0/operations.md), and [verification.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/phase0/verification.md).
