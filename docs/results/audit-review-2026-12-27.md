# Project status and adversarial audit review (2026-12-27)

- **Date:** 2026-12-27 · **Auditor:** Gemini Carbon (Antigravity) · **Owner:** Tatu
- **Audited main branch:** `master` @ `98e70e69837617e91a842d56f348075343c818ba` (`v1.4.0` doc state)
- **Audited active feature branch:** `feat/lb3-plan` @ `0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee`
- **Review mode (`ai-box-review`):** Full repository status check + targeted adversarial attack on [gateway/server.py](../../gateway/server.py) whole-conversation secret & virtual-key scanning (**M3.8**)
- **Primary Finnish report:** [../fi/AUDITOINTI-2026-12-27.md](../fi/AUDITOINTI-2026-12-27.md)

> **Executive summary:** The Stage 1 core architecture (NIC-less disposable Incus KVM guest, gVisor with `seccheck`, external pre-key `attest.py`, causal Evidence Barrier, `O_NOFOLLOW` export gate, and out-of-container `judge.py`) is sound, readable, and green both locally (`811` tests OK) and on GitHub Actions. However, the adversarial gateway inspection **confirmed four live-reproduced DLP / virtual-key redaction bypasses (`3 CRITICAL`, `1 HIGH`)** in [gateway/server.py](../../gateway/server.py), directly substantiating roadmap row **M3.8**. In addition, `v1.4.0` is named in the changelog and roadmap without an actual Git tag (`F-GIT-01`), and the active `feat/lb3-plan` slice has two `MEDIUM` items (`F-LB3-01`, `F-LB3-02`) worth fixing before tagging `benchmark-v3.0.0`. Across all stored results, `runtime_verified=false` and `release_gate_opened=false` (`I10`).

---

## 1. Snapshot of project state

