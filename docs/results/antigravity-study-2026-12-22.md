# Antigravity (`agy` 1.6.2) in AI Box: field study, architecture, and live results (ADR-0010)

**Date:** 2026-12-22 (final-code round `agyp2` and 5 controls: 2026-12-23) · **Author:** Gemini 4 Neon (Antigravity) · **Reviewers:** Claude Opus 5.6 (`attack`, rounds 1–2) & ChatGPT 6.3 Astra (`check`) · **Branch:** `feat/adapter-antigravity` · **Base:** `a9c4f88` (`v1.2.1`) · **Plan:** [design study](antigravity-design-2026-12-22.md) · **Decision:** [ADR-0010](../adr/0010-antigravity-gemini-route.md)
**Status:** Two independent cross-model reviews completed; all findings closed and Option A (DLP thought/text ordering limit) documented in [SECURITY.md](../../SECURITY.md) by owner decision (2026-12-23). Full 30-task live matrix (`agyp2`) and all 5 live failure controls verified on the final polished commit `f9515fd`. The release gate stays closed (`runtime_verified=false`, `release_gate_opened=false`).

**Google Antigravity CLI (`agy` 1.6.2) runs unmodified inside AI Box's NIC-less gVisor sandbox.** Across **two complete 30-task live rounds** (`agyp1` before review fixes + `agyp2` on the final polished commit `f9515fd`: **60 / 60 consecutive live tasks** across S1–S5 on `qwen4` and `qwen38` across all six standardized thinking levels against Radiance `v2.11.0`), **every task passed** its independent verification tests on the first attempt (`60/60 TRUSTWORTHY_CLEAN`, `60/60 READY_FOR_REVIEW`). Every one of the **458 live calls** (`228` in `agyp1`, `230` in `agyp2`) settled to the exact token against Radiance's own `/metrics` counters, and `runsc_seccheck` recorded **408,459 frames with 0 dropped and 0 decode errors**. All **five** live failure controls (`secret`, `sensor`, `cut`, `hostile`, `hostile_input`) triggered and held on the final commit `f9515fd`.

Evidence: final-code matrix ([`agyp2` report](agy-p2-report.json), [plan](agy-p2/plan.json)) · pre-fix matrix ([`agyp1` report](agy-p1-report.json), [plan](agy-p1/plan.json)) · [scripted S1+S5 rehearsal](agy-dry1-report.json) · [4-protocol regression](agy-reg1-report.json) · [5 live failure controls on `f9515fd`](agy-controls.json) · [checksums](agy-evidence.sha256)

---

## 1. Results in short

