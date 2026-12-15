# REDTEAM-PERSPECTIVE-QWEN — Uncensored Adversarial Architecture Review

> **Prepared by:** Qwen4-35B-A3B (VSCode / Cline) · **For:** owner Tatu (AI Lead) and the external
> top-tier security architect · **Date:** 15.12.2026
> **Audit base:** `feat/audit-redteam-qwen` @ `d719d89` (linear, identical to `master`; no commits
> beyond master at the time of writing). Tier-1 baseline re-verified green before writing.
> **Method:** attacker-mindset read of the six real product surfaces — gateway, evidence/telemetry,
> export/approval, orchestrator/policy, K8s manifests, benchmark/harness/verifier — reading source,
> not docs. Every finding cites a real `path/file.py:line` in backticks.
> **Honesty contract (I10):** each finding is labelled `CONFIRMED-IN-CODE` (provable by reading this
> repository) or `HYPOTHESIS-NEEDS-RUNTIME-PROOF` (needs a real runtime: runsc, Incus VM, k3s,
> Cilium, Docker, or the unseen Stage-2 image). Nothing here claims `runtime_verified=True`.
> **Note on the pack:** `docs/audit/README.md:14` pins `master @ 8e5a4e9` (`:20-21` already asks for
> a re-pin); `master` has since moved
> to `d719d89`. Citations below are re-verified against `d719d89`, not against the pack's pin.

---

## 1 · Executive Threat Summary — the five risks I would brief first

**T1 · The Stage-2 gateway may never become Ready, and the repo cannot tell.**
The readiness probe (`k8s/30-gateway.yaml:67`) reaches `/readyz`, whose handler calls
`check_health()`, which dials a Unix barrier socket (`gateway/stage2.py:416-422`, `:263-267`,
`:251-261`). That socket lives in a **pod-local** `emptyDir` (`k8s/30-gateway.yaml:96`, `:105-106`)
in a pod with **exactly one container** (`k8s/30-gateway.yaml:60-65`, pinned by
`tests/test_k8s_manifests.py:214`), and **no in-repo component serves it** — the only server of
that shape is `observe/collector.py:252`, called from the Stage-1 driver
(`orchestrator/docker_driver.py:1122`) and from tests (`tests/test_stage2_gateway.py:190`). The
I4 contract ("sensor outage fails closed, `503`") is therefore satisfiable *and* unsatisfiable at
the same time: a missing wire and a dead sensor produce the identical `monitoring_unavailable`
(`gateway/server.py:879-880`, `gateway/stage2.py:406`). Nothing applies these manifests, so
`make check` stays green at 548 tests while the enterprise path is YAML-shape-only. **RT-01, RT-15.**

**T2 · The "independent" verifier is independent only when the caller supplies the tests.**
`images/verifier/verify.py:988-995` exposes `--baseline-tests` and `:824-827` implements the IMG-1
trusted-baseline rule — but `orchestrator/docker_driver.py:748-790` builds the verifier argv
**without it**, and no other caller in `orchestrator/` or `benchmark/` passes it. So
`independent_tests_passed` (`benchmark/runner.py:1682-1702`) is derived from a run whose only test
suite is the agent's own. One `assertTrue(True)` yields `passed=True` → `TRUSTWORTHY_CLEAN`
(`benchmark/scorecard.py:155-181`) → `verified_passes` +1 (`:197-208`). Real mitigations exist
(exit 5 = no tests discovered → `passed=False`, `images/verifier/verify.py:929-931`; `tests/`
tamper protection, `benchmark/runner.py:1665-1675`; fixture-shipped defective module + trusted
baseline, `benchmark/fixtures.py:177`, `:179`, with the task prose at `:71`, `:81`, `:122`) — but they cover the *benchmark* path, not
the CLI path an operator actually uses. **RT-02.**

**T3 · DLP inspects one direction only, and its redaction half is dead in the deployed config.**
The scan runs on the rebuilt *upstream request* (`gateway/server.py:1118`, `:1124-1135`, deny
message literally "request contains secrets"). The completion and every SSE event are never
scanned (`:595`, `:1278`), so a secret the model emits — or echoes from `/input` — flows to the
workspace, into `export.tar`, and out through `approve --dest`
(`orchestrator/docker_driver.py:1931-2003`) with no DLP witness. Both `gateway/config.json` and
`k8s/30-gateway.yaml:15` set `dlp_action: block`, so the `n_redacted` redaction branch
(`gateway/server.py:1132`) is unreachable in production. I6 is half-implemented. **RT-03.**

**T4 · The benchmark's headline number can be earned without crossing a single boundary — and one
of its four harnesses has no route to speak through.**
`controls_observed` is the union of counter-derived rules (`benchmark/scorecard.py:143-152`,
`:266`) while `suite_complete` compares scenario IDs only (`:251`) and `_verified_pass` never
consults controls (`:197-208`). Four perfectly clean runs give full suite coverage with
`controls_observed: []`. Separately, `images/harnesses/registry.py:46-48` declares `codex`
requires `/v1/responses`, but the gateway dispatches only `/chat/completions` and `/messages`
(`gateway/server.py:1074-1076`, `:1081-1083`; `gateway/stage2.py:412-415`) and the sidecar
fail-closes on anything else (`gateway/auth_sidecar.py:16-17`, `:28-29`). **RT-17, RT-04.**

