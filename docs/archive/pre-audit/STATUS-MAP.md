# STATUS-MAP — Claim → Evidence → Status Ledger

> Honesty ledger for the audit. Every row is one claim the project makes (in code, docs, manifests,
> or lab results), its evidence, and a closed-set status. **Auditors are asked to downgrade or
> upgrade specific rows with evidence** — that verdict is deliverable (c) in `HANDOVER.md` §8.
>
> Status enum:
> - `VERIFIED-TIER1` — reproducible via `make check` on the pinned `master` (518 tests, ~4.6 s
>   at `8e5a4e9`).
> - `VERIFIED-GATED` — reproducible only via an explicit gated target with prerequisites
>   (`make test-docker` + `SANDBOX_RUN_DOCKER_TESTS=1`; `M41_TEST_DSN`); passed historically;
>   never runs in default `make check` or CI.
> - `STATIC-ONLY` — code/manifests + parse-level tests exist; never executed against real infra.
> - `MOCKED-ONLY` — behavior demonstrated only against in-repo mocks/fakes/scripted fixtures.
> - `BLOCKED` — fail-closed pending an external capability (by design, not neglect).
> - `OPEN` — partial or unimplemented per `docs/backlog.md` (Finnish statuses: Valmis/Osittain/Avoin).
> - `IN-REVIEW` — unmerged branch, cross-model review pending or in flight.
> - `MERGED` — branch merged into master during pack preparation; audit the merged code on master.
>
> Pinned evidence base: `master @ 8e5a4e9674d5d4e9dc569c613822023a92c7c123` (verified 15.12.2026
> after rebasing the pack onto it; the original investigation ran at `467b721`, before the
> Stage-2 adapter merge `d09a84b`). Re-run `tools/refresh_evidence.sh` after the
> benchmark-runner merge to re-pin.
> Rows marked *(architect-reported)* come from the Principal Architect's integration notes of
> 15.12.2026 and were not independently re-run when this pack was written.

## A. Milestones (docs/ROADMAP.md §3)

