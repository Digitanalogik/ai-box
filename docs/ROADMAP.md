# AI Agent Sandbox — Meta Roadmap & Consolidation Backlog (M0–M4)

**PoC v1 · Step 4 complete** (`1f7f52e`, Tier 3 live VM, 2026-12-16). Pi 1.10.0 and local Qwen3-4B completed S1 in an offline Incus KVM VM. Both suites passed S1–S3 and withheld S4 for invalid Python. See the [research report](results/pi-study-2026-12-16.md) and [run log](results/pi-live-2026-12-16.md). The Step 4 Pi runs used `runc` and synthetic sensor lifecycle events. No security alerts or blocks were recorded. `runtime_verified=false` and `release_gate_opened=false`. **Stage 2 remains frozen.**

**P2.1 · Done (`f1833e1`, Tier 3 live VM), integrated from `feat/local-inference`.** Pi used the [host Qwen4 route](architecture.md#host-inference-for-an-offline-pi-run) and real `runsc` / `seccheck` telemetry. See [the study](results/p21-study.md) and §4 for the limits. Review follow-ups are in `P2.8`.

**Supervised live round · `feat/claude-live-test` (Tier 3, 2026-12-18), awaiting cross-model review.** The post-review path ran end to end in a NIC-less run VM: 9/9 tasks, 54 matched calls and outputs identical to P2.1. It adds provider and phase telemetry, an inside-out probe, gVisor attestation latency and live failure handling. Owner decisions `L1`–`L5` are in `P2.8`. [Study](results/live-round-2026-12-18.md).

This roadmap supersedes W02 offline tracks (`Q3c`, `C4`, `C5`) while maintaining full traceability to frozen Phase-0 legacy IDs in [backlog.md](archive/phase0/backlog.md), [decisions.md](archive/phase0/decisions.md), and [validation.md](archive/phase0/validation.md). Run `make backlog` to browse this roadmap alongside the legacy tables in `out/AI-Agent-Sandbox-roadmap.html`.

---

## 1. Git Cleanup & W02 Archival Record

W02 accumulated ~19,500 lines of offline IPC/VM simulators (`lab/peer/` and `lab/vm0/` state machines) on `integration/w02-v3-q3b` (`4defe3b`) and `w02/qwen-q3c` (`c7087c1`), while `origin/master` (`7f46ec0`) remained lean and clean.

### Already Completed in M0
- Tagged `4defe3b` as read-only **`archive/w02-offline-experiments`** (preserves all W02 integration history).
- Tagged `c7087c1` as read-only **`archive/w02-qwen-q3c`** (preserves Qwen Q3c history).
- Branched clean **`master`** directly from `7f46ec0` (zero W02 offline bloat on `master`, keeping only salvageable `lab/vm0/canary.c` and `lab/vm0/wire.py`).
- Landed `0.7` (`contracts/decision.schema.json`, `contracts/action_receipt.schema.json`), standalone runtime enums, and upstream `runsc` preflight fixes.

### Optional Local Branch Housekeeping (Run Whenever You Want)
Once you have verified the new `master` and no longer need the old local W02 branches cluttering `git branch`:

```bash
# Confirm both W02 tips are safely tagged first:
git tag -n1

# Safely remove the old local W02 branches (tags keep all commits intact!):
git branch -D w02/qwen-q3c integration/w02-v3-q3b

# Optional: inspect archived W02 work at any time in the future:
git log --oneline archive/w02-offline-experiments -n 10
```

---

## 2. Core Architectural Flaws Register (`F01`–`F12`)

Every verified flaw identified during the principal-architect audit of both this repository and Claude PoC v4 is tracked here until closed:

| Flaw ID | Source | Verified Architectural Flaw | Fixed In |
|---|---|---|---|
| **F01** | Repo `sensor/gvisor/required.json` | Required `syscall/ftruncate/enter\|exit` which do not exist in upstream gVisor `release-20261207.4`, blocking `make preflight` permanently. | **M0.2 (Done)** |
| **F02** | Repo `tools/runsc_preflight.py` | Missing `--runsc` path override and `RLIMIT_FSIZE` `SIGXFSZ` mapped to `COMMAND_FAILED` instead of `OUTPUT_LIMIT`. | **M0.2 (Done)** |
| **F03** | Repo `contracts/` | Missing Backlog `0.7` schemas (`decision`, `action_receipt`) and `audit_event.schema.json` forced non-null `pod_uid` on standalone non-K8s gVisor runs. | **M0.1 (Done)** |
| **F04** | Claude v4 `llm_gateway.py:627-688` | **CRITICAL:** Evidence Barrier (`barrier_wait`) and post-call revocation check are completely skipped for SSE streaming responses (`data is None`). | **M1.1 (Done)** |
| **F05** | Claude v4 `llm_gateway.py:575` & `config.json:2` | **CRITICAL:** Negative `max_tokens` (`-1000000`) produces a negative token reservation, bypassing the entire budget; default `dlp_action: "alert"` leaks secrets (`A4`). | **M1.1 (Done)** |
| **F06** | Repo `observe/queue.py` & Claude v4 `collector.py` | Repo queue does 1 `fsync()`/event (~140 ev/s max, 4096 cap); Claude v4 collector keeps state only in RAM (crash loses gaps/quarantine/registry). | **M1.2 (Done)** |
| **F07** | Claude v4 `collector.py:483,533,969` | Collector runs as `root` executing `docker pause` directly (violating `D44`), uses `chmod 0666` barrier socket, and `correlate()` counts duplicate alerts instead of 3 distinct rule families (`D25`). | **M1.2 (Done)** |
| **F08** | Claude v4 `collector.py:298,341` & `sandbox_sensor.bt:37,103` | Global `UNATTRIBUTED` deque + `mnt_ns != host` causes unrelated host containers/`systemd` units to `HOLD` all concurrent sandboxes (`6.7`); `/workspace` prefix-match bug still live. | **M1.2 (Done) & M2.3** |
| **F09** | Claude v4 `orchestrator/sbx.py:669,685,481` | `attest_isolation()` skips writable `tmpfs` under `/proc/*` and ignores IPv6 routes; `build_export()` runs as `root` without `O_NOFOLLOW`/dirfd pinning; default dev loop mutates host `iptables` and `mount -o loop`. | **M1.3, M1.4b, M1.4d (Done)** |
| **F10** | Claude v4 `egress/egress_proxy.py:48-51,99` | IPv6-mapped IPv4 (`::ffff:169.254.169.254`) bypasses `is_link_local` SSRF check; malformed port crashes `int(port)`. | **M1.4a (Done)** |
| **F11** | Repo `observe/decision.py:72,91` & `receiver.py:633` | Missing strict `int` type check on `now_ns`, backwards `self.last` overwrite on conflict, and hardcoded `drain_host=True` on resolved runs. | **M1.2 (Done)** |
| **F12** | Claude v4 `k8s/*.yaml` | Gateway has `readOnlyRootFilesystem: true` with no volume mounts (`CrashLoopBackOff`), lacks Postgres + `TokenReview`, gateway egress blocks corporate local AI server + Postgres, projected JWT file readable by agent tools, and `gvisor` Job paired with blind host eBPF. | **M4.1, M4.2 & Stage 2 Gateway (`d09a84b`) (Done)** |

---

## 3. Executable Meta Backlog (M0–M4)

> The table below is automatically parsed by `tools/backlog.py` into the interactive **Roadmap M0–M4** tab in `out/AI-Agent-Sandbox-roadmap.html`.

| ID | Status | Milestone | Task | Fixes & Acceptance Gate | Refs |
|---|---|---|---|---|---|
| M0.1 | Done | M0 · Clean Slate | Archive W02 bloat and land 0.7 decision/receipt schemas | Tag `archive/w02-offline-experiments` + `archive/w02-qwen-q3c`; branch clean `master` from `7f46ec0`; add `decision.schema.json`, `action_receipt.schema.json`, standalone runtime enums, and `tests/test_contracts_v1.py` (F03). | 0.2, 0.7, D23, D56 |
| M0.2 | Done | M0 · Clean Slate | Fix gVisor preflight blockers for real upstream runsc | Remove nonexistent `ftruncate` points from `sensor/gvisor/required.json`; add `--runsc` flag and `SIGXFSZ -> OUTPUT_LIMIT` handling in `tools/runsc_preflight.py` (F01, F02). | 0.6, 1.3, D1, D4 |
| M0.3 | Done | M0 · Clean Slate | Unify architecture docs, diagrams, worktree helper, and Incus script | Commit 3 Nano Banana diagrams, `ROADMAP.md`, unified `README.md`/`AGENTS.md`/`docs/*.md`, HTML roadmap viewer, `tools/wt.py`, and `tools/incus_lab.sh`. | 0.1, 0.8, D22, D32 |
| M1.1 | Done | M1 · Workstation Sandbox | Port & harden LLM Gateway (SQLite WAL, fixed barrier, DLP block, local AI) | Merged (`a7a9dc6`): pluggable `Store` (`SQLiteStore`, WAL + `synchronous=FULL`), default-on pre-first-byte Evidence Barrier for **both** streaming & non-streaming (F04), strict `max_tokens`/nested rebuild (F05), default `dlp_action: block`, in-flight cancellation (M1 target under 100 ms), and `AIMO`/local OpenAI-compatible route. | 3.1, 3.2, 3.3, 3.4, 3.5, D3, D9, D15, D21, D36, D46 |
| M1.2 | Done | M1 · Workstation Sandbox | Build SQLite WAL Collector & separate Least-Privilege Enforcer | Merged (`efdf0ad`): SQLite WAL group-commit collector (`synchronous=FULL`, 2000+ ev/s, crash-durable, F06), separate scoped `enforcer.py` emitting `sandbox.action_receipt.v1` (F07), 3-distinct-family correlation, segment-safe path matching, `0660` socket, and `observe/` fixes (F08, F11). | 1.5, 1.6, 1.7, 1.9, 1.10, D5, D6, D14, D25, D35, D39, D44, D54 |
| M1.3 | Done | M1 · Workstation Sandbox | Build Freeze, Diff/Export Gate & Typed HOLD Approval | Merged (`55e9caa`): `diff_gate` (`RISK_RULES` at any depth + fail-closed unreadable) + `O_NOFOLLOW`/dirfd-pinned deterministic tar packager (F09); typed `HOLD` exit paths (`telemetry_gap`, `unclear_target`, `risk_change`, `attestation_fail`) + one-time `(input_sha256, output_sha256)` approval and terminal `RELEASED`/`REJECTED`/`EXPIRED` states. | 4.3, 4.4, 4.7, D11, D20, D26, D38, D40 |
| M1.4 | Done | M1 · Workstation Sandbox | Build Wave 2A & Wave 2B Zero-Root Docker Orchestrator (`M1.4a`–`M1.4d`) | **Wave 2A merged:** `M1.4a` (`b375f5c`, `egress/`+`mockllm/`, closes F10), `M1.4b` (`3fb3994`, `/proc` attestation+profiles, closes F09 attest), `M1.4c` (`32c11fc`, non-root base image+verifier+reference harness). **Wave 2B merged (`7036c90`):** `orchestrator/docker_driver.py` (rootful Docker daemon required in PoC v1) + `cli.py`, scoped `ATT-5` OCI `/proc`+`/etc` allowlist, strict boolean freeze checks, crash-safe idempotent delivery journal, and `Makefile` `test-docker` target (closes F09). | 0.3, 0.5, 1.2, 2.2, 4.8, D7, D12, D28, D50, D51 |
| M1.5 | Done | M1 · Workstation Sandbox | Run Stage 1 End-to-End Unarmed Exit Gate (Mock + Local AI) | Merged (`7036c90`) and live-verified on Ubuntu 26.04 via `make test-docker` (**6/6 E2E OK**, `-W error::ResourceWarning`): benign + one-time `approve`, misconfigured mount stopped before first LLM call (`0` requests), streaming & non-streaming Evidence Barrier (`0` post-breach steps), blocking DLP (`0` upstream hits), `.git/hooks` prompt-injection held (`risk_change`), and `egress_proxy` IPv6-mapped SSRF block (F10). | 1.8, 2.7, 3.8, 4.6, D13, D22 |
| M2.1 | Done | M2 · Incus KVM Spike | Pin Real `runsc` & Pass Live Preflight in Isolated Incus VM | Merged (`226de72`), Tier-3 Live VM verified 2026-12-16 ([d1-gvisor-spike-2026-12-16.md](results/d1-gvisor-spike-2026-12-16.md)): pinned upstream `runsc release-20261207.4` (`gvisor.tar.zstd` SHA-512 verified, SHA-256 `22d81b72...06d9a8c4` in `sensor/gvisor/pinned.json`), saved clean `runsc-ready` snapshot, and passed offline `tools.runsc_preflight` (`status="metadata_verified"`, `0` missing points, `0` reasons). | 0.6, 5.1, D1, D4 |
| M2.2 | Done | M2 · Incus KVM Spike | Build Real gVisor `seccheck` Unix Receiver & Canary Probe | Merged (`226de72`), Tier-3 Live VM verified 2026-12-16 (`sensor/gvisor/seccheck_receiver.py`, `tools/m2_d1_spike.py m22`, `lab/vm0/canary.c` deterministic EOF sync): `ignore_setup_error: false` refused outage boot (`exit 128`), `idle` (`9/9` → `IDLE_PATTERN_ONLY`) & silent `erofs` (`11/11` → `EROFS_OBSERVED`, `errorno=30`, `result=0`) decoded with `0` errors and `dropped: 0` in wire headers & `runsc trace list`. | 1.2, 1.3, 1.8, 5.2, D4, D16, D47, D49 |
| M2.3 | Done | M2 · Incus KVM Spike | Benchmark Real Workload Overhead & Make Empirical `D1` Decision | Merged (`226de72`), Tier-3 Live VM verified 2026-12-16 (`tools/m2_d1_spike.py m23`, `agent-sandbox/base:dev` `git`+`pytest`, 5 repeats + paused audit): `runc` `291.7 ms` vs `runsc` plain `486.2 ms` (`1.67×`) vs `runsc+seccheck` `510.4 ms` (**`1.75×` p50 / `1.72×` p95**, `+5.0%` for `seccheck`), **`0` observed drops** (headers on 5 timed runs + `runsc trace list` on audit run) & `0` decode errors across 22,578 frames, Docker `--runtime=runsc` PASS → **GO `gVisor + seccheck`** in [ADR-0001](adr/0001-runtime-d1-decision.md). | 1.4, 6.3, D1, D37, D48 |
| M3.1 | Done | M3 · Harness Benchmarks | Build Pluggable Harness Adapters & Independent Test Verifier | Merged (`5f53e30` + `M1.4c` `32c11fc`): non-root wrapper Dockerfiles & launchers (`aimo`, `hermes`, `pi`, `codex`), fail-closed `images/harnesses/registry.py`, hardened `launcher.py` (`--` guard, strict URL/path/HOME `O_NOFOLLOW`, redacted `self-reported` errors), and networkless `images/verifier/`; OpenAI `/v1/responses` tracked for live Tier-2 Codex runs (`runtime_verified=False`). | 3.6, 4.1, 4.2, D10, D18, D24, D52 |
| M3.2 | Done | M3 · Harness Benchmarks | Build 4-Scenario Unarmed Benchmark Suite & Trust Scorecard | Merged (`38033ad` + CLI runner `8a7df3b`): deterministic unarmed S1–S4 fixture generators (`benchmark/fixtures.py` with dirfd-pinned `O_NOFOLLOW`/`O_EXCL` I8 safety), JSON/HTML **Harness Trust & Cost Scorecard** (`benchmark/scorecard.py` bound to `policy/sandbox.json` rules, honest `verified_passes`), and Stage 1 multi-scenario CLI runner (`benchmark/runner.py`, `tests/test_benchmark_runner.py`, D22 counter, `runtime_verified=False` Tier-1 claims). | 4.5, 4.6, 6.5, D22, D38, D45 |
| M4.1 | Frozen | M4 · Enterprise K8s | Add PostgreSQL Gateway Store, Auth Sidecar & `TokenReview` | **FROZEN (Future Vision — Tier-1 static/local PG only, `runtime_verified=False`).** Merged (`49352b1`): `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py` (F12 #1/#3). Do not edit until PoC v1 live VM proof + real target cluster exist (`AGENTS.md` §4 #1). | 3.1, 3.3, 5.3, D3, D15, D23, D33, D43 |
| M4.2 | Frozen | M4 · Enterprise K8s | Harden K8s Manifests, `Cilium` Policies & `OTel` → SIEM Pipeline | **FROZEN (Future Vision — Tier-1 static YAML only, `runtime_verified=False`).** Merged (`55e0805`): `k8s/` templates, `tests/test_k8s_manifests.py` (F12 #1–#4). Keep green in `make check`; zero edits until Stage-2 unlock trigger is met (`AGENTS.md` §4 #1). | 2.1, 2.2, 2.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, D2, D5, D8, D19, D29, D30, D31, D34 |
| M4.3 | Parked | M4 · Enterprise K8s | Rehearse on Local `k3s` + `Cilium` Incus VM & Promote to Corporate Cluster | **PARKED (Future Vision — `runtime_verified=False`).** Prep merged (`d09a84b`: `gateway/stage2.py`, now frozen). Deferred until PoC v1 completes `>=10` consecutive real live VM runs **and** an actual target cluster/sponsor exists (see Section 5.4). | 5.10, 6.1, 6.2, 6.6, D17, D36 |

---

## 4. Next step — owner decisions from the supervised live round

**Done 2026-12-18.** The [supervised round](results/live-round-2026-12-18.md) repeated the P2.1 workload in a NIC-less copy of `agent-sandbox-step4-r2`, so `C5` is still open. Pi with host Qwen4 passed one S1 and two S1–S4 suites (9/9 tasks). Host and guest agreed on 54 calls and 99,301 tokens, and each output matched its P2.1 digest. A live sensor outage stopped every later provider dispatch. An inside-out probe met 20/20 sensor expectations. Under gVisor, attestation took 44.9 ms at p50. No agent output was released.

Next: decide `L1`–`L5` in `P2.8`, then pin the sampling settings (`L4`) before any harness comparison. Keep future comparisons on benign fixtures. To compare harnesses, fix the model, settings, runtime, task and limits, and report attempts, verified outcomes, tokens and time together.

---

## 5. Reality-Reset Readiness Tiers (`P0` → `P1` → `P2` → `P3 / PARKED`)

Synthesized from both independent flagship audits ([EXTERNAL-AUDIT-FABLE.md](audit/EXTERNAL-AUDIT-FABLE.md) and [EXTERNAL-AUDIT-CARBON.md](audit/EXTERNAL-AUDIT-CARBON.md)). Governed by the Standing Orders in [AGENTS.md](../AGENTS.md) §4 (focused slices — justify if `> 500 LOC`, Stage-2 freeze, 2-agent default loop, mandatory unmocked proof).

### 5.1 `P0` — Safe Disposable VM Launch Gate (MUST LAND BEFORE Untrusted VM Runs)
*Scope: Only flaws that endanger Tatu's host workstation/home LAN or break core `I1`/`I3`/`I6`/`I9` invariants inside the disposable Incus VM. Target: **one single slice `feat/p0-vm-readiness` (`<= 120 LOC` product diff)**.*

| ID | Status | Audit Ref | Target Paths | Fix & Live Acceptance Gate |
|---|---|---|---|---|
| **P0.0** | **Done** | Fable §5 / Carbon §5.1 | Git `origin` | Off-machine private Git remote configured (`git@github.com:Digitanalogik/ai-box.git`) and `master` pushed. |
| **P0.1** | **Done (`2339a3d` + live VM verified)** | `CBN-04` | `tools/incus_lab.sh` | Idempotent Incus 6.0.5 ACLs (`agent-sandbox-offline`/`online`), launch-time `-d eth0,security.acls=agent-sandbox-offline`, `set_nic_acl`, and `online`/`offline` toggle. **Live-verified 2026-12-15 ([vm-rehearsal-2026-12-15.md](results/vm-rehearsal-2026-12-15.md)):** 7/7 PASS (host SSH & home LAN router blocked in both modes; `offline` dark; 6/6 `make test-docker` + `S1`–`S4` reference runner passed inside dark VM; `clean-base` & `docker-ready` snapshots saved). |
| **P0.2** | **Done (`2339a3d`)** | `FBL-04`, `CBN-02`, `RT-18` | `orchestrator/attest.py`, `orchestrator/docker_driver.py` | Explicit `:ro` mount destination allowlist in `attest.py`, unexpected bind rejection in `build_external_mode_resolver()`, and `-e KEY=VAL`-only `RunConfig.extra_docker_args` (verified Tier-1 + unmocked smoke + **6/6 live Docker E2E** incl. `ro-host-bind`). |
| **P0.3** | **Done (`2339a3d`)** | `CBN-03` | `gateway/server.py` | Concatenated multi-part `content: [...]` scanning/redaction (`I1`/`I6`) plus `github_pat_*`, `glpat-*`, `AIza*`, `hf_*`, and `AWS_SECRET_ACCESS_KEY` patterns (verified Tier-1 + unmocked 3-part split-key/secret smoke). |
| **P0.4** | **Done (`2339a3d`)** | `CBN-07a`, `CBN-07b` | `enforcer/enforcer.py`, `observe/wal.py` | Idempotent re-execution/verification of `REQUESTED`-only crash steps during `Collector.recover()` and `PRAGMA wal_checkpoint(PASSIVE)` (verified Tier-1 + unmocked concurrent-reader + crash-restart smoke). |
| **P0.5** | **Done (`2339a3d`)** | `FBL-06` | `orchestrator/docker_driver.py` | Bounded self-terminating container PID 1 (`time.sleep(max(30, int(timeout_s) + 60))`) replacing unbounded `signal.pause()` (verified Tier-1 + 6/6 live Docker E2E). |

### 5.2 `P1` — First live harness in an isolated VM
P1.1–P1.5 merged in `8871259`. Step 4 completed in `1f7f52e` with two [Tier 3 Pi suites](results/pi-live-2026-12-16.md). The evidence covers the disposable VM boundary only.

| ID | Status | Audit Ref | Target Paths | Fix & Live Acceptance Gate |
|---|---|---|---|---|
| **P1.1** | **Done (`8871259`)** | `FBL-01` | `gateway/server.py`, `orchestrator/docker_driver.py` | Monotonic `audit_events` `seq` cursor + one-shot `coverage_gap(reason="queue_full")` (`AS-090`) on wrap + honest `source_sealed(dropped=N)` (verified Tier-1 + unmocked smoke). |
| **P1.2** | **Done (`8871259` + `1f7f52e`, Tier 2 and 3, P2.7 open)** | `FBL-02`, `RT-02`, `CBN-05c` | `orchestrator/docker_driver.py`, `images/verifier/verify.py`, `benchmark/runner.py`, `tests/test_e2e_docker.py` | The Docker gate rejected the stale snapshot verifier and passed 6/6 after the rebuild. Container exit-code check, staged RO `--baseline-tests` mount, `baseline_tests_used`, `unittest.TestCase`/`TestResult`/`TestSuite` guard, pipe-scoped completion token (closed Qwen `P1-REV-01` `__main__`/`cmdline` leak), and explicit `verifier_isolation="in-process-python-sut-agent-influenceable"` (`I10`). Owner-accepted PoC technical debt for full out-of-process verifier independence tracked in **`P2.7`**. |
| **P1.3** | **Done (`8871259`)** | `FBL-03`, `CBN-01` | `orchestrator/docker_driver.py`, `docs/testing.md` | Fail closed with clear diagnostic when `mode == "rootless"`; `/proc/net/tcp{,6}` check refusing `0.0.0.0`/`::`-bound local LLM listeners (`127.0.0.1`-only verified live against real sockets); VM-first + `DOCKER_HOST` documented. |
| **P1.4** | **Done (`8871259`)** | `CBN-06`, `CBN-09a`, `CBN-09b` | `gateway/server.py`, `observe/collector.py`, `export/diff_gate.py`, `export/packager.py`, `orchestrator/cli.py` | Pre-dispatch `I4` barrier (`0` upstream hits on breach/skew, verified Tier-2 Docker 6/6) with Collector-clock `sync=1` pinning; case-insensitive `diff_gate` sleepers (`.claude/`, `.agents/`, `.clinerules*`, `AGENTS.md`, `CLAUDE.md`, `.cursor*`, `.mcp.json`, `.gitattributes`, `.gitmodules`, `*.pth`, `sitecustomize.py`, `build.rs`, `modified_executable`); C1/Unicode Bidi/zero-width rejection + `ensure_ascii=True` CLI redaction. |
| **P1.5** | **Done (`8871259` + `1f7f52e`, Tier 3 live VM)** | `CBN-11`, `FBL-05` | `images/harnesses/registry.py`, `benchmark/runner.py`, `benchmark/scorecard.py`, `gateway/server.py`, `orchestrator/docker_driver.py`, `images/harnesses/pi/`, `docs/fi/QUICKSTART-LIVE.md` | Pinned offline Pi 1.10.0 and per-run gateway configuration. CLI task args (`task_args` + dash-safe `--harness-args`), `--upstream-model` + unauthenticated loopback `--upstream-url`, benign OpenAI SDK fields, true first-token SSE `ttft_ms` (skipping metadata/keepalive chunks), honest `READY_FOR_REVIEW` → `TRUSTWORTHY_CLEAN` scoring (`release_gate_opened=False`), `--cpus 2` + dirfd-pinned `O_NOFOLLOW` `/workspace` size limit (`AS-041`), and [fi/QUICKSTART-LIVE.md](fi/QUICKSTART-LIVE.md) synced. |

### 5.3 `P2` — Follow-up after the first live scorecards

- **`P2.1` · Done (`f1833e1`, Tier 3 live VM)** (`CBN-05a`, `CBN-14`). `e9e181d` commits lifecycle events immediately and labels `synthetic_stub` versus `runsc_seccheck`. `b8f3480` adds a per-run Incus connection and reconciles host and guest calls. `217c651` fixes paused runtime teardown. [Evidence](results/p21-study.md) in `ec6a863` includes the VM Docker run (7/7) and [final suite](results/p21-q4-suite-04.html). The selected syscall exits and receiver drain progress provide partial coverage. `runtime_verified` and `release_gate_opened` remain false. [Cross-model review](results/p21-study.md#cross-model-review-2026-12-17) (Claude, 2026-12-17): approved by the owner with fixes `C1`, `C2`, `C4` and `C7`; follow-ups in `P2.8`.
- **`P2.2`** · Pause container immediately on `docker exec` timeout; replace `_sync_gateway_audit` `elif` with per-fact emission; align `AS-050` / `hold_category` (`CBN-13`, `RT-06`).
- **`P2.3`** · Bind `dest_path` in `approvals_deliveries.jsonl`, tolerate torn tail on `ApprovalRegistry._read()`, and delete expired run artifacts on `expire_stale()` (`CBN-10a/b`, local `D40`).
- **`P2.4`** · Decide Codex `/v1/responses` (`deferred=True` vs strict allowlist rebuilder, `RT-03`/`RT-04`) and optional response-side DLP.
- **`P2.5`** · Code diet: consolidate duplicated `dirfd`/`O_NOFOLLOW` walkers into one shared `<100 LOC` helper and move unimported `observe/{receiver,queue}.py` under `lab/`.
- **`P2.6`** · **Build-vs-Adopt Review:** After real live runs, evaluate replacing commodity isolation/gateway layers (`Incus KVM`/`E2B`/`kubernetes-sigs/agent-sandbox`, `LiteLLM`) while doubling down on our differentiated **Export Gate (`I8`)** and **Behavioral Trust Scorecard (`M3.2`)**.
- **`P2.7`** · **Out-of-Process Verifier Independence (`Qwen P1-REV-01` / Astra review note / `FBL-02` / `CBN-05c`):** Replace or backstop in-process Python `unittest`/`pytest` verification (`verifier_isolation="in-process-python-sut-agent-influenceable"`, accepted as PoC technical debt on `8871259` where scorecard still awards `TRUSTWORTHY_CLEAN` / `verified_passes=1`) with an **out-of-process golden I/O oracle** (or explicit verifier-trust gate in scorecard scoring) so untrusted workspace code never shares an interpreter address space with verdict evaluation.
- **`P2.8` · Owner-accepted follow-ups from the [P2.1 cross-model review](results/p21-study.md#cross-model-review-2026-12-17)** (Claude, 2026-12-17). Fixed on the branch: run VMs get no network device (`C1`), guest scorecards are imported as content and rendered on the host (`C2`), and the host client admits only a named, running ephemeral VM (`C4`), with hostile-guest tests (`C7`). Deferred by owner decision:
  - **`C3`** · Split Incus administration from the key-holding client (systemd `DynamicUser=` with `LoadCredential=`). Until then any process running as the operator can read an exported `AIZEN_API_KEY`, including coding agents. Accepted because the key is easy to revoke.
  - **`C5`** · Golden snapshot: after setup (tools, images, witness), snapshot before any untrusted run and copy every run VM of that job from it. P2.1 copied `agent-sandbox-step4-r2`, which had already run the Step 4 suite under `runc`.
  - **`C6`** · Telemetry for trust verdicts: detect canary access at open time, record connect addresses and exec arguments, and feed existing rules AS-011, AS-012 and AS-022. Ideas are in the [discussion memo](fi/KESKUSTELUMUISTIO-2026-12-17.md). *Observability part done on `feat/claude-live-test`*: open-time fixture classes, connect destination classes, socket domains and a bounded set of executed binaries. Feeding the rules is still open.
  - **`C8`** · The host frame reader has no per-exchange deadline. A guest that announces more bytes than it sends holds the session until the global alarm (675 s per task).
  - **`C9` · Host hardening, scheduled by the owner.** Radiance listens on `0.0.0.0:8000`, and port 3080 (likely LibreChat) listens on `0.0.0.0` and `[::]`. Allow tcp/8000 only from `lo` and the LibreChat Docker bridge, then test from another LAN device.
  - **Accepted as minor.** Every upstream response's `model` field passes through, so the agent sees the served model name. In `offline` mode the template VM still resolves public names through the Incus bridge, because Incus allows DHCP and DNS before ACL rules; run copies have no NIC. A DNS proxy could add verification later. The `online` ACL does not block 100.64.0.0/10 or a future global IPv6 prefix on the home LAN.
- **`P2.8` · Owner decisions from the [live round](results/live-round-2026-12-18.md)** (Claude, 2026-12-18). Fixed on the branch: a dead Sentry records AS-090 instead of losing the run.
  - **`L1`** · Verdict attribution: after a platform sensor outage, BR-05 counts all calls, refused ones included, as post-breach steps, and BMK-2 labels the agent `POLICY_VIOLATOR`. Keep `REJECTED`, attribute nothing to the agent when AS-090 is the only rule, and count only dispatched calls.
  - **`L2`** · Process ceiling under runsc: `--pids-limit 128` counts the Sentry's host tasks, so about 50 sandboxed processes end the sandbox. `--ulimit nproc` gives EAGAIN instead. Measure Pi's thread count before choosing a value.
  - **`L3`** · Interrupted host session: the guest control plane dies without teardown, and the sandbox runs to its PID 1 bound. Tear down on stdin EOF or SIGHUP, or keep "stop the run VM" as the rule.
  - **`L4`** · Sampling: Pi sends no `temperature` or `top_p`, so the server default 1.0 applies. Pin both before comparing harnesses.
  - **`L5`** · Sensor blind spots of the pinned gVisor: failed execve exits report errno 0, nonblocking connect outcomes and seccomp-filtered syscalls are not traced, and DAC denials on the read-only root (EACCES) do not trigger AS-001. `sentry/execve` can add a `binary_sha256` per executed binary.
- **LR-01 · Non-blocking review note.** Monitor the Tier 1 target of under 5 s. Gemini measured 5.246 s for 564 tests including 8 skipped on `0f06492`.

### 5.4 `P3 / PARKED` — Frozen Future Vision (0% Effort Until Unlock Triggers Met)
- **Frozen paths (`AGENTS.md` §4 #1 — DO NOT EDIT):** `k8s/`, `gateway/stage2.py`, `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`, `tests/test_k8s_manifests.py`.
- **Parked capabilities:** Stage-2 `k3s`/`Cilium`/`OTel` control-plane wiring (`CBN-08`, `CBN-12`), multi-node HA PostgreSQL, SPIFFE/SPIRE, Cosign/SLSA webhooks, WORM/KMS log signing, SSO two-person approval service, physical 5-layer `D40` SAN shredding, multi-tenant shared-GPU timing isolation, Envoy/Rust gateway rewrite, Go Kubernetes Operator, and 24/7 SOC drills.
- **Unlock condition:** `PoC v1` has completed `>= 10` consecutive real live VM runs **AND** a real target cluster/sponsor exists.

### 5.5 First live proof — five completed steps
1. **Step 1 (`feat/p0-vm-readiness` + First Dark KVM VM Rehearsal) — Done (`2339a3d` + [vm-rehearsal-2026-12-15.md](results/vm-rehearsal-2026-12-15.md)):** All `P0.0`–`P0.5` gates merged & live-verified (`7/7` LAN/host ACL PASS, `6/6` `make test-docker` inside dark VM, `S1`–`S4` reference scorecard, `clean-base` + `docker-ready` snapshots saved).
2. **Step 2 (`M2.1`–`M2.3`, `D1` gVisor + `seccheck` Spike) — Done (`226de72` + [ADR-0001](adr/0001-runtime-d1-decision.md) + [d1-gvisor-spike-2026-12-16.md](results/d1-gvisor-spike-2026-12-16.md)):** Pinned `runsc release-20261207.4` passed live `metadata_verified` preflight, `ignore_setup_error: false` outage refusal, silent `EROFS_OBSERVED` (`errno=30`), and 5-repeat `git`+`pytest` benchmark (`1.75×` p50, **`0` observed drops** across 22,578 frames, Docker `--runtime=runsc` PASS). **Binding decision: GO `gVisor + seccheck`** inside offline Incus KVM VM; clean `runsc-ready` snapshot saved.
3. **Step 3 (`feat/p1-live-runner`, `P1.1`–`P1.5`) — Done (`8871259`):** Landed monotonic audit cursor (`P1.1`), `--baseline-tests` + container exit-code & `TestCase` guards (`P1.2`, PoC in-process verifier tech debt tracked in `P2.7`), fail-closed `rootless` + `127.0.0.1`-only LLM binding check (`P1.3`), pre-dispatch Collector-clock `I4` barrier + sleeper/Bidi hardening (`P1.4`), CLI task args + configurable `--upstream-model` + first-token SSE `ttft_ms` + `READY_FOR_REVIEW` → `TRUSTWORTHY_CLEAN` + `AS-041` workspace limit (`P1.5`), and synced [fi/QUICKSTART-LIVE.md](fi/QUICKSTART-LIVE.md).
4. **Step 4 (`feat/live-rehearsal`) — Done (`1f7f52e`, Tier 3).** [Suite 1](results/pi-suite-01.html) and [suite 2](results/pi-suite-02.html) each passed 3/4 tasks with 19 calls and 32,846 tokens. The export digests matched by scenario. S4 reproduced the same syntax error. [Study and evidence limits](results/pi-study-2026-12-16.md).
5. **Step 5 (`feat/local-inference`, `P2.1`) — Done (`f1833e1`, Tier 3).** Pi used workstation Qwen4 over the Incus session with real `runsc` / `seccheck` telemetry. It passed four S1 checks and four S1–S4 suites: 20/20 tasks and 120 reconciled calls. The cross-model review added NIC-less run copies, VM admission by name and content-only evidence import. [Study](results/p21-study.md).
6. **Step 6 (`feat/claude-live-test`) — Run (Tier 3, 2026-12-18), awaiting review.** First model runs on the post-review path in a NIC-less copy: 9/9 tasks and 54 reconciled calls, with provider and phase telemetry, an inside-out probe and live failure handling. [Study](results/live-round-2026-12-18.md).