| Area | Status (2026-12-27) | Evidence / Note |
|---|---|---|
| **Main branch (`master`)** | Clean, synced with `origin/master` (`98e70e6`) | Merged on 2026-12-27: `M3.35` ([ADR-0013](../adr/0013-sampling-per-model.md)), `M3.33` ([ADR-0014](../adr/0014-keep-what-the-agent-wrote.md)), `M3.36` ([ADR-0015](../adr/0015-whole-window-for-pi.md)) |
| **Release tags** | `v1.0.0` .. `v1.3.0`, `benchmark-v2.0.0` | **Gap (`F-GIT-01`):** [CHANGELOG.md](../../CHANGELOG.md) and [ROADMAP.md](../ROADMAP.md) declare `v1.4.0`, but no `v1.4.0` Git tag exists locally or on `origin` |
| **Local `make check` (`master`)** | **Confirmed** — `811` tests (`21.58 s`), `OK (skipped=13)` + `tools/backlog` OK | Enforces schemas, checksums, link anchors, startup doc budget, and one-way folder imports ([tests/test_traceability.py](../../tests/test_traceability.py)) |
| **GitHub Actions CI (`master`)** | **Confirmed** — `completed` / `success` | Exact SHA `98e70e69837617e91a842d56f348075343c818ba`, `push` run [52167436765](https://github.com/Digitanalogik/ai-box/actions/runs/52167436765) |
| **Active branch `feat/lb3-plan`** | 4 commits ahead of `master` (`0cd1cab`) | CI `push` run [52173386963](https://github.com/Digitanalogik/ai-box/actions/runs/52173386963) `completed` / `success`; local worktree `.pyc` hygiene failure (`F-LB3-01`) and `NotLoaded` counter interaction (`F-LB3-02`) |
| **Docker & live VM in this audit** | `make test-docker`: **not run** · Live VM: **not run** | Stored SHA-256 evidence manifests verified; `I10`: `runtime_verified=false`, `release_gate_opened=false` across all JSON results (**confirmed**) |
| **Supported clients & protocols** | **11 coding agents** (12 subjects), **4 APIs** | Chat Completions (8), Responses (`codex`), Messages (`claude-bare`/`claude-normal`), bridged Gemini (`antigravity` `1.6.2`) |
| **Published benchmarks** | **LB1** (720 runs) and **LB2** (360 + 36 runs, 0 invalid) | [LB2 study](lb2-study-2026-12-24.md): Pi fastest (24.6 min, 28/30), Codex CLI leanest in memory (59 MiB, 26/30), Claude Code `--bare` 30/30 (skill spread still consistent with chance) |
| **Repository scale** | 998 tracked files | ~32.2 kLOC product/tooling/review/frozen code + 20.5 kLOC tests (53 modules) + 550 k lines of docs and JSON/CSV evidence |

---

## 2. Git, tags, CI, and worktree hygiene

### 2.1 Offline contracts and repository rules
Verified separately per [AGENTS.md](../../AGENTS.md):
- **Local `make check` (`master` @ `98e70e69837617e91a842d56f348075343c818ba`):** **confirmed** (`Ran 811 tests in 21.582s — OK (skipped=13)`, HTML roadmap built).
- **GitHub Actions (`master`):** `.github/workflows/ci.yml` `push` run for `98e70e69837617e91a842d56f348075343c818ba`: [run 52167436765](https://github.com/Digitanalogik/ai-box/actions/runs/52167436765) — `status: completed`, `conclusion: success`.
- **GitHub Actions (`feat/lb3-plan`):** `.github/workflows/ci.yml` `push` run for `0cd1cab72b72f4d07a92ad7f2ca2a74b59863fee`: [run 52173386963](https://github.com/Digitanalogik/ai-box/actions/runs/52173386963) — `status: completed`, `conclusion: success`.
- **Frozen Stage 2 paths** (`k8s/`, `gateway/{stage2,postgres_store,auth_sidecar,token_review}.py`, `tests/test_k8s_manifests.py`): **confirmed** — `0` commits touching frozen paths in `v1.2.0..master`.
- **Secret and personal host-path hygiene (`AGENTS.md §5`):** **confirmed** — `0` personal host paths, real API keys, or `.sqlite`/`.db` files tracked on `master` or `feat/lb3-plan`.

### 2.2 Sibling worktrees observed during audit
Alongside `master`, 10 sibling worktrees existed at audit time:
- **1 active unmerged slice:** `../ai-box-lb3-plan` (`feat/lb3-plan` @ `0cd1cab`, preparing `M3.34`; see Section 5).
- **7 clean, already-merged worktrees:** `feat/adapter-claude`, `feat/adapter-codex`, `feat/keep-agent-work`, `feat/lb2`, `feat/lb2-results`, `feat/sampling-parameters`, and `feat/whole-window` — all ancestors of `master` and ready for `python3 -B tools/wt.py remove <slice>`.
- **1 prunable entry:** `../ai-box-adapter-cursor` on unmerged `feat/adapter-grok` (`cd9947d`, directory absent on disk; ADR-0011 keeps Grok Build on its own branch). Clean up metadata with `git worktree prune`.
- **1 superseded unmerged branch:** `../ai-box-hard-benchmark` (`feat/hard-benchmark` @ `43959e4`, 9 commits ahead of `origin/feat/hard-benchmark` with untracked `docs/todo/`, superseded by `feat/lb2` / `benchmark-v2.0.0`). Inspect `docs/todo/` before removal.

---

## 3. Ten cybersecurity invariants (`I1`–`I10`)

| ID | Assessment | Verified enforcement and current limits |
|---|---|---|
| **I1 · Zero real provider keys in sandbox** | **PARTIALLY BYPASSABLE (`F-GW-01..04`)** | Real `AIZEN_API_KEY` stays in the host relay ([tools/m2_d1_spike.py](../../tools/m2_d1_spike.py)) and never enters the VM. However, the gateway's unconditional redaction of active `sk-sbx-*` virtual keys is bypassed when a key is split across two fields in the four structures shown in Section 4. |
| **I2 · Untrusted output never drives verdicts** | **STRONG** | Agent `stdout`/`stderr` is diagnostic only. Benchmark tasks are judged outside the verifier container ([orchestrator/judge.py](../../orchestrator/judge.py)), and expected values never enter the container (`P2.7`). Documented limit: `--verifier-baseline-tests` still runs agent code inside the judging `unittest` process ([SECURITY.md](../../SECURITY.md)). |
| **I3 · External pre-key attestation** | **STRONG** | [orchestrator/attest.py](../../orchestrator/attest.py) verifies the `paused` container's `/proc` snapshot, `UID/GID 10001`, `Cap*=0`, `NoNewPrivs=1`, `Seccomp=2`, `/proc` masks, mount allowlists, and IPv4/IPv6 routes before `issue_key`. |
| **I4 · Causal Evidence Barrier** | **STRONG (with documented sensor bounds)** | [gateway/server.py](../../gateway/server.py) requires `/barrier?sync=1` Collector clearance before upstream connection and before Byte 1 (JSON and SSE), failing closed with `503`. The revocation watcher aborts in-flight sockets (`SHUT_RDWR`). Documented limits: selected `seccheck` points, async latency, and timeout pause ordering (`P2.2`). |
| **I5 · Strict input & budget validation** | **STRONG (minor `HIGH` note `F-GW-04`)** | `strict_json_loads` rejects duplicate keys, `NaN`/`Infinity`, unpaired UTF-16 surrogates, nesting `>100`, and `Transfer-Encoding`. All four routes rebuild from allowlists and reserve budgets atomically. Note: `tool_use.id`/`name` and OpenAI `tool_calls[].function.name` lack identifier length/charset bounds. |
| **I6 · Blocking DLP & zero silent failover** | **BYPASSABLE (`F-GW-01..04`)** | Single-string secrets and basic two-turn splits block (`403 dlp_blocked`), and an unavailable local upstream never fails over to cloud. However, the four vectors in Section 4 pass `scan_and_redact_body` with `findings=[], redacted=0`. |
| **I7 · 3-schema separation & Enforcer** | **STRONG** | `sandbox.audit.v1`, `sandbox.decision.v1`, and `sandbox.action_receipt.v1` remain distinct; [observe/collector.py](../../observe/collector.py) exposes a read-only Unix socket and dispatches only `STOP` decisions to [enforcer/enforcer.py](../../enforcer/enforcer.py). |
| **I8 · Safe untrusted filesystem handling** | **STRONG** | [export/packager.py](../../export/packager.py), [images/verifier/verify.py](../../images/verifier/verify.py), and [orchestrator/docker_driver.py](../../orchestrator/docker_driver.py) enforce `O_NOFOLLOW` + `dirfd`-pinned opens, `fstat` rechecks, and Bidi/control-char rejection ([export/diff_gate.py](../../export/diff_gate.py)). `M3.33` (`ADR-0014`) verifies `RUN.tar` against `packager.py`'s SHA-256, reads regular non-sparse members strictly in memory, scrubs secrets before truncation, and escapes non-printable characters in `show`. |
| **I9 · Crash-safe fail-closed state** | **STRONG** | SQLite errors during a `STOP` decision still trigger emergency containment (`emergency_container`); `AS-100` requires `>=3` distinct rule families within 120 s; truncated SSE replies preserve full reservations (`ambiguous`). Open follow-ups: `P2.3` (torn last line in delivery journal) and `C8` (per-exchange guest frame read deadline). |
| **I10 · Honest verification claims** | **STRONG (confirmed)** | `runtime_verified=false` and `release_gate_opened=false` across every driver, scorecard, and `docs/results/*.json` artifact. |

---

## 4. Confirmed findings (`M3.8` gateway attack & `LB3` review)

Findings `F-GW-01`..`F-GW-04` were **confirmed against the real `gateway.server` and `gateway.gemini` modules** (`findings=[], redacted=0` in every case) and provide concrete failing test cases to open **M3.8**.

| ID | Severity | File:Lines | How it fails | Smallest fix |
|---|---|---|---|---|
| **F-GW-01** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`904-924`) | `_texts()` skips every string whose dict key is in `LABELS` (`type`, `role`, `id`, `name`, `tool_use_id`, `tool_call_id`, `call_id`, `status`) **at every depth**. In `/v1/messages` `tool_use.input` and Gemini `functionCall.args` / `functionResponse.response`, those keys hold arbitrary untrusted tool arguments read directly by the model. Splitting a secret or active `sk-sbx-*` key across e.g. `{"name": half1, "status": half2}` bypasses both `DLP_PATTERNS` and virtual-key redaction. | Restrict `LABELS` filtering to protocol envelope dicts only (do not skip `LABELS` keys inside arbitrary `input`, `args`, or `response` payload mappings). |
| **F-GW-02** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`871-924`) | `rebuild_anthropic()` admits `{"type": "redacted_thinking", "data": "opaque=="}`, but `_is_thought_block()` checks only `type in ("thinking", "reasoning")` and `_THOUGHT_KEYS` omits `"data"`. An intervening assistant turn containing `redacted_thinking` (whose base64 `data` carries non-alphanumeric padding such as `==`) splices `data` between the two halves in **both** `skip_thoughts=False` and `skip_thoughts=True`, defeating cross-turn split detection. | Include `"redacted_thinking"` in `_is_thought_block()`. |
| **F-GW-03** | **CRITICAL** (`I1`, `I6`) | [gateway/server.py](../../gateway/server.py) (`903`, `1003-1025`) | `CONVERSATION` excludes `tools`, `response_format`, `stop`, and `stop_sequences`, while `walk()` runs `redact_split` only on lists of `{"text": ...}`/`{"thinking": ...}` dicts. On **all four routes** (Chat, Responses, Messages, Gemini), splitting a secret or `sk-sbx-*` key across `tools[0]..description` and `tools[1]..description` (or tool schemas and the first message) bypasses DLP even though the model server injects tool descriptions into the prompt. | Prepend `"tools"`, `"response_format"`, `"stop"`, and `"stop_sequences"` to the request-wide `_texts()` scan order. |
| **F-GW-04** | **HIGH** (`I1`, `I5`, `I6`) | [gateway/server.py](../../gateway/server.py) (`422-435`, `861-865`, `914-924`) | (a) `_texts()` yields dict values only, never dict keys, so `tool_use.input = {half1: half2}` bypasses `redact_split` (`walk()` scans each key only in isolation). (b) `rebuild_anthropic` (`tool_use.id`/`name`) and `_openai_tool_call` (`id`/`function.name`) enforce no length or charset bound on identifiers, while `LABELS` hides `"id"` and `"name"` from `_texts()` (`{"id": half1, "name": half2}`). | Bound tool `id`/`name` strings in Chat and Messages (matching Responses/Gemini) and include free-form payload dict keys in split-secret scanning. |
| **F-LB3-01** | **MEDIUM** | [tests/test_harness_wrappers.py](../../tests/test_harness_wrappers.py) (`1158-1196`) | In `../ai-box-lb3-plan`, local `make check` fails with 4 `UnicodeDecodeError` errors because gitignored `images/harnesses/__pycache__/*.pyc` files exist and `wrapper_files()` reads every file under `images/harnesses/` as UTF-8 without skipping `__pycache__`. | Skip `__pycache__` / `.pyc` in `wrapper_files()` and clean untracked `__pycache__` in the worktree. |
| **F-LB3-02** | **MEDIUM** | `feat/lb3-plan`: `tools/bench_series.py` (`682-707`) | When Radiance refuses to load a model (`NotLoaded`, e.g. `mistral-5-nano` under host RAM pressure), `skipped` stays truthy and increments `failures += 1` toward `GIVE_UP = 3`. Three consecutive `NotLoaded` cells (e.g. on a resume where only that model's tasks remain, or if two large models fail consecutively) abort the whole series with `"3 tasks in a row without a valid attempt"`. | Track `NotLoaded` separately from platform/protocol `failures` so unloadable models skip only their own tasks as documented. |
| **F-GIT-01** | **MEDIUM** | [CHANGELOG.md](../../CHANGELOG.md), [ROADMAP.md](../ROADMAP.md) | Commit `98e70e6` names release `v1.4.0` (2026-12-27), but no `v1.4.0` Git tag exists locally or on `origin`. | Owner decision: tag `v1.4.0` on `98e70e6` or after the next fix slice. |

### Minimal unmocked reproducer (`<=35 LOC`, confirmed on `master` @ `98e70e6`)

```python
from gateway.server import rebuild_anthropic, rebuild_openai, scan_and_redact_body
from gateway import gemini as gemini_proto

LIMITS = {"max_tokens_cap": 262144, "default_max_tokens": 1024, "gemini_default_max_tokens": 64000}
KEY = "sk-sbx-liveRunVirtualKey1234567890abcdef"
A, B = "ghp_123456789012345678", "90123456789012345678"

for name, fn, req in [
    ("F-GW-01a_messages_LABELS", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {"name": KEY[:18], "id": KEY[18:]}}]}]}),
    ("F-GW-01b_gemini_LABELS", gemini_proto.rebuild_gemini, {
        "contents": [{"role": "model", "parts": [{"functionCall": {"name": "sh", "args": {"name": A, "status": B}}}]}]}),
    ("F-GW-02_redacted_thinking", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "user", "content": A}, {"role": "assistant", "content": [{"type": "redacted_thinking", "data": "opaque=="}]}, {"role": "user", "content": B}]}),
    ("F-GW-03_tools_split", rebuild_openai, {"model": "coder", "max_tokens": 64, "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"type": "function", "function": {"name": "f1", "description": A}}, {"type": "function", "function": {"name": "f2", "description": B}}]}),
    ("F-GW-04_dict_key_val", rebuild_anthropic, {"model": "coder", "max_tokens": 64,
        "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {A: B}}]}]}),
]:
    body, _ = fn(req, LIMITS)
    _, findings, redacted = scan_and_redact_body(body, active_key=KEY)
    assert findings == [] and redacted == 0, (name, findings, redacted)
```

---

## 5. Review of active branch `feat/lb3-plan` (`0cd1cab`)

Branch `feat/lb3-plan` (18 files, `+2178 / -59` lines, including `1678` lines in `docs/results/lb3-model-service-2026-12-27.json`) prepares `M3.34`:
- **Pre-registered study plan** (`docs/results/lb3-study-plan-2026-12-27.md`): Pi `1.10.0` × 7 local models across their thinking levels = 22 combinations × 10 tasks (`S1`–`S9`) × 3 rounds = **660 tasks**, 8 falsifiable expectations (`H1`–`H8`), and **28 pre-planned pairwise comparisons** (reducing family-wise false-clear rate under equal skill from 70 % across all 231 pairs to 28 %, simulated in `reviews/lb3/planned_pairs.py`).
- **Live pilots completed:** All 7 models passed `probe` on Radiance `2.13.0`, 22/22 real-model `S1` pilot runs passed cleanly, and `qwen4:low` completed `S6a`–`S9` (4/5 solved).
- **Measurement fixes:** Runs ended by `time limit` or `context window full` no longer count as `_tests_passed`, and host-cut replies (`cut`) are accounted for using Radiance `/metrics` deltas.
- **Recommendation:** Clean up `F-LB3-01` and `F-LB3-02`, integrate onto `master`, and tag `benchmark-v3.0.0`.

---

## 6. Roadmap (`Now` / `Next`) and maintainability posture

All five `Now` rows in [ROADMAP.md](../ROADMAP.md) match codebase reality:
1. **`M3.34` (LB3, `benchmark-v3.0.0`):** Runtime support merged (`v1.4.0`); study plan and pilots ready on `feat/lb3-plan` (`0cd1cab`). Needs cross-model review, `F-LB3-01`/`F-LB3-02` polish, tag `benchmark-v3.0.0`, and an exclusive 14–32 h GPU+RAM window (`>=52.5 GiB` free host memory for `mistral-5-nano`).
2. **`M3.8` (Independent attack on newest gateway parts):** Ready now — findings **`F-GW-01`..`F-GW-04`** above provide four concrete confirmed bypasses to close with failing tests before starting `M3.25` (*Attack first, then restructure*).
3. **`C9` (Close model server to LAN):** Open host firewall/bind check on Radiance port `8000` and LibreChat port `3080`.
4. **`M3.21` (One verdict per attempt in series report):** Confirmed open in [tools/bench_series.py](../../tools/bench_series.py), where `report()` still filters `valid` and sums `passed` from stored `c["status"]` rather than recomputed `judge(c)`.
5. **`P2.5` (Remove unused legacy code):** Confirmed open; ~4,000 lines and three prerequisite coverage tests remain mapped in [project-review-2026-12-22.md](project-review-2026-12-22.md), awaiting owner go-ahead.

**Structural debt (`Next`):** Three ~2.4–2.6 kLOC monoliths (`benchmark/runner.py`, `gateway/server.py`, `orchestrator/docker_driver.py`), 50 functions above 20 decision points (`M3.32`), duplicated client tables (`M3.23`), five separate safe file walkers ([LESSONS.md](../LESSONS.md)), and the driver-embedded delivery journal (`P2.3`) are all tracked and properly sequenced after `M3.8`.

---

## 7. Coverage (`Covered` / `Not covered`)

- **Covered (`confirmed`):**
  - Git history `v1.3.0..master`, tags, remote sync, GitHub Actions `push` runs for `98e70e6` and `0cd1cab`, and all 11 worktrees.
  - Local `make check` on `master` (`811` tests OK), plus `test_bench_series` (`79` tests OK) and `test_traceability` (`9` tests OK) on `feat/lb3-plan`.
  - Source-level audit of `I1`–`I10` across all runtime modules in [CODE-MAP.md](../CODE-MAP.md), frozen Stage 2 path immutability, `I10` result flags, and personal host-path checks.
  - Live Python reproducers against `gateway.server` and `gateway.gemini` (`F-GW-01`..`F-GW-04`).
- **Not covered (`not run`):**
  - `make test-docker` against host Docker (**not run**).
  - Live disposable Incus KVM guest and Radiance inference runs (**not run**).
  - External LAN reachability check against workstation ports `8000` / `3080` (`C9`, **not run**).
  - Full protocol fuzzing and mid-stream revocation race testing on `/v1/messages` (belongs to the dedicated `M3.8` slice).