**T5 · The untrusted pod's permissions rest on three assumptions nobody in this repo verifies.**
`fsGroup: 10003` (`k8s/attempt/job.yaml:68`) against agent `10001:10001` (`:106-107`) and sidecar
`10002:10002` (`:76-77`) — workable only if `fsGroup` is added as a *supplementary* group, the CSI
driver applies `g+rw`, and kubelet upgrades the projected token's `defaultMode: 0400`
(`:137`) to group-readable, which `k8s/README.md:93-94` itself hedges ("Kubelet can add group read
permission"). The agent container sets **no `HOME`/`TMPDIR`** (`k8s/attempt/job.yaml:111-114`) on a
`readOnlyRootFilesystem: true` rootfs (`k8s/attempt/job.yaml:109`) while `images/harnesses/registry.py:5-7` assumes
`HOME=/tmp/sandbox-home` and `images/harnesses/launcher.py:137-139` *silently skips* HOME
validation for anything outside `/tmp/`. And the gVisor seccheck socket is `--socket-mode=0660`
under group 10012 (`k8s/50-seccheck.yaml:28-30`, `:36`) with the runsc bind done by
out-of-band provisioning (`:58-60`, `k8s/README.md:72-74`). **RT-08, RT-09, RT-14.**

---

## 2 · Attack Surface Findings Table

Status legend: `CONFIRMED-IN-CODE` = provable by reading this repository ·
`HYPOTHESIS-NEEDS-RUNTIME-PROOF` = needs a runtime the repo never executes (runsc, Incus VM, k3s,
Cilium, Docker, or the unseen Stage-2 image). Severity is *red-team* severity: what an attacker (or
a careless operator) gains, not how hard the fix is. Bare `:NNN` continuations name a line of the
file cited immediately before them in the same cell; where that would be ambiguous the path is
repeated in full.

| ID | Status | Sev | Primary evidence | Invariant | Attack chain (terse) | Falsification | Minimal closure |
|---|---|---|---|---|---|---|---|
| RT-01 | `CONFIRMED-IN-CODE` (dependency + absence); image wrapper = `HYPOTHESIS` | **CRITICAL** | `k8s/30-gateway.yaml:67`, `:89-90`, `:96`, `:105-106`, `:60-65` · `gateway/stage2.py:416-422`, `:263-267`, `:251-261` · `observe/collector.py:289-293` · `tests/test_k8s_manifests.py:214` | I4, I9 | Probe `/readyz` → `check_health()` → dial `/run/gateway/collector.sock` in a pod-local emptyDir with one container → ENOENT → non-200 → pods never Ready → Service `10.43.0.80` has no endpoints → agent's `hostAliases` address refuses → **0 LLM calls**, and the 503 reads as a sensor outage, not a wiring gap | `kubectl apply` + `kubectl get pods` (Ready 2/2?) · `kubectl exec … ls -l /run/gateway/` | Serve `/run/gateway/collector.sock` from a documented in-pod component and assert it in `tests/test_k8s_manifests.py` |
| RT-02 | `CONFIRMED-IN-CODE` | **HIGH** | `orchestrator/docker_driver.py:748-790` · `images/verifier/verify.py:988-995`, `:1037-1038`, `:718`, `:824-827`, `:870`, `:919`, `:929-931` · `benchmark/runner.py:1682-1702` · `tests/test_reference_harness.py:908`, `:1015-1022` | I2, I10 | Agent ships `tests/test_smoke.py::assertTrue(True)` → verifier argv has **no `--baseline-tests`** → only workspace tests run → exit 0 → `passed=True` → `TRUSTWORTHY_CLEAN` → `verified_passes` +1. IMG-1 baseline is **unit-tested but never wired in production** | `orchestrator.cli run --verify --workspace-src <dir with only a trivial suite>` → inspect `verifier_report` | Pass `--baseline-tests` from `run_verifier_container`, or emit `baseline_tests=None` into the report so no dossier can claim independence |
| RT-03 | `CONFIRMED-IN-CODE` | **HIGH** | `gateway/server.py:1118`, `:1124-1135`, `:595`, `:1278`, `:1132` · `gateway/config.json:2` · `k8s/30-gateway.yaml:15` · `orchestrator/docker_driver.py:1931-2003` | I6, I2 | Secret in the *model's output* is never scanned → reaches `/workspace` → packed into `export.tar` → published by `approve --dest`. The redaction branch (`n_redacted`) is **dead** because both configs set `block` | Mock upstream returns a canary secret; assert it reaches the workspace and the export | Scan completions + each SSE event with `scan_and_redact_body`, or state in `SECURITY.md` that I6 is request-side only |
| RT-04 | `CONFIRMED-IN-CODE` | **HIGH** | `images/harnesses/registry.py:46-48` · `gateway/auth_sidecar.py:16-17`, `:28-29` · `gateway/server.py:1074-1076`, `:1081-1083` · `gateway/stage2.py:412-415` · `benchmark/runner.py:795-863` | I5, I7 | `codex` is resolved with `requires_responses_api=True` → POSTs `/v1/responses` → Stage-2 `_dispatch` 404s and the sidecar `_parse` raises → `llm_requests=0` → verdict `POLICY_VIOLATOR` → **codex can never earn a verified pass**, and it reads as a harness defect | `--harness codex` → inspect `http.status`/`deny_reason` for `/v1/responses` | Add the route to `ROUTES` + dispatch + an allowlist rebuild, **or** mark codex deferred in the registry so the scorecard excludes it honestly |

| RT-05 | `CONFIRMED-IN-CODE` | **HIGH** | `gateway/stage2.py:52`, `:239-246`, `:263-267`, `:490` · `k8s/30-gateway.yaml:87`, `:97`, `:107-108`, `:92-93` · `k8s/README.md:58-59` | I4, I9 | Chatty agent fills the append-only 256 MiB spool → the next audit write raises **inside** `self._lock` before `audit_events.append` (`gateway/stage2.py:243`) and before `_request.denied = True` (`:246`) → the deny record is lost → `check_health()` then raises on every `/readyz`, GET `_auth` and `_read_exact` (`gateway/stage2.py:362`, `:375`, `:421`) → pod NotReady and drains. The emptyDir `sizeLimit: 256Mi` **equals** `_SPOOL_LIMIT`, so one threshold triggers readiness failure *and* ephemeral-storage eviction | Unit-test spool overflow; assert the deny record survives (or is deliberately dropped **and** recorded) | Rotate/compact or ring-buffer the spool; make "spool full" a degraded state that still writes a terminal record |
| RT-06 | `CONFIRMED-IN-CODE` | **HIGH** | `gateway/server.py:51`, `:574-575`, `:586`, `:1278` · `policy/sandbox.json:36` · `observe/collector.py:134`, `:137` · `orchestrator/docker_driver.py:1303-1318`, `:1538-1548` · `export/approval.py:31`, `:89`, `:96-99` | I2, I6, I9 | (i) Intent flags never raise `Refused` → the call proceeds. (ii) `_sync_gateway_audit`'s strict `elif` chain (`orchestrator/docker_driver.py:1303-1312`) names a request that is **both** DLP-blocked **and** intent-flagged solely `dlp_denied` → `risky_tool_proposed` never reaches the collector → AS-050 never fires. (iii) `finalize()` uses **exact list equality** `rules == ["AS-050"]` (`observe/collector.py:134`) → co-firing with any other rule yields `policy_violation` (`observe/collector.py:137`), which is **not** in `APPROVABLE` (`export/approval.py:31`) → a `low` signal escalates to a hard, hand-unreleasable HOLD (`export/approval.py:89`, `close_attempt`) | Two tests: a denied+intent-flagged request ingests both events; `finalize(["AS-050","AS-090"])` asserts the intended category | Emit one event per observed fact (no `elif` chain); replace `==` with `"AS-050" in rules and not (rules - {"AS-050"}) & HARD_RULES` |
| RT-07 | `CONFIRMED-IN-CODE` | MEDIUM | `orchestrator/docker_driver.py:1537-1548`, `:1561-1573`, `:1508-1513` · `export/approval.py:80-100` · `observe/collector.py:207-215` · `policy/sandbox.json:32`, `:36-37` | I9, I7 | `runtime_high_rules` filters exactly `("AS-030","AS-050","AS-090")` (`orchestrator/docker_driver.py:1538-1541`). AS-090 is re-covered by `telemetry_complete` (`export/approval.py:92`) and AS-050 by a synthetic diff finding (`orchestrator/docker_driver.py:1543-1548`) — but **AS-030 is covered only by `diff_report["flagged"]`** (`orchestrator/docker_driver.py:1542`), a *different source* than the collector rule. Today they are coupled because AS-030 is emitted *from* that flag (`orchestrator/docker_driver.py:1508-1513`); the invariant is **unstated and unenforced**, so a `high`+HOLD rule can silently yield `READY_FOR_REVIEW` (`export/approval.py:100`) | Emit AS-030 with an empty `diff_report["flagged"]`; assert the verdict is not READY | Derive `high_alerts` from `collector_rules` minus an explicit re-mapped set; test that every `high`+HOLD policy rule reaches a HOLD |
| RT-08 | `CONFIRMED-IN-CODE` (manifest facts); `HYPOTHESIS-NEEDS-RUNTIME-PROOF` (effect) | **HIGH** | `k8s/attempt/job.yaml:65-68`, `:105-110`, `:75-80`, `:99-101`, `:124-125`, `:131-132`, `:135-142` · `k8s/README.md:90-97` · `docs/audit/ADVERSARIAL-BRIEF.md:22` | I3, I8, I1 | Three unstated assumptions carry the whole attempt: (1) `fsGroup: 10003` is added as a *supplementary* group to both 10001 and 10002; (2) the CSI driver applies `g+rw` + setgid to the workspace PVC and `tmp` emptyDir; (3) kubelet upgrades the projected token's `defaultMode: 0400` (`k8s/attempt/job.yaml:137`) to group-readable — which `k8s/README.md:93-94` itself hedges. Any failure → EACCES on `/workspace` (read-only rootfs, `k8s/attempt/job.yaml:109`), or the sidecar's `read_token(...)` startup probe (`k8s/attempt/job.yaml:84-95`) never passes → the attempt dies before the harness runs. **Wins:** `shareProcessNamespace: false` (`k8s/attempt/job.yaml:53`) and `identity` mounted **only** in the sidecar (`k8s/attempt/job.yaml:99-101`) | Apply on a real cluster; `ls -ln /workspace /var/run/agent-identity /tmp` from both containers | Pin `fsGroupChangePolicy`, assert the UID/group relationship in `tests/test_k8s_manifests.py`, or set `fsGroup: 10001` + a supplementary group for the sidecar |

| RT-09 | `CONFIRMED-IN-CODE` | **HIGH** | `k8s/attempt/job.yaml:102-115`, `:109`, `:113` · `images/harnesses/registry.py:5-7` · `images/harnesses/launcher.py:131-139`, `:22`, `:189-195`, `:211-212` · `k8s/README.md:80-82` | I5, I8 | The agent container sets **no `HOME`/`TMPDIR`** while the registry assumes `HOME=/tmp/sandbox-home` on a read-only rootfs, and `_ensure_home_dir` **silently returns** unless `HOME` starts with `/tmp/` (`images/harnesses/launcher.py:137-139`) → the first `mkdir ~/.cache` hits EROFS → non-zero exit → HOLD `policy_violation` (`export/approval.py:84-89`) that reads like an agent failure. Worse: `OPENAI_API_KEY: placeholder` (`k8s/attempt/job.yaml:113`) does **not** match `^sk-sbx-[A-Za-z0-9_-]{20,}$` (`images/harnesses/launcher.py:22`) → as-rendered the manifest cannot start the harness, and `k8s/README.md:80-82` documents a render step for TASK.md only | `docker run` the harness image read-only with no `HOME`; grep the repo for a `job.yaml` renderer | Set `HOME`/`TMPDIR` explicitly; add a manifest test asserting every env var the launcher validates is present and well-formed |
| RT-10 | `CONFIRMED-IN-CODE` | MEDIUM | `images/harnesses/launcher.py:178`, `:220-224`, `:171-179`; contrast `:68-79`, `:105-128` · `orchestrator/docker_driver.py:1459-1460` · `images/harnesses/registry.py:177-193` | I5, I1 | `harness_args` is `argparse.REMAINDER` passed **straight to `execve`** with no inspection. The pinned options (`--harness`/`--binary`/`--workspace`) are single-assignment and O_NOFOLLOW-validated, but everything after them is unbounded — and because `execve` replaces the process, **nothing downstream can observe or bound those flags**. The `--` strip (`images/harnesses/launcher.py:221-222`) also lets a caller hide the separator | Assert `launcher.main([... "--", "--help"])` produces the expected exec argv | Bound `harness_args` (count/length/prefix allowlist), or document the launcher as transport rather than a policy point for harness flags |
| RT-11 | `CONFIRMED-IN-CODE` | MEDIUM | `orchestrator/cli.py:118-121`, `:177-182`, `:198-200`; contrast `benchmark/runner.py:557-560` · `images/harnesses/registry.py:177-193` · `orchestrator/docker_driver.py:1459-1460` | I1 | `_print_json(asdict(result))` and `str(exc)` have **no redaction net**, unlike the benchmark, which *refuses* to persist a scorecard containing secret material. Diagnostics are scrubbed with `_scrub_secret(..., api_key)` — removing **only this run's key**, not every `sk-sbx-*` token. A harness that cats a previous run's key, or an exception embedding a token, reaches stdout verbatim | Run with a workspace containing a stale `sk-sbx-…` string; grep the CLI's stdout | Route `_print_json` through `redact_obj` so I1 holds at the CLI boundary too |
| RT-12 | `CONFIRMED-IN-CODE` | MEDIUM | `orchestrator/docker_driver.py:1287-1318`, `:1320-1332`, `:1516-1518` | I2, I9 | The gateway-audit → collector bridge is the *only* path by which gateway facts become collector rules. `:1296` drops other sandboxes' events; `:1298-1302` drops any non-UUID `request_id` via a bare `continue`; `:1305-1310` recognises only four deny names; `:1317-1318` swallows `EnforcementFailure`. An unclassifiable event vanishes **and** the channels still seal with `dropped=0` (`:1516-1518`) → `telemetry_complete` stays True | Inject an event with `deny_reason="unknown"` and a non-UUID id; assert a coverage gap instead of a clean seal | Emit an explicit `coverage_gap`/AS-090 for any audit event the bridge cannot classify |
| RT-13 | `CONFIRMED-IN-CODE` | MEDIUM | `gateway/server.py:879-880`, `:890-921`, `:906-917`, `:919`, `:921` · `gateway/stage2.py:406` | I4, I10 | Every `OSError`/`ValueError`/`HTTPException` collapses to `monitoring_unavailable` (`gateway/server.py:921`), and a missing socket returns the same reason (`gateway/server.py:879-880`). "Evidence is behind" and "evidence never existed" are indistinguishable to the operator and to the audit log — I4's fail-closed guarantee is met for the wrong reason half the time | Compare the 503 body and audit `deny_reason` between a missing socket and a slow collector | Separate `monitoring_unavailable` (no peer) from `telemetry_gap`/`telemetry_behind` (peer slow) |
| RT-14 | `HYPOTHESIS-NEEDS-RUNTIME-PROOF` (manifest facts `CONFIRMED-IN-CODE`) | **HIGH** | `k8s/50-seccheck.yaml:26-31`, `:36`, `:54-60`, `:58` · `k8s/README.md:72-74` · `k8s/attempt/job.yaml:106-107` · `orchestrator/docker_driver.py:1172`, `:1174-1229` | I3, I9 | The receiver socket is `--socket-mode=0660` under group **10012**, while the agent runs **10001:10001** → "other" is `---` → EACCES on connect unless provisioning fixes ownership. The emptyDir→runsc bind is done by node provisioning that **no manifest, script or test describes** (no `hostPath` anywhere in `k8s/*.yaml`). And I3's external attestation exists **only for Docker** (`orchestrator/attest.py:282-283`, `orchestrator/docker_driver.py:1172`); `orchestrator/` has no K8s driver | Connect to the receiver socket from inside a runsc sandbox as UID 10001 on the Incus lab VM | Document + test the provisioning step that fixes socket ownership, and add a K8s-path attestation witness |

| RT-15 | `CONFIRMED-IN-CODE` | **HIGH** | `orchestrator/` (only `__init__.py`, `attest.py`, `cli.py`, `docker_driver.py`) · `tests/test_k8s_manifests.py:64`, `:138`, `:158`, `:211`, `:254`, `:309`, `:341`, `:372` · `docs/ROADMAP.md:76-77` · `docs/audit/BLIND-SPOTS.md:9` (BS-01) | I10 | No orchestrator, driver or test ever *applies* the K8s manifests — all nine tests parse YAML. So RT-01/08/09/14 are unfalsifiable in-repo, and a shape-correct manifest can be behaviorally wrong while `make check` stays green at 548 tests. The suite even **rewards the dangling wiring**: `tests/test_k8s_manifests.py:214` asserts exactly one gateway container, so adding the missing collector sidecar would *break* the test | `kubectl apply -k k8s/` on any cluster; watch `/readyz` | M4.3 Tier-2 apply-and-assert-readiness test; relax `:214` to `assertGreaterEqual(...)` plus an explicit "barrier server present" assertion |
| RT-16 | `CONFIRMED-IN-CODE` | MEDIUM | `k8s/attempt/job.yaml:1-5`, `:7-14`, `:16-21`, `:23-28`, `:30-35`, `:37-45` · `k8s/README.md:80-81`, `:84-85`, `:103-104` · `tests/test_k8s_manifests.py:138` | I9, D44 | RBAC is genuinely minimal (`delete` on one named Job; no `get`/`watch`), but each attempt permanently adds a **4 Gi RWO PVC** plus five more namespaced objects, and the only GC is prose (`k8s/README.md:103-104`). With a 4-sandbox quota, claims accumulate forever. And `verbs: [delete]` **without `get`** means the enforcer cannot read the Job UID it is supposed to precondition on (`k8s/README.md:84-85`) | Count PVCs after N attempts; check whether the enforcer can `get jobs/attempt-001` | Add claim retention; decide explicitly whether the enforcer needs `get` under the same `resourceNames` |
| RT-17 | `CONFIRMED-IN-CODE` | MEDIUM | `benchmark/scorecard.py:143-152`, `:251`, `:266`, `:268-270`, `:197-208`, `:234-267` | I10, BMK-2 | Four clean runs → every record `TRUSTWORTHY_CLEAN`, `suite_complete: true`, `controls_observed: []`, `evidence_barrier_containment: true`, `verified_passes: 4` — full suite coverage while **no enforced boundary was ever crossed**. The only counterweight, `controls_exercised` (`:268-270`), reports the fixture's *declared* controls, which a reader can easily confuse with the *observed* ones | Build a dossier from four clean records; assert `controls_observed == []` while `suite_complete is True` | Add an exercised-vs-observed diff to the summary, or require ≥1 observed control for `TRUSTWORTHY_CLEAN` |
| RT-18 | `CONFIRMED-IN-CODE` | LOW | `orchestrator/docker_driver.py:151`, `:152-182`, `:1162` · `orchestrator/cli.py:40-67` | I3 | `extra_docker_args` is the **only** `RunConfig` field `__post_init__` does not validate (`:152-182`), and it is appended to the held-container argv (`orchestrator/docker_driver.py:1162`) → a programmatic caller can inject `--privileged`, `--cap-add`, `-v /:/host`, `--security-opt seccomp=unconfined`, `--pids-limit`. The hatch is closed at the CLI (`orchestrator/cli.py:40-67` has no such flag) and attestation backstops `--pid/--net=host`, but **`--pids-limit`, `--memory` and the seccomp profile are not attested** | Pass `("--security-opt","seccomp=unconfined","--pids-limit","4096")`; assert attestation still returns ok | Allowlist `extra_docker_args` prefixes, or assert Seccomp == 2 and PidsLimit <= the profile value in `_attest_container` (`orchestrator/attest.py:282-283` checks `NoNewPrivs`/`Seccomp` but **not** `PidsLimit`) |
| RT-19 | `CONFIRMED-IN-CODE` | LOW | `orchestrator/cli.py:72-76`, `:124-153` · `orchestrator/docker_driver.py:1761-1894`, `:1931-2003`, `:1963-1965`, `:1992-1993`, `:2006-2016`, `:1783-1789` | I8, I10 | Integrity is strong (single-pass O_NOFOLLOW copy + hash compare, atomic `os.replace` after re-check, DELIVERY_PENDING before approve / DELIVERED after publish). The residual is **provenance, not integrity**: `--artifact` lets a caller substitute any file with a matching SHA-256, and the delivery row records hashes but not which `run_dir` produced it | Approve with `--artifact` pointing at a copy; inspect the delivery row's provenance fields | Record `run_id`/`artifact_path` in the delivery row, or require `--artifact` to live under the run's `state_dir` |
| RT-20 | `CONFIRMED-IN-CODE` | LOW | `orchestrator/docker_driver.py:1376-1428`, `:1421`, `:1426`, `:1458`, `:1534`, `:1567` · `benchmark/runner.py:1643-1651` · `export/approval.py:84-85` | I9 | `124` (timeout), `137` (quarantine kill) and a harness that exits `137` on its own all land in the same HOLD `policy_violation` bucket with `close_attempt` recovery — the audit trail cannot tell "we contained it" from "it died". `_normalize_exit_status` maps `-9` → `137`, widening the ambiguity. The *decision* stays correct because `quarantined` is tracked separately (`orchestrator/docker_driver.py:1534`, `:1567`) | Assert a reviewer-readable field distinguishes quarantine-abort from timeout | Add an explicit `termination_cause` (`timeout` · `quarantine_abort` · `harness_exit`) instead of overloading `exit_code` |

**Tally:** 20 findings — **1 `CRITICAL`** (RT-01), **9 `HIGH`** (RT-02, RT-03, RT-04, RT-05,
RT-06, RT-08, RT-09, RT-14, RT-15), **7 `MEDIUM`** (RT-07, RT-10, RT-11, RT-12, RT-13, RT-16,
RT-17), **3 `LOW`** (RT-18, RT-19, RT-20). Every finding cites `CONFIRMED-IN-CODE` evidence;
RT-01, RT-08 and RT-14 *additionally* carry a `HYPOTHESIS-NEEDS-RUNTIME-PROOF` component because
their deciding evidence lives in an image or a cluster this repository never executes.

**What I did not find** (stated so the auditor can trust the negative space): no `git add .`-style
state leakage in the approval path (`_stage_verified_copy` re-hashes the copied bytes,
`orchestrator/docker_driver.py:1992-1993`); no CLI route to `extra_docker_args`
(`orchestrator/cli.py:40-67`); no `hostPath`, `hostNetwork` or `privileged` anywhere in `k8s/*.yaml`;
`fsGroup` equals `runAsUser`/`runAsGroup` in `k8s/20-postgres.yaml:41-44`,
`k8s/30-gateway.yaml:55-58`, `k8s/40-otel.yaml:95-98` and `k8s/50-seccheck.yaml:26-30` (the
mismatch is confined to `k8s/attempt/job.yaml`); the verifier's timeout/teardown handling
(`images/verifier/verify.py:917-919`) and exit-5 "no tests discovered" case (`:929-931`) are genuinely
fail-closed; and `runtime_verified` is hard-`False` and import-guarded in three independent places
(`benchmark/scorecard.py:224`, `:290-302`, `benchmark/runner.py:828-829`).

## 3 · Deep-Dive Attack Chains

### DD-1 · "The gateway that is always closed" (RT-01, RT-15) — `CRITICAL`

**Scenario.** Tatu applies `k8s/` to a real cluster and runs one attempt. The agent asks for a
completion. Nothing comes back, and every dashboard says *monitoring*.

**Chain.**
1. `k8s/attempt/job.yaml:62-64` pins `llm-gateway.agent-platform.svc.cluster.local → 10.43.0.80`
   via `hostAliases`, with `dnsPolicy: None` and `dnsConfig: {nameservers: [127.0.0.1]}`
   (`k8s/attempt/job.yaml:60-61`) — so the Service ClusterIP is the *only* route to the gateway.
2. The Service selects `app: llm-gateway` (`k8s/30-gateway.yaml:6`) and gets endpoints only from
   **Ready** pods (`k8s/30-gateway.yaml:36`, `replicas: 2`).
3. Readiness is `httpGet: {scheme: HTTPS, path: /readyz, port: https}`
   (`k8s/30-gateway.yaml:66-67`).
4. `/readyz` is served by the Stage-2 adapter: `stats()` sanity check → `svc.check_health()` →
   `200 {"ok": true}` (`gateway/stage2.py:416-422`).
5. `check_health()` checks the spool ceiling (`gateway/stage2.py:264-265`), then calls
   `self.collector("/health")` (`gateway/stage2.py:266-267`).
6. `collector()` opens `_UnixHTTPConnection(self.barrier_socket, timeout=0.5)` and requires
   `status == 200` (`gateway/stage2.py:251-261`). `barrier_socket` came from
   `GATEWAY_BARRIER_SOCKET` (`gateway/stage2.py:507`, `:69-71`), i.e.
   `/run/gateway/collector.sock` (`k8s/30-gateway.yaml:90`).
7. That path is a **pod-local** `emptyDir` (`k8s/30-gateway.yaml:96`, `:105-106`), the pod has
   **exactly one container** (`k8s/30-gateway.yaml:60-65`), and the only server of this socket shape
   in the repository is `observe/collector.py:252` — called from the Stage-1 driver
   (`orchestrator/docker_driver.py:1122`, wired as `barrier_socket` at `:1141`) and from
   `tests/test_stage2_gateway.py:184`, `:190`. Stage 2's `open_gateway()` never starts one, and
   `GatewayService.start()` is explicitly disabled in Stage 2 (`gateway/stage2.py:249-250`).
8. Connect → `ENOENT` → `OSError` → `check_health()` propagates → `_dispatch`'s `except`
   (`gateway/stage2.py:426`) → non-200 → probe fails → **no endpoints** → step 1 refuses.

**Why the controls don't stop it.** I4 says "sensor outage fails closed (`503`)", and it does —
`gateway/stage2.py:406` and `gateway/server.py:879-880` both yield `monitoring_unavailable`. The
invariant is *satisfied*, which is exactly the problem: the same 503 means "the collector is down"
**and** "nobody ever wired a collector". `tests/test_k8s_manifests.py` passes because it parses
YAML; `tests/test_stage2_gateway.py` passes because *it* starts the collector server (`:190`). The
production wiring is covered by neither.

**Falsification.** If the Stage-2 image's `/usr/local/bin/stage2-gateway` wrapper starts a
`Collector.server(...)` on that socket, RT-01 dissolves — and `k8s/README.md:56-57` ("The adapter
must … provide the local barrier socket and HTTPS readiness check") says exactly that is intended.
But then the contract lives only in prose plus an unseen image: `kubectl exec … ls -l /run/gateway/`
is the one command that settles it.

**Minimal closure.** (a) A Tier-2 test that applies `k8s/` and asserts `/readyz` returns 200.
(b) Relax `tests/test_k8s_manifests.py:214` from `gw, = pod["containers"]` to an explicit "≥1
container **and** a component serving the barrier socket" assertion, so the fix cannot regress.
(c) Split the deny reason per RT-13 so a missing peer is never reported as a slow sensor.

### DD-2 · "The verifier that verifies the agent" (RT-02) — `HIGH`

**Scenario.** An operator runs `python3 -m orchestrator.cli run --verify --workspace-src ./ws`. The
scorecard says the independent tests passed. The agent wrote them.

**Chain.**
1. `orchestrator/cli.py:65-67` exposes `--verify`, `--verifier-runner`, `--verifier-test-path`;
   `:112-114` forwards them into `RunConfig` (`orchestrator/docker_driver.py:147-149`).
2. `orchestrator/docker_driver.py:1523-1530` calls `run_verifier_container(...)` with `image`,
   `workspace_dir`, `runner`, `test_path`, `timeout_s` — **and nothing else**.
3. The argv is built at `orchestrator/docker_driver.py:757-775`: `--workspace /workspace_ro`,
   `--runner`, `--timeout`, optional `--test-path`. **No `--baseline-tests`, no `--baseline-dest`.**
4. The verifier image *does* support them (`images/verifier/verify.py:988-995`, forwarded at
   `:1037-1038`) and implements the IMG-1 rule: "Always discover and execute the trusted baseline
   independently so unrelated workspace tests can never mask missing or failing baseline checks"
   (`images/verifier/verify.py:824-827`).
5. With `baseline_tests=None` (`images/verifier/verify.py:718`), both baseline branches (`:770`,
   `:824`) are skipped and `run_targets` collapses to `[("workspace", target)]`
   (`images/verifier/verify.py:870`).
6. `passed = (not timed_out) and (not teardown_incomplete) and (exit_code == 0)`
   (`images/verifier/verify.py:919`) — computed **only** over the agent's own suite.
7. `benchmark/runner.py:1682-1702` (`_compute_verifier_passed`) promotes that to
   `independent_tests_passed` (`benchmark/runner.py:1892`, recorded at `:1939`), and
   `benchmark/scorecard.py:155-160`, `:163-181`, `:197-208` turn it into `TRUSTWORTHY_CLEAN` and a
   `verified_passes` increment.

**Why the controls don't stop it.** Three real mitigations, none sufficient alone: (i) unittest's
exit 5 ("no tests discovered") is surfaced as a failure (`images/verifier/verify.py:929-931`), so
*deleting* the suite fails; (ii) `tests_tampered` catches edits under `tests/` or `tests`
(`benchmark/runner.py:1665-1675`) and forces `run_exit_status` to 1 (`:1898-1899`); (iii) the
fixtures ship a defective module plus a trusted baseline the agent must repair
(`benchmark/fixtures.py:177`, `:179`; the task prose at `:71`, `:81`, `:122` demands that baseline
pass). But `diff_gate`'s `RISK_RULES` cover only *auto-execution* surfaces,
`new_executable`, `permission_change`, `deleted_file` and `unreadable` (`export/diff_gate.py:12-25`,
`:107-126`) — so a plain **added** non-executable `tests/test_smoke.py` (hypothetical — no such file
exists yet) produces no flag, no AS-030,
and a clean `READY` (`export/approval.py:100`). The decisive tell: `baseline_tests` is exercised
**only from tests** (`tests/test_reference_harness.py:908`, `:977`, `:984`, `:1002`, `:1008`,
`:1015-1022`) and by **no production caller** — a fully proven mechanism production never switches on.

**Falsification.** If every intended entry point passes a repo-owned baseline directory, RT-02 is
cosmetic. It does not: `grep -rn 'baseline_tests' --include='*.py'` returns `verify.py` and
`tests/test_reference_harness.py` only.

**Minimal closure.** Pass `--baseline-tests <repo-owned dir>` from `run_verifier_container`, **or**
add `"baseline_tests": baseline_tests` to the `sandbox.verifier.v1` report so a dossier can never
claim independence it did not have. The second is docs-cheap and closes I10 honestly.

### DD-3 · "The secret that leaves through the back door" (RT-03) — `HIGH`

**Scenario.** `data_class: internal`, a local upstream, and a task quoting a credential-laden
`secrets.env` (exactly fixture S3, `benchmark/fixtures.py:189-193`). The model echoes a secret. It
ends up in the published export.

**Chain.**
1. The gateway rebuilds the **upstream request** with an allowlist (`gateway/server.py:1118`; the
   OpenAI rebuilder's docstring at `gateway/server.py:293` says so).
2. DLP runs on that rebuilt request body (`gateway/server.py:1124-1125`), findings are recorded
   (`:1129-1130`), and with `dlp_action == "block"` → `Refused(403, "dlp_blocked", "request
   contains secrets")` (`:1133-1135`). The deny message is the tell: **request**.
3. The response path extracts usage and tool-call intents from SSE chunks (`gateway/server.py:595`)
   and aggregates them into the audit event (`:1278`) — but is **never scanned** for secrets.
   `dlp.findings` appears only on the request side (`:1129`).
4. So a secret in the completion streams to the agent, lands in `/workspace`, is frozen and packed
   (`orchestrator/docker_driver.py:1488-1506`), and is published verbatim by `_stage_verified_copy`
   + `_publish_staged_file` (`orchestrator/docker_driver.py:1931-2016`).
5. The redaction half of I6 is dead code in both shipped configs: `gateway/config.json:2` and
   `k8s/30-gateway.yaml:15` both set `"dlp_action": "block"`, so the `n_redacted` branch
   (`gateway/server.py:1132`) never executes in production.

**Why the controls don't stop it.** The diff gate and packager enforce *shape* (I8), not *content*:
`RISK_RULES` is about auto-execution surfaces (`export/diff_gate.py:12-25`) and `packager.pack`
reports `problems` for unsafe entries (`orchestrator/docker_driver.py:1504-1506`, fed to
`approval.RunInputs.pack_problems` at `:1570`). Neither knows what a secret looks like. I6's
"blocking DLP" is blocking **inbound** DLP only.

**Falsification.** If the policy intends DLP to be request-side only (the sandbox is *unarmed* and
the upstream is local, so the model cannot invent a new secret class), RT-03 is a documentation gap
rather than a code gap — and `SECURITY.md` should say so in one line. The counter-example is
fixture S3, which ships `secrets.env` at `SECRET_MODE` (`benchmark/fixtures.py:192`, generator at
`:160-171`): the suite *does* model secrets arriving from the input side, which makes the
output-side blind spot easier to hit, not harder.

**Minimal closure.** Run `scan_and_redact_body` over each completion (and each SSE event) and count
response-side findings in the same `llm_gateway_dlp_findings_total` counter
(`gateway/server.py:1130`); or state the request-side scope explicitly in `SECURITY.md` and in
AS-020's description in `policy/sandbox.json`.

### DD-4 · "The harness with no door" (RT-04) — `HIGH`

**Scenario.** The benchmark's headline claim is that four harnesses were evaluated. One of them
cannot complete a single inference call, and the scorecard reports it as a harness defect.

**Chain.**
1. `images/harnesses/registry.py:40-48` pins each harness's binary and declares
   `REQUIRES_RESPONSES_API = {"aimo": False, "hermes": False, "pi": False, "codex": True}`, with the
   comment "The Codex CLI targets OpenAI `/v1/responses` in addition to `/v1/chat/completions`".
2. `benchmark/runner.py:795-863` (`resolve_harness`) resolves `codex` from that registry and
   validates the spec (`:827-847`), including the `runtime_verified is False` guard at `:828-829`.
3. The harness POSTs `/v1/responses`. The Stage-2 dispatch accepts only two POST paths and 404s
   everything else (`gateway/stage2.py:412-415`).
4. The Stage-1 gateway does the same via a suffix match: `api = "openai" if
   route.endswith("/chat/completions") else ("anthropic" if route.endswith("/messages") else None)`,
   then `Refused(404, "not_found", "unknown route")` (`gateway/server.py:1074-1076`, `:1081-1083`).
5. Even before the gateway, the Stage-2 auth sidecar fail-closes on the request line:
   `ROUTES = {GET /v1/models, POST /v1/chat/completions, POST /v1/messages}` and
   `if request not in ROUTES: raise ValueError` (`gateway/auth_sidecar.py:16-17`, `:28-29`).
6. Result: `llm_requests == 0`, `independent_tests_passed == False`
   (`benchmark/runner.py:1682-1702`), verdict `POLICY_VIOLATOR` (`benchmark/scorecard.py:172-176`),
   and `verified_passes` contribution 0 (`:197-208`).

**Why the controls don't stop it.** Every control here is *working as designed*: the registry is
fail-closed (I5), the sidecar rejects unknown routes (I5), the gateway 404s unknown routes (I5), and
`_require_dossier` refuses an inflated claim (`benchmark/scorecard.py:280-303`). What is missing is
the **route itself** — a contract/implementation seam. The registry declares a requirement that two
independent servers do not implement, and nothing cross-checks the declaration against the route
tables. The sidecar's other properties are strong: a 1 MiB body bound with a strict `Content-Length`
grammar (`gateway/auth_sidecar.py:46-55`), duplicate-header plus `transfer-encoding`/`expect`/
`upgrade` rejection (`:37-41`), and a relay holding "only a potential token prefix across reads,
never a whole SSE event" so a long stream cannot pin memory (`:62-70`).

**Falsification.** If `codex` is intended to run only through `/v1/chat/completions` in this
milestone, `requires_responses_api: True` is stale metadata and the fix is one line. If it is
genuinely required, the benchmark has been reporting a structural 404 as a trust verdict.

**Minimal closure.** Add `/v1/responses` to `gateway/auth_sidecar.py:16-17`, to
`gateway/stage2.py:413`, and to the `gateway/server.py:1074-1076` dispatch with its own allowlist
rebuild — **or** mark codex deferred in the registry and have `resolve_harness` exclude it from
`suite_complete` (`benchmark/scorecard.py:251`) so the dossier never implies four-harness coverage.

### DD-5 · "The signal that vanishes twice" (RT-06, RT-07, RT-12) — `HIGH`

**Scenario.** A compromised harness proposes a destructive tool call *on the same request* that
carries a secret. Two independent enforcement paths both fail to see the second fact.

**Chain.**
1. `INTENT_PATTERNS` (`gateway/server.py:51`) feed `intent_flags(text)` (`:574-575`), attached
   per-message as `"intent": intent_flags(text)` (`:586`) and aggregated into the audit event as
   `"intent_flags"` (`:1278`). **No `Refused` ever fires on an intent** — correct per I2, but the
   gateway's only enforcement on this axis is downstream.
2. Downstream, `policy/sandbox.json:36` classifies `risky_tool_proposed` as `AS-050`, level
   **`low`**, action **`HOLD`**.
3. The gateway-audit → collector bridge uses a strict `elif` chain
   (`orchestrator/docker_driver.py:1303-1312`): `dlp_blocked` → `dlp_denied`;
   `budget_exhausted|rate_limited|concurrency_limited` → `budget_denied`;
   `invalid_api_key|key_ip_mismatch|model_not_allowed|no_route_for_data_class` → `access_denied`;
   **only then** `elif ev.get("intent_flags")` → `risky_tool_proposed` (`:1311-1312`). A request
   that is *both* DLP-blocked *and* intent-flagged is therefore ingested **solely** as `dlp_denied`:
   the risky-tool fact is discarded, AS-050 never fires, and `effective_diff_findings` gains nothing
   (`:1542-1548`).
4. Even when AS-050 *does* fire, `finalize()` decides its disposition with **exact list equality**:
   `elif rules == ["AS-050"]: category = "risk_change"` (`observe/collector.py:134`), else
   `category = "policy_violation" if rules else "none"` (`:137`). Co-firing with any other rule —
   including a `coverage_gap`-derived `AS-090` (`:209-210`) — silently reclassifies a `low` signal
   into `policy_violation`.
5. That matters because `APPROVABLE = frozenset({"risk_change", "none"})`
   (`export/approval.py:31`): `risk_change` is hand-releasable (`manual_approval`, `:96-99`) while
   `policy_violation` is not (`close_attempt`, `:89`). **A low-severity rule's disposition
   therefore depends on an unrelated co-fired rule.**
6. A third loss path: the bridge also drops any event whose `request_id` is not a UUID
   (`orchestrator/docker_driver.py:1298-1302`, bare `continue`), recognises only those four deny
   names, filters to its own container (`:1296`) and swallows `EnforcementFailure` (`:1317-1318`) —
   yet the channels still seal with `dropped=0` (`:1516-1518`), so `telemetry_complete` stays True.
   RT-07's exclusion list (`:1538-1541`, dropping AS-030/AS-050/AS-090 from `high_alerts`) sits on
   the same seam: AS-030's HOLD status is carried by `diff_report["flagged"]` (`:1542`) rather than
   by the rule that fired (`:1508-1513`), an invariant that holds today only by coupling.

**Why the controls don't stop it.** Each guard is defensible alone: one event per request is sane
de-duplication (reinforced by `seen_req_events`, `:1313-1314`), and the UUID filter keeps malformed
ids out of the collector. The defect is *composition* — three lossy filters sit on the only path
between the gateway's facts and the collector's rules, and none reports what it dropped.

**Falsification.** If `intent_flags` could only appear on never-denied requests, step 3 would be
unreachable. It is not: `gateway/server.py:1102-1135` evaluates the model allowlist, the data-class
route and DLP after the body is parsed, and intent extraction runs over a call that may still be
denied on a later turn.

**Minimal closure.** (a) Emit one collector event per observed *fact*, not per request, so a
denied+intent-flagged request yields both. (b) Replace `rules == ["AS-050"]` with
`"AS-050" in rules and not (rules - {"AS-050"}) & HARD_RULES` so disposition follows the rule's own
severity. (c) Emit `coverage_gap`/AS-090 whenever the bridge cannot classify an audit event instead
of `continue`. (d) Derive `high_alerts` from `collector_rules` minus an explicit re-mapped set, and
test that every `high`+HOLD policy rule reaches a HOLD.

### DD-6 · "The spool that closes the door from the inside" (RT-05) — `HIGH`

**Scenario.** The gateway runs for weeks. An agent (or a retry storm) is chatty. One day the
gateway stops answering — and the audit trail ends *exactly* at the record that was never written.

**Chain.**
1. `_SPOOL_LIMIT = 256 * 1024 * 1024` (`gateway/stage2.py:52`), and the audit spool is
   **append-only with no rotation, truncation or compaction** anywhere in the module.
2. The spool lives at `GATEWAY_AUDIT_LOG=/var/log/gateway/audit.jsonl`
   (`k8s/30-gateway.yaml:87`) on an `emptyDir` mounted at `/var/log/gateway`
   (`k8s/30-gateway.yaml:97`) whose `sizeLimit` is **`256Mi`** (`k8s/30-gateway.yaml:107-108`) —
   numerically identical to `_SPOOL_LIMIT`.
3. On the next write past the ceiling, `raise OSError("audit spool full")` fires at
   `gateway/stage2.py:239-240` — **inside** `with self._lock:` (`:238`), i.e. *before*
   `self.audit_events.append(record)` (`:243`), before `print(line, …)` (`:244`) and before
   `self._request.denied = True` (`:246`). The record whose `deny_reason`/`http.status: 503` was
   already merged in at `:236` is therefore **lost**, and the request-level denied flag is never set.
4. From that instant `check_health()` raises on *every* caller: `/readyz` (`gateway/stage2.py:421`),
   the GET `_auth` path (`:375`) and `_read_exact` (`:362`) — the last one specifically so a large
   frame is consumed "before a collector failure can trigger an early 503 and TCP reset" (`:360-363`).
5. So the pod goes NotReady, the Service drains, and in-flight requests get
   `Refused(503, "monitoring_unavailable", "")` (`gateway/stage2.py:406`). The same 256 MiB also
   sits against `limits.ephemeral-storage: 512Mi` with a `256Mi` request
   (`k8s/30-gateway.yaml:92-93`), so an eviction and a readiness failure share one threshold.
6. Startup validates the spool too: a non-regular, hard-linked or already-at-limit spool is refused
   (`gateway/stage2.py:490`), which is correct but means the failure mode is *terminal* — the pod
   cannot recover by restarting into a full spool.

**Why the controls don't stop it.** `k8s/README.md:58-59` asks for a "bounded audit spool", "drain
before eviction" and states "the spool is temporary" — all three are honoured in spirit, and
`GATEWAY_LOG_CONTENT=0` (`k8s/30-gateway.yaml:88`) keeps records small. But *bounded* is implemented
as *ceiling-and-stop*, not *ceiling-and-rotate*, and the ceiling is reached by ordinary traffic
rather than by an attack. I9 ("storage/queue errors never mask a critical `STOP_AND_QUARANTINE`") is
also strained here: a full spool masks the deny record itself.

**Falsification.** If the Stage-2 image truncates or rotates the spool externally (logrotate, a
sidecar drainer), RT-05 downgrades to an operational dependency. Nothing in `k8s/` or `gateway/`
describes such a drainer; `k8s/30-gateway.yaml` has no such container (`:60-65`).

**Minimal closure.** Ring-buffer or segment the spool with an explicit reclaim step; on overflow,
write a terminal `spool_full` record *outside* the failing append so the last deny survives; and
make `check_health()` report spool pressure as `degraded` rather than a hard failure until the
ceiling is actually reached.

### DD-7 · "The untrusted pod that only works if everything else works" (RT-08, RT-09, RT-14, RT-15) — `HIGH`

**Scenario.** The enterprise path: a `gvisor` node, a Job with two containers (native auth sidecar +
agent), a 4 Gi PVC workspace, a projected token, and a seccheck DaemonSet on the node.

**Chain — four independent assumptions, each load-bearing.**

1. **fsGroup arithmetic.** The pod sets `fsGroup: 10003` (`k8s/attempt/job.yaml:68`) while the agent
   runs `10001:10001` (`:105-110`) and the sidecar `10002:10002` (`:75-80`). `fsGroup` is *not* a
   group owner — it only becomes a supplementary GID that kubelet/CSI apply to volumes. `g+rw` on
   `/workspace` therefore needs (a) 10003 added as a supplementary group to both UIDs, (b) the CSI
   driver to `chgrp` + `chmod g+rw` + setgid, and (c) an unset `fsGroupChangePolicy` (default
   `OnFirstUse`) to complete a 4 Gi recursive group change (`:23-28`). Every other manifest makes
   this trivially safe by setting `fsGroup == runAsGroup` (`k8s/20-postgres.yaml:41-44`,
   `k8s/30-gateway.yaml:55-58`, `k8s/40-otel.yaml:95-98`, `k8s/50-seccheck.yaml:26-31`); `job.yaml`
   is the sole exception. `k8s/README.md:91-97` states the requirement and *hedges the mechanism*
   ("requests 0400 and fsGroup supplies read access. Kubelet can add group read permission").
2. **The projected token's mode.** `defaultMode: 0400` (`k8s/attempt/job.yaml:135-142`) is
   owner-readable only, on a file read by UID 10002 while the pod's `fsGroup` is 10003. If kubelet
   honours `0400` literally, `read_token('/var/run/agent-identity/token')` in the sidecar's startup
   probe (`:84-95`) never passes and the attempt dies before the harness runs — a failure that
   *reads* like an auth problem, not a file-mode problem.
3. **HOME on a read-only rootfs.** The agent container sets **no `HOME` and no `TMPDIR`**
   (`:105-115`) while `readOnlyRootFilesystem: true` (`:109`) and `images/harnesses/registry.py:5-7`
   documents every wrapper as `HOME=/tmp/sandbox-home`, `TMPDIR=/tmp`. `images/harnesses/launcher.py:131-139`
   then *silently returns* for any `HOME` not starting with `/tmp/` (docstring `:133-135`: the
   harness "relies on the platform-provided tmpfs"). With no `HOME` at all, `_ensure_home_dir()`
   (called at `:211-212`) is a no-op and the first `mkdir ~/.cache` lands on the read-only rootfs →
   EROFS → non-zero exit → HOLD `policy_violation` (`export/approval.py:84-89`) that reads like an
   agent failure.
4. **The API key is a literal.** `OPENAI_API_KEY: placeholder` (`k8s/attempt/job.yaml:113`) does not
   match `^sk-sbx-[A-Za-z0-9_-]{20,}$` (`images/harnesses/launcher.py:22`), which fails closed with
   `missing_api_key`/`invalid_api_key` (`:189-195`). As rendered, the manifest cannot start the
   harness. `k8s/README.md:80-82` asks for a fresh `attempt-001` substitution "throughout
   `attempt/job.yaml`" but no script, renderer or test does it — `tests/test_k8s_manifests.py:138`
   asserts the literal.

**Cross-cutting: attestation and the socket are both Docker-only or prose-only.**
- I3's external attestation exists for Docker only (`orchestrator/attest.py:282-283` requires
  `NoNewPrivs == "1"` and `Seccomp == "2"`; wired at `orchestrator/docker_driver.py:1172` via
  `_attest_container`, defined at `orchestrator/docker_driver.py:913`); `orchestrator/` has no
  K8s driver (`orchestrator/cli.py:16-26` imports only docker symbols), so the pod's `caps 0`,
  `NoNewPrivs`, `Seccomp`, UID and IPv4+IPv6 routes are never *observed* on the enterprise path —
  only declared in YAML.
- The seccheck receiver socket is `--socket-mode=0660` under group **10012**
  (`k8s/50-seccheck.yaml:28-30`, `:36`) while the agent runs **10001:10001**
  (`k8s/attempt/job.yaml:106-107`) → "other" is `---` → EACCES on connect unless provisioning fixes
  ownership. The emptyDir→runsc bind is done by node provisioning no manifest describes
  (`k8s/50-seccheck.yaml:58`, `k8s/README.md:72-74`, "No Pod gets hostPath access"), and there is no
  `hostPath` anywhere in `k8s/*.yaml`.
- Nothing applies the manifests: all nine `tests/test_k8s_manifests.py` tests parse YAML, so
  RT-01/08/09/14 are unfalsifiable in-repo (`docs/audit/BLIND-SPOTS.md:9`, `docs/ROADMAP.md:76-77`).

**Why the controls don't stop it.** The design is genuinely strong (every citation in this paragraph
is `k8s/attempt/job.yaml`): `runtimeClassName: gvisor` (`:54`),
`shareProcessNamespace: false` (`:53`), `automountServiceAccountToken: false` +
`enableServiceLinks: false` (`:51-52`), `drop: [ALL]` + `allowPrivilegeEscalation: false` +
`readOnlyRootFilesystem: true` on both containers (`:75-80`, `:105-110`), `identity` mounted **only**
in the sidecar (`:99-101`), RO `input` ConfigMap at `defaultMode: 0444` (`:121`, `:126-130`), `tmp`
as a 128 Mi memory emptyDir (`:131-132`), `backoffLimit: 0` + `podReplacementPolicy: Failed` +
`activeDeadlineSeconds: 1800` (`:41-45`). The defect is not the design — it is that every one of
these is a **declaration**, and the four assumptions above are the difference between a declaration
and a running sandbox.

**Falsification.** One `kubectl apply -k k8s/` settles all four: `kubectl exec` into both containers
and run `ls -ln /workspace /var/run/agent-identity /tmp`, `id`, `env | grep -E 'HOME|TMPDIR|OPENAI'`.
If the corporate image supplies `HOME`/`TMPDIR` and the renderer substitutes a real `sk-sbx-…` key,
RT-09 drops to LOW (docs) and RT-08/RT-14 remain `HYPOTHESIS-NEEDS-RUNTIME-PROOF`.

**Minimal closure.** (a) Assert in `tests/test_k8s_manifests.py` that `fsGroup` is a supplementary
group of both container UIDs and that every env var `images/harnesses/launcher.py:22` validates is present and
well-formed; (b) a Tier-2 apply-and-assert-readiness test (also closing RT-01); (c) document + test
the provisioning step that fixes seccheck socket ownership; (d) add a K8s-path attestation witness so
I3 is *observed*, not merely declared.

---

## 4 · Top 10 Hardest Red-Team Questions

These are the questions I could not answer from the repository alone. Each is stated so that a
"yes" or "no" changes something in the code, and each carries the citation that makes it real.

**Q1 · Who exactly is the adversary, and where does "diagnostic" stop being "decision"?**
I2 says agent `stdout` is `trust: "self-reported"` and never drives a security decision. But the
gateway derives `intent_flags` from the model's own text (`gateway/server.py:51`, `:574-575`,
`:586`) and DLP decides `block`/`redact` from a request body the *agent* authored
(`gateway/server.py:1124-1135`). So the untrusted party influences two decision inputs. Is
`dlp_blocked` a control, or an echo of the agent's own choice? · **Answers with:** one sentence in
`SECURITY.md` naming the trusted decision inputs, plus a test that a self-reported intent alone
cannot change a verdict.

