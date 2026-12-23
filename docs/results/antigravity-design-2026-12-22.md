# Antigravity (`agy`) and the Gemini route: design study and implementation plan

**Date:** 2026-12-22 · **Author:** Gemini 4 Neon (Antigravity) · **Branch:** `feat/adapter-antigravity` · **Base:** `a9c4f88` (`v1.2.1`)
**Status:** Approved by Tatu ([ADR-0010](../adr/0010-antigravity-gemini-route.md)); implementation in progress. `runtime_verified=false`, `release_gate_opened=false`.

Tatu approved adding Google Antigravity CLI (`agy`) as harness ID `antigravity` on 2026-12-22 ([ADR-0010](../adr/0010-antigravity-gemini-route.md)). This study records the architecture, documented protocol contract, security invariants, clean-code modularization, and verification plan before implementation begins.

## 1. Summary

- **A fourth API.** Official Antigravity CLI (`agy` v1.6.2) in API-key / custom-endpoint mode (`modelProvider: "gemini"`, `GEMINI_API_KEY`, `GOOGLE_GEMINI_BASE_URL`, `customModelsConfig`) speaks the Google Gemini Developer API. Local Radiance 2.5.0 exposes `/v1/chat/completions`, `/v1/responses`, and `/v1/messages`, with no native Gemini endpoint.
- **Native gateway enforcement + host relay bridge.** Unmodified `agy` v1.6.2 runs inside the NIC-less gVisor sandbox speaking Gemini to the hardened gateway (`gateway/gemini.py`), which enforces `I1`–`I6` on the native Gemini payload. The host relay (`tools/gemini_bridge.py` via `WIRES["gemini"]`) re-validates and DLP-scans the request, translates Gemini to OpenAI Chat Completions for local Radiance 2.5.0, reconciles usage against Radiance's `/metrics` counters, and streams valid Gemini SSE responses back to the guest.
- **Record first, measure first.** `agy` v1.6.2 is a 358 MB glibc ELF executable that embeds a local language server under `--no-server`. Step 1 builds the pinned offline image and measures memory, PIDs, wire requests, retries, and hostile-workspace behavior inside a NIC-less VM against a loopback recorder before opening any gateway field.
- **Modular clean-code structure.** Existing `openai`, `responses`, and `anthropic` gateway routes remain untouched ahead of M3.8. A minimal, behavior-preserving dispatch hook lands in `gateway/server.py` as its own commit, while all new protocol and bridge logic lives in `gateway/gemini.py` and `tools/gemini_bridge.py` (`<= 20` decision points per new function, respecting the one-way import rule in [CODE-MAP.md](../CODE-MAP.md)).

## 2. Decisions (Tatu, 2026-12-22)

1. **Architecture A:** Unmodified `agy` v1.6.2 in the NIC-less gVisor sandbox + 4th `gemini` protocol in the gateway + host-side Gemini-to-Chat bridge to local Radiance 2.5.0 (zero cloud keys; results reported separately as bridged compatibility evidence).
2. **Modular refactoring scope:** Minimal behavior-preserving dispatch hook in `gateway/server.py` (separate commit) + dedicated `gateway/gemini.py` and `tools/gemini_bridge.py`.
3. **Harness ID & provenance:** Harness ID `antigravity` (binary `/usr/local/bin/agy`, image `agent-sandbox/harness-antigravity:dev`), pinning official closed-source `v1.6.2` (`cli_linux_x64.tar.gz`) verified offline with both manifest SHA-512 and pinned SHA-256 checksums.
4. **Live VM verification:** Build in a NIC-less Incus preparation VM descended from the verified benchmark template, snapshot cleanly, and verify both scripted rehearsal and live VM runs end-to-end.

**Rules of use.** No reverse engineering or binary modification is performed. Configuration uses strictly documented CLI flags, environment variables, and `settings.json` schema fields published at `antigravity.google/docs/*` and `antigravity.google/schemas/v1/settings.json`. No Google account or cloud endpoint is used during sandbox runs.

## 3. Implementation plan

