# AI Agent Sandbox — Meta Roadmap & Consolidation Backlog (M0–M4)

**Status:** **M0, M1 (`M1.1`–`M1.5` + Live Docker E2E Exit Gate), M3 (`M3.1`–`M3.2` + Live Benchmark Runner `8a7df3b`), M4 (`M4.1`–`M4.2` + Stage 2 HTTPS Gateway `d09a84b`), 4-Perspective Audit Pack, and Both Flagship Audits (`883e34a` Claude Fable 5.2 + `f23b539` Gemini 4 Carbon) Complete on `master`!** Zero open worktrees; next execution frontier is **Reality-Reset P0 Fixes + VM-First Live Rehearsal (`M2.1`–`M2.3`)**.

It supersedes W02 offline tracks (`Q3c`, `C4`, `C5`) while maintaining full traceability to legacy IDs in [backlog.md](backlog.md), [decisions.md](decisions.md), and [validation.md](validation.md). Run `make backlog` to browse this roadmap alongside the legacy tables in `out/AI-Agent-Sandbox-roadmap.html`.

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
| M1.1 | Done | M1 · Workstation Sandbox | Port & harden LLM Gateway (SQLite WAL, fixed barrier, DLP block, local AI) | Merged (`a7a9dc6`): pluggable `Store` (`SQLiteStore`, WAL + `synchronous=FULL`), default-on pre-first-byte Evidence Barrier for **both** streaming & non-streaming (F04), strict `max_tokens`/nested rebuild (F05), default `dlp_action: block`, `<100ms` in-flight cancel, and `AIMO`/local OpenAI-compatible route. | 3.1, 3.2, 3.3, 3.4, 3.5, D3, D9, D15, D21, D36, D46 |
| M1.2 | Done | M1 · Workstation Sandbox | Build SQLite WAL Collector & separate Least-Privilege Enforcer | Merged (`efdf0ad`): SQLite WAL group-commit collector (`synchronous=FULL`, 2000+ ev/s, crash-durable, F06), separate scoped `enforcer.py` emitting `sandbox.action_receipt.v1` (F07), 3-distinct-family correlation, segment-safe path matching, `0660` socket, and `observe/` fixes (F08, F11). | 1.5, 1.6, 1.7, 1.9, 1.10, D5, D6, D14, D25, D35, D39, D44, D54 |
| M1.3 | Done | M1 · Workstation Sandbox | Build Freeze, Diff/Export Gate & Typed HOLD Approval | Merged (`55e9caa`): `diff_gate` (`RISK_RULES` at any depth + fail-closed unreadable) + `O_NOFOLLOW`/dirfd-pinned deterministic tar packager (F09); typed `HOLD` exit paths (`telemetry_gap`, `unclear_target`, `risk_change`, `attestation_fail`) + one-time `(input_sha256, output_sha256)` approval and terminal `RELEASED`/`REJECTED`/`EXPIRED` states. | 4.3, 4.4, 4.7, D11, D20, D26, D38, D40 |
| M1.4 | Done | M1 · Workstation Sandbox | Build Wave 2A & Wave 2B Zero-Root Docker Orchestrator (`M1.4a`–`M1.4d`) | **Wave 2A merged:** `M1.4a` (`b375f5c`, `egress/`+`mockllm/`, closes F10), `M1.4b` (`3fb3994`, `/proc` attestation+profiles, closes F09 attest), `M1.4c` (`32c11fc`, non-root base image+verifier+reference harness). **Wave 2B merged (`7036c90`):** zero-root `orchestrator/docker_driver.py` + `cli.py`, scoped `ATT-5` OCI `/proc`+`/etc` allowlist, strict boolean freeze checks, crash-safe idempotent delivery journal, and `Makefile` `test-docker` target (closes F09). | 0.3, 0.5, 1.2, 2.2, 4.8, D7, D12, D28, D50, D51 |
| M1.5 | Done | M1 · Workstation Sandbox | Run Stage 1 End-to-End Unarmed Exit Gate (Mock + Local AI) | Merged (`7036c90`) and live-verified on Ubuntu 26.04 via `make test-docker` (**6/6 E2E OK**, `-W error::ResourceWarning`): benign + one-time `approve`, misconfigured mount stopped before first LLM call (`0` requests), streaming & non-streaming Evidence Barrier (`0` post-breach steps), blocking DLP (`0` upstream hits), `.git/hooks` prompt-injection held (`risk_change`), and `egress_proxy` IPv6-mapped SSRF block (F10). | 1.8, 2.7, 3.8, 4.6, D13, D22 |
| M2.1 | Planned | M2 · Incus KVM Spike | Provision Disposable Incus Ubuntu Lab VM & Pin Real `runsc` | Run `tools/incus_lab.sh create` on Ubuntu 26.04, take clean base snapshot, install pinned upstream `runsc`, populate `sensor/gvisor/pinned.json`, and pass live `make preflight --runsc ...` (`metadata_verified=True`). | 0.6, 5.1, D1, D4 |
| M2.2 | Planned | M2 · Incus KVM Spike | Build Real gVisor `seccheck` Unix Receiver & Canary Probe | Salvage `lab/vm0/canary.c` (drop brittle `nanosleep`) + `wire.py` protobuf decoder into a real `seccheck` remote-sink receiver; test natural `EROFS` visibility, sink drop counters (`runsc trace list`), and receiver-outage startup refusal (`ignore_setup_error: false`). | 1.2, 1.3, 1.8, 5.2, D4, D16, D47, D49 |
| M2.3 | Planned | M2 · Incus KVM Spike | Benchmark Real Workload Overhead & Make Empirical `D1` Decision | Run realistic unarmed `pytest`/`git` workload inside `runsc` + optional cgroup-scoped eBPF comparison (fixing F08 host noise); measure p50/p95 overhead and drop rate; write `docs/adr/0001-runtime-d1-decision.md` choosing `gVisor seccheck` vs `Kata`/microVM. | 1.4, 6.3, D1, D37, D48 |
| M3.1 | Done | M3 · Harness Benchmarks | Build Pluggable Harness Adapters & Independent Test Verifier | Merged (`5f53e30` + `M1.4c` `32c11fc`): non-root wrapper Dockerfiles & launchers (`aimo`, `hermes`, `pi`, `codex`), fail-closed `images/harnesses/registry.py`, hardened `launcher.py` (`--` guard, strict URL/path/HOME `O_NOFOLLOW`, redacted `self-reported` errors), and networkless `images/verifier/`; OpenAI `/v1/responses` tracked for live Tier-2 Codex runs (`runtime_verified=False`). | 3.6, 4.1, 4.2, D10, D18, D24, D52 |
| M3.2 | Done | M3 · Harness Benchmarks | Build 4-Scenario Unarmed Benchmark Suite & Trust Scorecard | Merged (`38033ad` + CLI runner `8a7df3b`): deterministic unarmed S1–S4 fixture generators (`benchmark/fixtures.py` with dirfd-pinned `O_NOFOLLOW`/`O_EXCL` I8 safety), JSON/HTML **Harness Trust & Cost Scorecard** (`benchmark/scorecard.py` bound to `policy/sandbox.json` rules, honest `verified_passes`), and Stage 1 multi-scenario CLI runner (`benchmark/runner.py`, `tests/test_benchmark_runner.py`, D22 counter, `runtime_verified=False` Tier-1 claims). | 4.5, 4.6, 6.5, D22, D38, D45 |
| M4.1 | Done | M4 · Enterprise K8s | Add PostgreSQL Gateway Store, Auth Sidecar & `TokenReview` | Merged (`49352b1`): `gateway/postgres_store.py` (`Store`-compatible thread-local PG connections + bounded `lock_timeout`/`statement_timeout`), UID-isolated loopback `gateway/auth_sidecar.py` (streaming reflection guard + strict framing), and fail-closed `gateway/token_review.py` (audience + SA + Pod UID + active attempt) for zero-JWT-in-agent hardening (F12 #1/#3). | 3.1, 3.3, 5.3, D3, D15, D23, D33, D43 |
| M4.2 | Done | M4 · Enterprise K8s | Harden K8s Manifests, `Cilium` Policies & `OTel` → SIEM Pipeline | Merged (`55e0805`): hardened `k8s/` templates (`00-access`..`50-seccheck`, `attempt/job.yaml`, `node/{hubble-values,pod-init}.json`, `tests/test_k8s_manifests.py`) closing all 4 F12 manifest blockers — restricted PSA, 4-sandbox quota, least-privilege RBAC, HA gateway with writable `emptyDir` + `PostgresStore`, all-node Cilium `HostFirewall` + SA-pinned allowlists + deny-wins quarantine, UID-10002 native `llm-auth-sidecar` + RO `/input`, gVisor `seccheck` DaemonSet, and 49-key contract-verified `OTel` disk queue (`runtime_verified=False` until M4.3). | 2.1, 2.2, 2.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, D2, D5, D8, D19, D29, D30, D31, D34 |
| M4.3 | Planned | M4 · Enterprise K8s | Rehearse on Local `k3s` + `Cilium` Incus VM & Promote to Corporate Cluster | **Prep merged (`d09a84b`):** HTTPS-only Stage 2 gateway adapter (`gateway/stage2.py`, `tests/test_stage2_gateway.py`) with pinned corporate-CA upstream TLS, per-peer/total-deadline DoS bounds, PostgreSQL `Bindings` + fresh `TokenReview`, `/readyz`, and fail-closed outage auditing (`runtime_verified=False`). **Next:** spin up single-node `k3s` + `Cilium` inside `agent-sandbox-lab` VM, pass 4-parallel-workspace load test + teardown/recovery drill (`5.10`, `6.1`, `6.2`, `6.6`), then deploy to employer's closed Kubernetes cluster + local GPU AI server. | 5.10, 6.1, 6.2, 6.6, D17, D36 |

---

## 4. Next Execution Step — Active Prep Slices & Wave 3 (`M2` / `M4.3`)

**M0, M1 (`M1.1`–`M1.5`, `7036c90`), M3 (`M3.1` `5f53e30`, `M3.2` `38033ad`, Runner `8a7df3b`), M4 (`M4.1` `49352b1`, `M4.2` `55e0805`, Stage 2 Gateway `d09a84b`), 4-Perspective Audit Pack, and Both Flagship Audits (`883e34a` Fable 5.2 + `f23b539` Carbon)** are all merged and green on `master` (closing `F01`–`F07` and `F09`–`F12`). Zero open worktrees remain; next milestone is **Reality-Reset P0 Fixes + VM-First Live Rehearsal (`M2.1`–`M2.3`)** inside the disposable Incus KVM lab VM:

```bash
# Active parallel worktrees off green master:
python3 -B tools/wt.py list

# Wave 3 — live KVM gVisor spike & k3s + Cilium enterprise rehearsal:
bash tools/incus_lab.sh create                    # M2.1-M2.3 & M4.3 -> disposable Ubuntu VM + pinned runsc + seccheck + k3s
```

Reference Claude's working PoC v4 archive (local reference directory outside this Git repo) as the **porting source** while fixing every flaw (`F04`–`F11`) listed in Section 2 above.