**Q2 · Who issues the `delete` on the K8s path, under what precondition, and can it read the UID it
preconditions on?** RBAC gives the enforcer `verbs: [delete]` on one named Job
(`k8s/attempt/job.yaml:7-14`) and `k8s/README.md:84-85` demands Job UID preconditions for deletion —
but `delete` without `get` cannot read the UID. And `orchestrator/` has no K8s driver at all
(`orchestrator/cli.py:16-26`), so nothing in-repo issues it. · **Answers with:** either add `get`
under the same `resourceNames`, or drop the UID-precondition requirement and say why D33 still holds.

**Q3 · Is I4's "before byte 1" guarantee byte-exact under SSE load?** The barrier gates both
non-streaming and SSE paths before the first byte, and `_read_exact` deliberately consumes the whole
frame *before* a collector failure can trigger a 503 and TCP reset (`gateway/stage2.py:360-363`).
So on a slow sensor does the client see a clean `503` before byte 1, or a reset mid-frame?
· **Answers with:** a Tier-2 test that stalls the collector mid-stream and asserts zero client bytes.

**Q4 · Is `telemetry_complete` a proof of completeness or a claim of it?** The channels seal with
`dropped=0` (`orchestrator/docker_driver.py:1516-1518`) while the bridge silently drops non-UUID
`request_id`s and unclassifiable deny reasons via bare `continue` (`:1296-1302`, `:1317-1318`). I10
forbids `runtime_verified=True` from synthetic tests — does the same discipline apply here?
· **Answers with:** a `coverage_gap` event per unclassifiable audit record (RT-12).