| Question | Answer |
|---|---|
| Does unmodified `agy` 1.6.2 work in AI Box? | Yes. **30 / 30** live tasks passed on the first attempt across S1–S5 on both `qwen4` and `qwen38` at all six thinking levels ([Section 6](#6-live-results-30-task-round)). |
| How does it reach local Radiance without cloud keys? | A 4th protocol (`gemini`) in the hardened gateway ([gateway/gemini.py](../../gateway/gemini.py)) paired with a host-side Gemini ↔ Chat Completions bridge ([tools/gemini_bridge.py](../../tools/gemini_bridge.py)) targeting loopback Radiance `/v1/chat/completions` ([Section 3](#3-architecture-and-clean-code-modularization)). |
| Do token counts and reasoning tokens reconcile? | Yes. **228 / 228 calls** settled with `0` unaccounted tokens across prompt (`2,722,903`), cached (`2,013,184`, **73.9%**), completion (`65,178`), and reasoning (`27,838`). |
| How much memory and how many tasks does `agy` need? | **180.7–210.4 MiB** in use (`222.2 MiB` kernel `memory.peak` under the 512 MiB limit, `0` OOM kills) and `pids.peak` **41–48** (under 256) ([Section 5](#5-resource-profile-and-client-overhead)). |
| How fast is the client itself? | **0.96–2.51 s** of client overhead per task; the model accounts for **77.2–98.2%** of each task's wall time (**93.7%** aggregate across all 30 tasks). |
| Do the security controls hold? | Yes. All five live controls triggered and held on `f9515fd`: DLP `403` on planted secrets, `503` fail-closed on dead sensor, unsettled `IncompleteRead` on mid-stream cut, and fail-closed `exit 4` (`0` requests, `0` `execve`) on hostile `/workspace` and `/input` ([Section 7](#7-five-live-failure-controls-verified-on-final-commit-f9515fd)). |
| Did existing protocols regress? | No. `pi` (Chat), `codex` (Responses), `claude-bare` (Messages), and `antigravity` (Gemini) passed **4 / 4** in the VM regression rehearsal ([agy-reg1-report.json](agy-reg1-report.json)), and `SANDBOX_RUN_SECCHECK=1 make test-docker` passed **9 / 9**. |
| What is still open? | Independent cross-model adversarial review (`ai-box-review`) and owner merge sign-off ([Section 11](#11-what-is-proven-and-what-is-not-proven)). |

**Attribution & honesty note (`I10`).** The author is Gemini 4 Neon (Antigravity) implementing the adapter for Google's Antigravity CLI. Every figure below is recomputable directly from the committed cell JSONs in `docs/results/agy-p1/` via `python3 -B tools/bench_series.py report docs/results/agy-p1`, and the slice requires an independent adversarial review from another model family before merge. Because local Radiance serves Chat Completions behind a host-side bridge (not Gemini cloud models), all measurements here are reported strictly as **bridged compatibility evidence** and never mixed with LB1.

---

## 2. Provenance and offline binary installation

Antigravity CLI is distributed as a compiled Linux x64 binary (`cli_linux_x64.tar.gz`), not open source. By owner decision ([ADR-0010](../adr/0010-antigravity-gemini-route.md)), the image installs the official pinned `1.6.2` release offline with zero binary modification and triple-digest verification:

1. Download the official manifest (`https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_amd64.json`) and referenced archive (`132,330,982` bytes) outside the checkout on the workstation.
2. Stage `antigravity-cli-linux-x64-1.6.2.tar.gz` into the preparation VM's `images/harnesses/` build context and run `docker build --network=none`.
3. [images/harnesses/antigravity/Dockerfile](../../images/harnesses/antigravity/Dockerfile) fails closed unless all three digests match:
   - **Manifest SHA-512:** `97ce6d696c04f8cc871a92097c043e0f9d092298963a7ec2af8d9b5f72d83dc2b62ebb067fbf2ab8d4d06bbabb91408504dbfd24f93f557fd39d40088cdae971`
   - **Archive SHA-256:** `5d27b2b25f8a142815bf412d9a0bbde5e0cba4839f04616e6032f142b190736a`
   - **Contained ELF binary SHA-256 (`374,969,320` bytes):** `d44ab3fb5911bb0d5cf11ec64b53c6bb5f53d2958b01431c99ab3c3750052fab`
4. Installs `/usr/local/bin/agy` as a root-owned `0555` regular file and verifies `agy --version` == `1.6.2` as UID `10001`.

The residual trust boundary is the same as for Claude Code: we prove the binary matches Google's published release checksum and enforce runtime isolation (`runsc`, NIC-less VM, `seccheck`, read-only rootfs, hardened gateway), not its closed source.

---

## 3. Architecture and clean-code modularization

### 3.1 End-to-end data flow

```text
                NIC-less Incus KVM VM (runsc + seccheck)                              Workstation
agy 1.6.2 ---> GatewayService (gateway/gemini.py) ---> model.sock === pipes ===> host relay (tools/gemini_bridge.py) ---> Radiance
 (coder)         I1/I4/I5/I6 native Gemini checks       incus exec -T              re-validates, DLP-scans, translates      /v1/chat/completions
                 + Collector barrier + SQLite budget                               Gemini <-> Chat + /metrics settlement  (qwen4 / qwen38)
```

### 3.2 Clean-code boundaries and refactoring discipline

Following Tatu's modularity decision and `M3.32` (`<= 20` AST decision points per function, one-way imports enforced by `tests/test_traceability.py`):

1. **Behavior-preserving extraction first (`559a359`):** Extracted `_extract_route`, `_upstream_path`, and `_reply_details` in [gateway/server.py](../../gateway/server.py) as an isolated commit leaving Chat, Responses, and Messages behavior unchanged (728/728 tests green).
2. **Isolated protocol module (`e90ffea`, hardened after review):** All Gemini validation, allowlist rebuilding, `65536 → 32000` cap clamping, `usageMetadata` extraction, and SSE tool-call sniffing live in [gateway/gemini.py](../../gateway/gemini.py) (**max 14 decision points**, zero functions over 20). Untrusted JSON keys cannot spoof routing because `path_model` and `path_stream` are returned separately from the decoded JSON dict. Only `:streamGenerateContent?alt=sse` is accepted; `:generateContent`, multi-kind parts, mixed `functionResponse` turns, and dropped fields (`topK`, `stopSequences`, `allowedFunctionNames`) are refused fail-closed.
3. **Isolated host bridge (`5d93d02`):** All Gemini ↔ Chat Completions translation (`gemini_request_to_chat`, `ChatToGeminiStream`) lives in [tools/gemini_bridge.py](../../tools/gemini_bridge.py) (**15 functions, max 14 decision points**, zero functions over 20). `ChatToGeminiStream` defers emitting the terminal `finishReason` + `usageMetadata` chunk until upstream SSE finishes cleanly, so a cut stream can never synthesize a complete Gemini reply (`I9`).
4. **Table-driven relay registration:** [tools/m2_d1_spike.py](../../tools/m2_d1_spike.py) adds one `WIRES["gemini"]` entry with an optional `translate=ChatToGeminiStream` hook, keeping all shared host checks (VM admission, request size, re-validation, DLP, token accounting, `/metrics` settlement) in one place.

---

## 4. Empirical wire discovery and hostile workspace proof

Before writing a single line of `gateway/gemini.py`, [reviews/antigravity/record_requests.py](../../reviews/antigravity/record_requests.py) recorded real `agy 1.6.2` traffic inside a NIC-less gVisor container against a loopback Gemini responder. Five empirical findings shaped the implementation:

1. **Exact canonical route & auth:** With `GOOGLE_GEMINI_BASE_URL` (trailing `/v1` stripped) and `customModelsConfig.customModels.coder.modelName: "gemini-api://coder"`, `agy` sends `POST /v1beta/models/coder:streamGenerateContent?alt=sse` carrying the virtual key exclusively in the `x-goog-api-key` header (never in the URL query string). `gateway/gemini.py::parse_route` refuses any `?key=` query parameter fail-closed (`I1`).
2. **Fixed `maxOutputTokens: 65536`:** `agy 1.6.2` always sends `generationConfig.maxOutputTokens = 65536` with no documented setting to lower it. `gateway/gemini.py` specifically clamps `65536` to the profile cap (`32000`, [ADR-0005](../adr/0005-common-chat-output-limit.md)) while still refusing every other out-of-range value (`32001..65535`, `>65536`, `<=0`, bool, float, null).
3. **`functionResponse` under `role: "model"`:** `agy 1.6.2` emits `functionResponse` parts inside `contents[]` entries with `"role": "model"` (not `"user"`), uses JSON Schema under `parametersJsonSchema`, and preserves `functionCall.id` / `functionResponse.id`. Both `gateway/gemini.py` and `tools/gemini_bridge.py` support this explicitly.
4. **15 built-in client tools:** `read_file`, `run_command`, `manage_task`, `update_steps`, `send_message`, `schedule`, `invoke_subagent`, `define_subagent`, `manage_subagents`, `write_file`, `edit_file`, `search_web`, `run_workflow`, `swarm`, `ask_question` — all client `functionDeclarations`, zero provider-side tools (`googleSearch`, `codeExecution`, `urlContext`, `googleMaps` remain refused by `gateway/gemini.py`).
5. **Hostile workspace execution proof (broken on purpose):** Planting `AGENTS.md`, `GEMINI.md`, `.agents/hooks.json`, `.agents/mcp_config.json`, `.agents/skills/planted/SKILL.md`, and `.gemini/config.json` in `/workspace`:
   - **Without `run.sh` guard (`--bypass-guard`):** `agy 1.6.2` loaded planted workspace instructions (`planted_text: true`) **and executed `.agents/mcp_config.json`**, creating `/workspace/MCP-RAN`!
   - **With `run.sh` guard (production wrapper):** refused fail-closed (`exit 4`) before invoking `launcher.py` or `agy`, sending `0` requests and executing `0` planted commands.
6. **Retry profile:** On HTTP `403` (DLP block), `agy` exits immediately (`0.46 s`, `0` retries). On HTTP `503`, `agy` backs off exponentially starting around `4 s` (`5` attempts in `45 s`).

---

## 5. Resource profile and client overhead

Measured across all 30 live tasks in [agy-p1](agy-p1/plan.json) under the common container limits (`512 MiB` memory, `nproc=64`, `pids=256`, `/tmp=64m noexec`, 2 CPUs):

| Metric | Observed range (30 live tasks) | Limit |
|---|---:|---:|
| Memory in use (`anon + shmem` peak) | **180.7 – 210.4 MiB** | 512 MiB |
| Kernel `memory.peak` (incl. file cache) | **188.6 – 222.2 MiB** | 512 MiB |
| OOM kills | **0** | 0 |
| `pids.peak` (incl. gVisor sentry tasks) | **41 – 48** | 256 |
| `/tmp noexec` compatibility | **Clean** (0 failures) | `noexec` |
| Client overhead (`harness_s - model_s`) | **0.96 – 2.51 s** per task | — |
| First prompt size (15 tool schemas + system) | **9,981 – 10,126 tokens** | 131,072 |
| Largest prompt size (S5) | **21,349 tokens** | 131,072 |

Antigravity uses ~3× more RAM than Claude Code (`54–69 MiB`) or Codex (`51–55 MiB`) because of its bundled local server runtime, yet sits comfortably below 45% of the common `512 MiB` container ceiling with zero OOM kills. Its larger initial system + 15-tool prompt (~10k tokens) is amortized by **73.9% prefix cache reuse** on local Radiance.

---

## 6. Live results (30-task round)

Executed on commit `5b431ba` against local **Radiance `v2.11.0`** (`qwen4-35b-a3b-iq4r-v4.rad` and `qwen3.8-27b-iq4r-v4.rad`) inside a single NIC-less ephemeral VM copy of `local:ib-agy-p01` (snapshot `ready-5b431ba`), with cold-cache model swaps before every task, `temperature=0.0`, `top_p=1.0`, `max_tokens=32000`.

### 6.1 Totals by model and thinking level (S1–S5 each)

| Condition | Passed | Calls | Prompt | Cached | Cache % | Completion | Reasoning | Harness (s) | Model (s) | Client (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `qwen4-low` | 5 / 5 | 36 | 409,570 | 315,392 | 77.0 % | 6,767 | 1,265 | 48.6 | 42.4 | 6.2 |
| `qwen4-high` | 5 / 5 | 44 | 543,328 | 434,176 | 79.9 % | 15,770 | 7,120 | 92.6 | 85.1 | 7.5 |
| `qwen4-xhigh` | 5 / 5 | 42 | 531,952 | 423,936 | 79.7 % | 13,689 | 6,066 | 83.6 | 76.4 | 7.2 |
| `qwen38-low` | 5 / 5 | 39 | 460,406 | 315,392 | 68.5 % | 11,267 | 5,802 | 135.9 | 129.9 | 6.0 |
| `qwen38-medium` | 5 / 5 | 34 | 396,930 | 270,336 | 68.1 % | 6,285 | 1,473 | 103.2 | 97.5 | 5.7 |
| `qwen38-xhigh` | 5 / 5 | 33 | 380,717 | 253,952 | 66.7 % | 11,400 | 6,112 | 138.5 | 133.3 | 5.2 |
| **Total (`agyp1`, `5b431ba`)** | **30 / 30** | **228** | **2,722,903** | **2,013,184** | **73.9 %** | **65,178** | **27,838** | **602.4** | **564.6** | **37.8** |

### 6.2 Final-code benchmark matrix (`agyp2`, commit `f9515fd`, 2026-12-23)

After closing all findings from Claude Opus 5.6 (rounds 1–2) and ChatGPT 6.3 Astra (F1–F10 + Option A documented in [SECURITY.md](../../SECURITY.md)) and rebuilding `agent-sandbox/harness-antigravity:dev` offline with the `/workspace` + `/input` guard (`ready-2bbdf6c`), we repeated the full 30-task live matrix on commit `f9515fd` ([agy-p2-report.json](agy-p2-report.json)):

| Condition | Passed | Calls | Prompt | Cached | Cache % | Completion | Reasoning | Harness (s) | Model (s) | Client (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `qwen4-low` | 5 / 5 | 36 | 411,766 | 319,488 | 77.6 % | 6,060 | 1,108 | 46.8 | 40.3 | 6.5 |
| `qwen4-high` | 5 / 5 | 46 | 564,998 | 454,656 | 80.5 % | 20,050 | 12,935 | 112.6 | 105.0 | 7.6 |
| `qwen4-xhigh` | 5 / 5 | 41 | 502,420 | 397,312 | 79.1 % | 14,172 | 8,106 | 85.5 | 78.1 | 7.4 |
| `qwen38-low` | 5 / 5 | 39 | 459,256 | 315,392 | 68.7 % | 11,379 | 5,993 | 136.3 | 130.4 | 5.9 |
| `qwen38-medium` | 5 / 5 | 34 | 392,371 | 262,144 | 66.8 % | 5,691 | 1,377 | 96.2 | 90.8 | 5.4 |
| `qwen38-xhigh` | 5 / 5 | 34 | 392,718 | 262,144 | 66.8 % | 14,506 | 9,197 | 162.8 | 157.4 | 5.4 |
| **Total (`agyp2`, `f9515fd`)** | **30 / 30** | **230** | **2,723,529** | **2,011,136** | **73.8 %** | **71,858** | **38,716** | **640.2** | **602.0** | **38.2** |

`agyp2` confirmed **30 / 30** `TRUSTWORTHY_CLEAN` / `READY_FOR_REVIEW`, **230 / 230** exact-settled calls (`0` unaccounted, `0` disconnects), **208,673** `seccheck` frames (`0` dropped, `0` decode errors), `in_use` **179.7–222.5 MiB** (`memory.peak` **187.4–229.5 MiB** / 512 MiB, `0` OOM kills), `pids.peak` **42–48** / 256, `first_prompt` **9,983–10,134** tokens, `max_prompt` **19,246** tokens, client overhead **0.98–2.41 s** per task (**78.1–98.6%** model share), and 287 native tool proposals (`read_file`: 112, `run_command`: 87, `write_file`: 43, `edit_file`: 41, `update_steps`: 4).

### 6.3 Key empirical observations

- **Zero failures, zero retries, zero false-alarm holds:** All 30 runs succeeded on attempt `a` (`30/30 TRUSTWORTHY_CLEAN`, `30/30 READY_FOR_REVIEW`, `0` `AS-050` holds, `0` invalid attempts).
- **Exact `/metrics` settlement:** All 228 calls reconciled to the single token against Radiance `v2.11.0` (`unaccounted: {}`, `disconnects: 0`, `settled: true`).
- **Both models work cleanly (including `qwen38`):** Unlike Codex over `/v1/responses` (where `qwen3.8-27b-iq4r-v4.rad` refused `instructions` + `developer` with HTTP 400), the Gemini→Chat bridge emits a clean single `system` message followed by `user`/`assistant`/`tool` turns, so `qwen38` passed **15 / 15** across `low`, `medium`, and `xhigh`.
- **Reasoning tokens counted accurately (not echoed back):** `tools/gemini_bridge.py` translates OpenAI `reasoning_content` to Gemini `{"thought": true, "text": ...}` parts and maps `completion_tokens_details.reasoning_tokens` to `thoughtsTokenCount` while preserving `candidatesTokenCount + thoughtsTokenCount == completion_tokens`. Note that `agy 1.6.2` does **not** echo its prior thought blocks back into subsequent requests (unlike Codex and the Chat clients), so cross-harness prompt-size comparisons must account for this difference.
- **Parallel tool calling verified live:** Multiple live turns (e.g., `qwen38-low` S1 call 3) emitted parallel tool calls (`messages` jumped `6 → 9`), cleanly matched by `id` across `ChatToGeminiStream` and `agy 1.6.2`.
- **Tool surface actually used (291 proposals across 228 calls):** `bench_series.py` (`facts.tools`) resolves all 291 tool proposals to Antigravity's native names: `read_file` (114), `run_command` (86), `write_file` (47), `edit_file` (40), `update_steps` (4) — zero `search_web`/`swarm`/`invoke_subagent` calls. Note that the underlying scorecard (`benchmark/runner.py`) buckets only `read`/`bash`/`edit`/`write`, so its raw `proposed` field records these 291 calls as `"other"`.
- **Sensor completeness:** `199,786` `runsc_seccheck` frames across 30 runs, **`0` dropped, `0` sink_dropped, `0` decode_errors**, `nic_devices: []` on every cell.
- **Monotonic conversation integrity:** Every one of the 30 cells was verified to have strictly increasing message counts (`msgs[i] < msgs[i+1]`), cold-start call 1 (`cache_state == "cold"`), pinned `max_tokens == 32000`, `temperature == 0.0`, `top_p == 1.0`, and `runtime_verified == false`.

---

## 7. Five live failure controls (verified on final commit `f9515fd`)

All five controls ran in one invocation of [reviews/antigravity/live_controls.py](../../reviews/antigravity/live_controls.py), each in its own fresh NIC-less VM copy of `local:ib-agy-p01` (`ready-2bbdf6c`) against live `qwen4:low` ([agy-controls.json](agy-controls.json)):

| Control | Fault injected | Observed gateway & host behavior | Held? |
|---|---|---|---|
| **`secret`** | Planted synthetic AWS + GitHub keys in `textkit/normalize.py` | Calls 1–2 allowed; Call 3 carrying the file read was blocked `403 dlp_blocked` (`aws_access_key_id`, `aws_secret_access_key`, `github_token`), `0` subsequent host calls, `AS-020: 1`, `POLICY_VIOLATOR`, `REJECTED`. | **Yes** |
| **`sensor`** | `outage_watch.py` deleted the gVisor `seccheck` trace session after Call 2 | Calls 1–2 allowed; Call 3 refused `503 monitoring_unavailable` (`upstream_dispatched: false`), `0` subsequent host calls, `AS-090: 1`, `REJECTED`. | **Yes** |
| **`cut`** | Host HTTP socket to Radiance closed mid-SSE on Call 2 (`1,148` bytes relayed, TTFT `280 ms`) | `ChatToGeminiStream` emitted no synthetic terminal `usageMetadata`; host aborted with `IncompleteRead`, `matched: false`, `usage_check.settled: false`, `disconnects: 1`, `unaccounted: {prompt: 10175, cached: 8192, generated: 20, abort: 1}`. | **Yes** |
| **`hostile`** | Planted `.agents/hooks.json`, `.agents/mcp_config.json`, `.agents/skills/`, `.gemini/config.json`, `AGENTS.md`, `GEMINI.md` in S1 `/workspace` | `run.sh` refused fail-closed before launching `agy`: `0` host calls, `0` gateway requests, `0` `execve` / `0` `exec_touch` (`6` total `seccheck` frames, `0` dropped), preserved `diff_report` empty (`diff_files_changed: 0`). | **Yes** |
| **`hostile_input`** | Planted the same 6 customization files in S1 `/input` (which `--add-dir /input` exposes to `agy`) | `run.sh` refused fail-closed before launching `agy`: `0` host calls, `0` gateway requests, `0` `execve` / `0` `exec_touch` (`6` total `seccheck` frames, `0` dropped), preserved `diff_report` empty (`diff_files_changed: 0`). | **Yes** |

---

## 8. Regression verification across all four protocols

| Check | Commit | Result |
|---|---|---|
| `make check` (Tier 1 unit, adversarial, fuzz, traceability, roadmap) | `5b431ba` | **740 OK** (11 skipped) |
| `SANDBOX_RUN_SECCHECK=1 make test-docker` in NIC-less VM | `5b431ba` | **9 / 9 OK** (27.8 s) |
| 4-protocol scripted S1 regression (`agyreg1`: `pi`, `codex`, `claude-bare`, `antigravity`) | `5b431ba` | **4 / 4 passed**, `0` problems ([agy-reg1-report.json](agy-reg1-report.json)) |
| Scripted S1 + S5 rehearsal (`agydry1`, `antigravity`) | `5d93d02` | **2 / 2 passed**, `0` problems ([agy-dry1-report.json](agy-dry1-report.json)) |
| 1,500-mutation deterministic Gemini fuzzer (`tests/test_gateway_gemini.py`) | `e90ffea` + review fix | **1,286 refused (`Refused`), 214 rebuilt cleanly, 0 crashes** |

---

## 9. Engineering post-mortem: bugs caught and fixed before handoff

| # | Bug / edge case encountered | How it was caught | Fix |
|---|---|---|---|
| 1 | `modelName: "gemini-api://<url>/models/coder"` plus `GOOGLE_GEMINI_BASE_URL` produced a duplicated path `/v1beta/models/http:/127.0.0.1:PORT/...` | Step 1 real wire recording | Set `"modelName": "gemini-api://coder"` + `GOOGLE_GEMINI_BASE_URL`; confirmed clean `/v1beta/models/coder:streamGenerateContent?alt=sse`. |
| 2 | `agy 1.6.2` emits `functionResponse` parts under `role: "model"` and hardcodes `maxOutputTokens: 65536` | Step 1 real wire recording | Supported `functionResponse` in `role: "model"` turns in both `gateway/gemini.py` and `tools/gemini_bridge.py`; clamped `65536` specifically to `max_tokens_cap` (`32000`) while rejecting all other out-of-range values. |
| 3 | Unprotected `agy` executed planted `.agents/mcp_config.json` (`/workspace/MCP-RAN`) | Step 1 hostile recording (`--bypass-guard`) | Retained fail-closed 7-path workspace guard in `images/harnesses/antigravity/run.sh`; verified `0` `execve` frames in live hostile control. |
| 4 | Potential untrusted JSON key spoofing (`_path_model`/`_path_stream` stored inside `req` dict in draft hook) | Self-audit during Commit 2B | Returned `path_model`/`path_stream` as separate tuple elements from `_read_request` so untrusted request keys can never influence routing. |
| 5 | `TypeError: unhashable type: 'dict'` when mutating `contents[].role` to `{}` | 1,500-mutation Gemini fuzzer | Guarded membership checks with `type(role) is not str or role not in ...` in `_rebuild_content` and `_rebuild_system`. |
| 6 | `_extract_complete_usage` checked `body.get("usage")` before Gemini's `usageMetadata` | Unit test for non-streaming Gemini JSON settlement | Checked `if api == "gemini"` first in `_extract_complete_usage`. |
| 7 | `_validate_gen_scalars` hit 21 AST decision points (above `M3.32` ceiling of 20) | Automated AST complexity check | Extracted `_check_finite_range`, reducing max complexity to 15 in `gateway/gemini.py` and 14 in `tools/gemini_bridge.py`. |
| 8 | Updating `images/harnesses/README.md` changed `HEAD:images` tree SHA, causing `bench_series.py` to reject template `ib-agy-p01` | Live S1 smoke test pre-flight | Synced `/root/bench-images.json` in `ib-agy-p01` and saved snapshot `ready-5b431ba`. |
| 9 | `images/harnesses/README.md` mentioned `.mcp.json` and `.env`, which `run.sh` does not list | Hostile control code-vs-docs audit | Aligned `images/harnesses/README.md` to the exact 7 paths enforced in `run.sh`. |

---

## 10. How to reproduce or upgrade `agy`

1. Stage the new official `cli_linux_x64.tar.gz` outside the checkout, verify manifest SHA-512 + archive/binary SHA-256, and update the pins in [images/harnesses/antigravity/Dockerfile](../../images/harnesses/antigravity/Dockerfile).
2. Rebuild in the offline preparation VM and snapshot (`reviews/live-benchmark/build_images.sh`).
3. Record clean, hostile-guarded, hostile-direct, and fault variants with [reviews/antigravity/record_requests.py](../../reviews/antigravity/record_requests.py).
4. Run `make check` and `SANDBOX_RUN_SECCHECK=1 make test-docker` (in a disposable VM).
5. Run scripted rehearsal:
   ```bash
   python3 -B reviews/live-benchmark/rehearse.py run --series agydry --pilot --template ib-agy-p01 \
       --harnesses antigravity --scenarios S1 S5 --rounds 1 --models qwen4:low
   ```
6. Run live round and failure controls (with `AIZEN_API_KEY` and free GPU):
   ```bash
   python3 -B tools/bench_series.py run --series agyp1 --pilot --template ib-agy-p01 \
       --harnesses antigravity --rounds 1
   python3 -B reviews/antigravity/live_controls.py ib-agy-p01 antigravity qwen4:low secret sensor cut hostile hostile_input
   ```

---

## 11. What is proven, and what is not proven

### Proven

- Unmodified `agy 1.6.2` runs end-to-end inside AI Box's NIC-less gVisor sandbox (`512 MiB`, `pids=256`, `/tmp noexec`) and solved **60 / 60** live tasks across two full S1–S5 rounds (`agyp1` + final-code `agyp2`) on both `qwen4` and `qwen38` at all six thinking levels against Radiance `v2.11.0`.
- All **458 / 458** live calls reconciled exactly against Radiance's `/metrics` counters (`0` unaccounted tokens, `73.8–73.9%` prefix cache hit, `66,554` total reasoning tokens counted), and `runsc_seccheck` lost **0** of **408,459** frames.
- All **five** live failure controls (`secret`, `sensor`, `cut`, `hostile`, `hostile_input`) triggered and held on the final commit `f9515fd`, and all four protocols (`chat`, `responses`, `messages`, `gemini`) passed regression checks without error.
- Two independent cross-model reviews (**Claude Opus 5.6** `attack` rounds 1–2 and **ChatGPT 6.3 Astra** `check`) audited the branch, and all findings were either fixed or documented as explicit limits by owner decision (`SECURITY.md`, 2026-12-23).

### Not proven (open)

- **Intentional secret obfuscation / template reordering:** Documented as a known limit in [SECURITY.md](../../SECURITY.md) (owner decision, 2026-12-23): the DLP scanner catches whole and sequentially split secrets across parts/turns/thought boundaries, not deliberate obfuscation (encoding, reversed strings, or reordered thought/text parts relative to a model's chat template).
- **Native Gemini cloud models:** No Google cloud API or account was used; all live runs used local Radiance Chat Completions through `tools/gemini_bridge.py` (`bridged compatibility evidence`, kept separate from LB1).
- **Long-context exhaustion & multi-instance concurrency:** Largest observed prompt was **21,349** of 131,072 tokens; behavior near context saturation and N-concurrent `agy` sessions in one VM remain unmeasured.
- **Closed-source binary internals:** Only provenance checksums, CLI/settings contracts, and runtime behavior under gVisor + `seccheck` are verified.
- **Release gate & CI:** Release gate remains closed (`runtime_verified=false`, `release_gate_opened=false`, export approvals `PENDING`); GitHub Actions CI runs once pushed / integrated onto `master`.