```text
                 VM without network                                                    Workstation
agy 1.6.2 ---> gateway (gemini) ---> lab socket -> guest adapter === pipes ===> host relay (Gemini<->Chat) ---> Radiance
steps 1, 4     step 2                step 3        step 3                       step 3                          steps 5, 6
```

| Step | Work | Environment | Done when |
|---|---|---|---|
| 0 | Commit ADR-0010 and this design study | Workstation | `make check` green with valid links and traceability. |
| 1 | Build pinned offline image (`images/harnesses/antigravity/`), record real `agy` requests, measure memory/PIDs, test hostile workspace. **Go or stop.** | Workstation + VM | S1 finishes against scripted Gemini replies within limits (`<= 460 MiB` in-use, `<= 256` tasks). Every request, header, tool, and retry is explained. |
| 2 | Behavior-preserving dispatch hook in `gateway/server.py` (separate commit), then add `gateway/gemini.py` + adversarial, split-secret, and fuzz tests. | Workstation | Recorded shapes pass; every accepted field has a refusal test; split secrets blocked `403`; Chat/Responses/Messages tests unchanged. |
| 3 | Add `tools/gemini_bridge.py`, `WIRES["gemini"]` in `tools/m2_d1_spike.py`, `tools/bench_series.py`, `mockllm/mock_llm.py`, `reviews/live-benchmark/rehearse.py`. | Workstation | `make check` green; unmocked end-to-end test settles usage and enforces DLP/barrier/cut-stream fail-closed behavior. |
| 4 | Scripted S1 and S5 in the full sandbox (`runsc` + `seccheck` + gateway + relay), hostile workspace control, and `SANDBOX_RUN_SECCHECK=1 make test-docker`. | NIC-less VM | S1 & S5 `TRUSTWORTHY_CLEAN`, `0` dropped sensor frames, `0` planted hooks/MCPs executed, Docker suite green. |
| 5 | Calibrate `gemini_bridge` against live Radiance 2.5.0 (`qwen4` and `qwen38`). | Workstation + GPU | Usage and finish reasons reconcile `0`-gap against Radiance `/metrics`, cold/warm cache and cut stream verified. |
| 6 | Live pilot (S1–S5) and four failure controls (secret, dead sensor, cut stream, hostile repository). | NIC-less VM + GPU | Settled usage on every call, `0` dropped frames, all four controls triggered and held. |
| 7 | Publish field study, redacted evidence, checksums, living-doc updates, and hand off for independent cross-model adversarial review. | Workstation | `make check` green; independent model reviews and approves before owner merge. |

## 4. Official `agy` v1.6.2 contract

Verified from `antigravity.google/docs/cli/reference.md`, `cli/headless.md`, `install.md`, `settings.md`, `cli/troubleshooting.md`, `customization-discovery.md`, and `schemas/v1/settings.json`:

- **Invocation:** `agy -p --no-server --dangerously-skip-permissions --disable-slash-commands --add-dir /input --settings /tmp/agy-config/settings.json --model coder "<prompt>"` (exact flag order and behavior confirmed in Step 1).
- **Provider & auth:** `"modelProvider": "gemini"` in `settings.json`, virtual key passed only via `GEMINI_API_KEY` env var (mapped from `OPENAI_API_KEY`, never written to disk, `I1`), custom endpoint via `GOOGLE_GEMINI_BASE_URL` and `customModelsConfig.customModels.coder` (`modelName: "gemini-api://<base_url>/models/coder"`, `maxTokens: 131072`, `toolFormatterType: "TOOL_FORMATTER_TYPE_NONE"`, text-only `modelFeatures`).
- **Quiet / offline switches:** `AGY_CLI_DISABLE_AUTO_UPDATE=true`, `AGY_CLI_GRAPHICS=off`, `AGY_CLI_OSC94=off`, `sharedServer: "off"`, `enableTerminalSandbox: false`, `notifications: false`, `showTips: false`, `showFeedbackSurvey: false`, `historySize: 0`, `artifactReviewPolicy: "always-proceed"`, `toolPermission: "always-proceed"`, `disableSlashCommands: true`.
- **Workspace attack surface:** `agy` scans `.agents/` (plus `.agent/`, `_agents/`, `_agent/`), `.gemini/config.json`, `AGENTS.md`, and `GEMINI.md` for hooks, MCP servers, plugins, rules, and skills. `run.sh` fails closed if these exist in `/workspace` (matching `qwen-code` and `deepseek`), and Step 1 tests `agy`'s own behavior on a hostile workspace with and without the guard.