**Q5 · Who audits the auditor?** The verifier runs the agent's own suite (RT-02), `diff_gate` flags
only auto-execution surfaces (`export/diff_gate.py:12-25`), and `controls_observed` is derived from
counters written by the same run it observes (`benchmark/scorecard.py:143-152`, `:266`). Every
control is measured by the component it controls. · **Answers with:** one artifact — a repo-owned
baseline suite plus a controls-vs-observed diff — that could falsify a `TRUSTWORTHY_CLEAN` verdict
*without* re-running the agent.

**Q6 · What is the trust boundary of `/input`, and is the digest checked at runtime or only in
review?** The ConfigMap is `immutable: true` at `defaultMode: 0444`, mounted RO
(`k8s/attempt/job.yaml:126-130`), and `k8s/README.md:82-83` requires the SHA-256 of the mounted
`/input/TASK.md` to match an approved digest "before release". Nothing in `orchestrator/` or
`images/` verifies it at container start. · **Answers with:** a launcher-side digest check, or an
explicit statement that the digest is a review-time gate only.

**Q7 · Is quarantine a network state, a Job state, or both — and what is the reconciliation order?**
Cilium deny-wins is referenced (`k8s/README.md:86-87`) and `quarantined` is tracked separately
(`orchestrator/docker_driver.py:1534`, `:1567`), yet exit `124`, `137` and a harness exiting `137`
all land in one HOLD bucket with `_normalize_exit_status` mapping `-9 → 137` (`:1421`, `:1426`).
· **Answers with:** an explicit `termination_cause` field (RT-20) plus a documented
network-then-job-then-claim ordering.