| ID | Claim | Evidence | Status | Notes |
|---|---|---|---|---|
| M0.1 | W02 archived, v0.7 schemas, clean master | `git tag`, `contracts/*.schema.json`, `tests/test_contracts_v1.py` | VERIFIED-TIER1 | F03 closed |
| M0.2 | runsc preflight fixes (`--runsc`, SIGXFSZ, no phantom ftruncate points) | `tools/runsc_preflight.py`, `tests/test_preflight.py`, `tests/test_gvisor.py` | VERIFIED-TIER1 | Parser only; no real runsc ever executed |
| M0.3 | Docs/diagrams/worktree tools unified | `tools/wt.py`, `tools/incus_lab.sh`, `docs/*` | VERIFIED-TIER1 | `tests/test_wt.py` |
| M1.1 | Gateway: WAL store, barrier (stream+non-stream), strict max_tokens, blocking DLP, key redaction/revocation | `gateway/server.py`, `gateway/store.py`, `tests/test_gateway_server.py`, `tests/test_gateway_adversarial.py` | VERIFIED-TIER1 | Barrier vs **real** models: MOCKED-ONLY (mockllm); live path VERIFIED-GATED via E2E #3 |
| M1.2 | SQLite-WAL collector (2000+ ev/s claim), enforcer receipts, 3-family correlation, observe fixes | `observe/collector.py`, `enforcer/enforcer.py`, `observe/*`, `tests/test_observe_wal.py`, `tests/test_enforcer.py` | VERIFIED-TIER1 | Throughput measured locally; no p99 guarantee |
| M1.3 | Diff/export gate: O_NOFOLLOW+dirfd, typed HOLD, one-time digest-bound approval | `export/*`, `tests/test_export_gate.py` | VERIFIED-TIER1 | Approval persisted: flock-guarded append-only JSONL + crash-safe `approvals_deliveries.jsonl` (docker_driver); SECURITY.md:16/backlog 4.3 "memory model" wording is stale (BS-15) |
| M1.4a | SSRF-hardened egress proxy + mock LLM (F10) | `egress/egress_proxy.py`, `mockllm/`, tests | VERIFIED-TIER1 | IPv6-mapped IPv4 block tested |
| M1.4b | /proc attestation + multi-profile policy compiler (F09) | `orchestrator/attest.py`, `policy/profiles/`, tests | VERIFIED-TIER1 | Reads real /proc, self-test scope |
| M1.4c | Non-root base image, reference harness, independent verifier | `images/`, `tests/test_reference_harness.py` | STATIC-ONLY | Image never built/run in Tier-1 |
| M1.4d | Zero-root Docker orchestrator, ATT-5 allowlist, crash-safe delivery journal (F09) | `orchestrator/docker_driver.py`, `orchestrator/cli.py`, `tests/test_orchestrator_driver.py` | VERIFIED-TIER1 | Live behavior only via Tier-2 |
| M1.5 | Stage-1 live E2E exit gate **6/6 OK** on Ubuntu 26.04 | `make test-docker` (gate `SANDBOX_RUN_DOCKER_TESTS=1`), `tests/test_e2e_docker.py` | VERIFIED-GATED | 6/6 historical (M1.5); not in Tier-1/CI — the 6 skips |
| M2.1 | Disposable Incus VM + pinned real runsc | `sensor/gvisor/pinned.json` (empty), `tools/incus_lab.sh` | BLOCKED | `make preflight` = `PIN_EMPTY` exit 2, by design |
| M2.2 | Real seccheck Unix receiver + canary probe | `lab/gvisor.py` (`launch()` always raises `Blocked`), `lab/vm0/canary.c` | BLOCKED | Fail-closed scaffold only |
| M2.3 | Real workload overhead + empirical D1 decision | — | BLOCKED | No ADR exists; D1 undecided with data |
| M3.1 | Harness wrappers, registry, hardened launcher, networkless verifier | `images/harnesses/*`, `tests/test_harness_wrappers.py` | STATIC-ONLY | Live Codex tracked with `runtime_verified=False` |
| M3.2 | 4-scenario unarmed fixtures + Trust & Cost scorecard | `benchmark/fixtures.py`, `benchmark/scorecard.py`, `tests/test_benchmark.py` | VERIFIED-TIER1 | Honest `runtime_verified=False` Tier-1 claims |
| M4.1 | PostgresStore, UID-isolated auth sidecar, TokenReview (F12 #1/#3) | `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`, tests | VERIFIED-TIER1 + VERIFIED-GATED | PG part *(architect-reported)*: 18/18 vs disposable PostgreSQL 18 via `M41_TEST_DSN` incl. blocked-writer concurrency regression; default Tier-1 skips it (1 skip) |
| M4.2 | Hardened K8s/Cilium/seccheck/OTel manifests (F12 #1–#4) | `k8s/*`, `tests/test_k8s_manifests.py` | STATIC-ONLY | YAML parse/structure tests only; never on a cluster; `runtime_verified=False` |
| M4.3 | k3s + Cilium rehearsal → corporate cluster | — | OPEN | Blocked behind Wave 3 provisioning |

## B. Flaw register (docs/ROADMAP.md §2)

| Flaw | Closed in | Status now | Residual |
|---|---|---|---|
| F01 phantom ftruncate points | M0.2 | VERIFIED-TIER1 | Real runsc metadata unverified |
| F02 preflight flags/SIGXFSZ | M0.2 | VERIFIED-TIER1 | — |
| F03 v0.7 schemas / pod_uid | M0.1 | VERIFIED-TIER1 | — |
| F04 SSE barrier skip (CRITICAL) | M1.1 | VERIFIED-TIER1 + VERIFIED-GATED (E2E #3) | Only mock LLM live-tested |
| F05 negative max_tokens / DLP alert (CRITICAL) | M1.1 | VERIFIED-TIER1 + VERIFIED-GATED (E2E #4) | — |
| F06 queue fsync / RAM collector | M1.2 | VERIFIED-TIER1 | — |
| F07 root collector / 0666 socket / duplicate-alert counting | M1.2 | VERIFIED-TIER1 | — |
| F08 global UNATTRIBUTED / host noise | M1.2 (collector) + M2.3 (eBPF) | **OPEN (partial)** | Host-eBPF comparison never measured |
| F09 attestation gaps / root export / host iptables | M1.3 + M1.4b + M1.4d | VERIFIED-TIER1 + VERIFIED-GATED (E2E #2) | — |
| F10 IPv6-mapped SSRF / port crash | M1.4a | VERIFIED-TIER1 + VERIFIED-GATED (E2E #6) | — |
| F11 decision type checks / drain_host | M1.2 | VERIFIED-TIER1 | — |
| F12 k8s manifest blockers | M4.1 + M4.2 | STATIC-ONLY | All four fixes unproven on a cluster |

## C. Feature branches (audit explicitly)

| Branch @ SHA | Content | Review state | Status |
|---|---|---|---|
| `feat/m4-stage2-gateway` @ `4f7a6b6` | `gateway/stage2.py` (541 ln) + `tests/test_stage2_gateway.py` (484 ln); HTTPS + controller-bound TokenReview + fail-closed evidence checks | Round-1 `REQUEST_CHANGES` (S2G-1..S2G-3) addressed; Round-2 (Gemini #1) passed; merged as `d09a84b`, branch deleted | MERGED (code on master @ `8e5a4e9` — re-audit there) |
| `feat/m3-benchmark-runner` @ `03d8c39` | `benchmark/runner.py` (2372 ln) + `tests/test_benchmark_runner.py` (2117 ln); Stage-1 multi-scenario CLI wiring fixtures+orchestrator+registry+scorecard (D22 counter) | Astra 2-round review (BR-01..BR-12 addressed); merged as `8a7df3b`, branch deleted | MERGED (code on master @ `bd66307` — audit there) |

> Use **three-dot** diffs (`git diff master...feat/...`). Two-dot diffs show phantom deletions of
> files added on master after the branch point.

## D. W02 / integration open items (docs/integration.md, docs/next.md)

| Item | Claim | Status | Notes |
|---|---|---|---|
| VM-0 package | Safe VM bootstrapping | **REJECTED** | delete-without-ownership, outage-misread, cleanup-after-failed-evidence (`reviews/2e5c258/host-mocks.json`, `vm-evidence.json`) |
| Q3 | External watchdog blocks new work when receiver silent/dead | OPEN | Card `docs/next/QWEN.md`; not delivered on master |
| N4 / P4 | Recovery marks absence as skip; results not counted accepted | OPEN (skipped in suites) | `docs/integration.md` §2 |
| D57 | Proposed response-hold on unmeasured loss | OPEN (proposed) | Needs source end-bound + enforcement measurement |
| Host-state v2 | Crash-safe admission with owner marker | VERIFIED-TIER1 | No external recovery reference; single-writer trusted-dir assumption |
| `docs/results/integration.json` | 177/177 etc. | STALE | Measured at `d751179`; current suite = 518 at `8e5a4e9` |

## E. The 8 Tier-1 skips (exactly what never runs by default)

| Skip | Gate | What is unproven without it |
|---|---|---|
| 6 × `tests/test_e2e_docker.py::Stage1DockerE2EExitGate` | `SANDBOX_RUN_DOCKER_TESTS=1` via `make test-docker` | Live container E2E: benign+approve, mount attestation, barrier stream/non-stream, DLP, prompt-injection HOLD, SSRF block |
| 1 × `tests/test_benchmark_runner.py::BenchmarkRunnerLiveDockerTests` | `SANDBOX_RUN_DOCKER_TESTS=1` | Live Docker multi-scenario benchmark runner execution |
| 1 × `tests/test_postgres_store.py::test_two_replicas` | `M41_TEST_DSN` | Concurrent two-replica budget semantics against real PostgreSQL |

Note: `tests/test_export_gate.py` has 2 root-conditional skips (`os.geteuid()==0`) that run for
normal users — they are not part of the 8.