## 5. Four protocols side by side

| | Chat (8 clients) | Responses (Codex) | Messages (Claude Code) | Gemini (Antigravity) |
|---|---|---|---|---|
| **Path** | `/v1/chat/completions` | `/v1/responses` | `/v1/messages` (`?beta=true`) | `/v1beta/models/<model>:streamGenerateContent?alt=sse` (or `:generateContent`) |
| **Auth** | `Authorization: Bearer` | `Authorization: Bearer` | `Bearer` / `x-api-key` | `x-goog-api-key` (reject `?key=` query keys) |
| **Model** | Body `model` | Body `model` | Body `model` | URL path `/models/<model>:` |
| **Instructions** | `system` / `developer` | `instructions` / `developer` | Top-level `system` | Top-level `systemInstruction` |
| **Output limit** | `max_tokens` | `max_output_tokens` | `max_tokens` | `generationConfig.maxOutputTokens` |
| **Thinking** | `reasoning_effort` | `reasoning.effort` | `output_config.effort` | `generationConfig.thinkingConfig` |
| **Tool call** | `tool_calls` (JSON str) | `function_call` (JSON str) | `tool_use` (JSON obj) | `parts[].functionCall` (`name`, `args` obj) |
| **Tool result** | `tool` message | `function_call_output` | `tool_result` block | `parts[].functionResponse` (`name`, `response` obj) |
| **Usage** | `prompt_tokens` / `completion_tokens` | `input_tokens` / `output_tokens` | `input_tokens` (+ `cache_*`) / `output_tokens` | `usageMetadata` (`promptTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount`, `cachedContentTokenCount`) |
| **Finish reason** | `finish_reason` | `status` + `incomplete_details` | `stop_reason` | `candidates[0].finishReason` + tool-call presence |

## 6. Questions Step 1 must answer before opening the gateway

| Question | Fallback if bad |
|---|---|
| Does `agy 1.6.2` (`--no-server`) fit in `512 MiB`, `nproc=64`, `pids=256`, `/tmp=64m noexec`? | Report exact peaks to Tatu (`ADR-0009` limit setting or common change). |
| What exact HTTP path, query string, headers, and JSON fields does `agy` send? | Match `gateway/gemini.py` strictly to recorded shapes; quiet extras via client config first. |
| Does `agy` send `GEMINI_API_KEY` via `x-goog-api-key` header or `?key=` query? | Refuse or scrub query keys so credentials never enter `http.route` audit logs (`I1`). |
| Does `agy` attempt any non-gateway network call, keyring/D-Bus access, or update check? | Identify documented disable switch; verify `seccheck` shows only the gateway connection. |
| What built-in tool names and schema shapes does `agy` advertise under `TOOL_FORMATTER_TYPE_NONE`? | Record exact list in `registry.py` and `bench_series.py`; suppress web/browser tools via `permissions.deny`. |
| Does `agy` require `thoughtSignature` or call IDs across multi-turn tool calls? | Emit required fields cleanly in `tools/gemini_bridge.py` and the scripted recorder. |
| How does `agy` retry `403`, `503`, and cut SSE streams? | Record retry count and verify clean termination in failure controls. |
| What does `agy` load from a hostile workspace containing `.agents/hooks.json`, `.agents/mcp_config.json`, `.gemini/config.json`, `AGENTS.md`, `GEMINI.md`? | Keep fail-closed workspace guard in `run.sh` and report empirical behavior. |
| Does `agy` leave any files in `/workspace` or embed random temp paths in the prompt? | Pin deterministic `/tmp/agy-home` path and verify zero workspace residue. |