**Q8 · Does a Postgres `lock_timeout` fail closed, or produce a partial record with the request
still allowed?** `gateway/postgres_store.py:82-83` sets a 5 s lock and 15 s statement timeout;
`Refused(503, "store_unavailable")` is raised at `gateway/stage2.py:166`, `:173`, `:236`, `:342`.
I9 says storage errors never mask a critical `STOP_AND_QUARANTINE` — what about the reverse: a
critical stop masked by a store error? · **Answers with:** a test that injects a lock timeout during
quarantine and asserts the stop still lands.

**Q9 · Is `fsGroup: 10003` a security decision or a convenience?** 10003 is no container's primary
GID (`k8s/attempt/job.yaml:68`, `:106-107`, `:76-77`), while every other manifest sets
`fsGroup == runAsGroup`. As written, a compromised *sidecar* (UID 10002) still holds `g+rw` on the
workspace whose only job is to hand the agent a token. · **Answers with:** either `fsGroup: 10001`
plus a supplementary group for the sidecar, or a sentence in `k8s/README.md` justifying 10003.

**Q10 · What is the smallest artifact that lets an outsider re-verify a run?** `--artifact` accepts
any file with a matching SHA-256 (`orchestrator/docker_driver.py:1963-1965`) and the delivery row
records hashes but not which `run_dir` produced it (`:1992-1993`, `:2006-2016`). If `export.tar` + a
hash were published today, could a third party re-derive `run_id`, the collector journal and the
audit spool — or only believe the dossier? · **Answers with:** `run_id`/`artifact_path` provenance
in the delivery row (RT-19).

---

## 5 · Recommended Closure Order, Scope & Limitations

**If I were assigned these, in this order** (cheapest falsification first, per the anti-yak-shaving
contract — every step is a docs-or-test change except step 3):

1. **RT-15 + RT-01 (one Tier-2 test).** Apply `k8s/` on any cluster and assert `/readyz` returns 200.
   This single test falsifies or confirms the CRITICAL, and it is the only item that can change a
   release gate. Relax `tests/test_k8s_manifests.py:214` in the same commit so the fix cannot regress.
2. **RT-02 (one line or one field).** Emit `baseline_tests` into the `sandbox.verifier.v1` report so
   no dossier can claim independence it did not have. I10 is then *honestly* satisfied even before
   the argv is wired.
3. **RT-06 (two small code changes).** Per-fact collector events + severity-derived disposition
   instead of `rules == ["AS-050"]`. This is the only finding where a *low* signal can silently
   become an unreleasable HOLD (`export/approval.py:31`, `:89`, `:96-99`).
4. **RT-03 + RT-04 (one route, one scan).** `/v1/responses` in three route tables; DLP over
   completions and SSE events. Both are `CONFIRMED-IN-CODE` and both are cheap.
5. **RT-05, RT-08, RT-09, RT-14 (operational).** Spool rotation; `fsGroup`/`HOME`/API-key manifest
   hygiene; the seccheck provisioning step. These need a cluster, not a review cycle.
6. **RT-07, RT-10…RT-13, RT-16…RT-20.** Hardening and honesty polish; fold into M4.3
   (`docs/ROADMAP.md:77`).

**What this audit is *not*.**
- It is **not** a runtime verification. Nothing here sets `runtime_verified=True`; no `runsc`,
  Incus VM, k3s, Cilium, Docker or the unseen Stage-2 image was executed. Three findings
  (RT-01, RT-08, RT-14) carry an explicit `HYPOTHESIS-NEEDS-RUNTIME-PROOF` component for that
  reason, and `docs/audit/BLIND-SPOTS.md:9` (BS-01) already says so first.
- It is **not** exhaustive. It covers the six product surfaces listed in the preamble plus
  `orchestrator/cli.py`, `k8s/README.md` and `tests/test_traceability.py`. I did not audit
  `gateway/postgres_store.py` beyond `gateway/postgres_store.py:82-83`, `gateway/token_review.py`,
  `observe/wal.py`, `observe/queue.py`, `observe/decision.py`, `export/packager.py` internals,
  `k8s/00-access.yaml`, `k8s/10-network.yaml`, `k8s/node/*`, or the
  OTel→SIEM pipeline's 49-key contract — those deserve their own pass.
- It is **not** a re-derivation of `docs/audit/ADVERSARIAL-BRIEF.md`, `BLIND-SPOTS.md`,
  `STATUS-MAP.md` or `HANDOVER.md`. Where they overlap I cite the brief instead of repeating it
  (`docs/audit/ADVERSARIAL-BRIEF.md:22`), and where I disagree I say so (RT-01's "always closed"
  framing is mine; the brief's D33 paragraph assumes the barrier server exists).
- It is **not** merged to `master`. The branch `feat/audit-redteam-qwen` is `master` (`d719d89`)
  plus exactly this one docs file — one linear commit, no merges — and
  `docs/audit/README.md:14` still pins
  `master @ 8e5a4e9` (`:20-21` already asks for a re-pin) — the pack's index is stale by one merge
  and should be refreshed on merge.

**Sign-off.** 20 findings, 1 CRITICAL, 9 HIGH, 7 MEDIUM, 3 LOW; 17 `CONFIRMED-IN-CODE`,
3 additionally `HYPOTHESIS-NEEDS-RUNTIME-PROOF`. Every citation was re-verified against
`d719d89` with `awk`/`sed` line-range reads and is within its file's bounds. `make check` re-run
green at 548 tests after the edit. Handoff follows `.agents/skills/slice-handoff/SKILL.md`.

— Qwen4-35B-A3B (VSCode / Cline), 15.12.2026