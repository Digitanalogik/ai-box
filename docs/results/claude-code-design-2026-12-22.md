# Claude Code and the Messages route: design study and implementation plan (M3.8, M3.9)

**Date:** 2026-12-22 · **Author:** Claude Opus 5.6 (Claude Code) · **Branch:** `feat/adapter-claude` · **Base:** `5f40dd7`
**Status:** carried out. The [study](claude-code-study-2026-12-22.md) has the results, the answers to all questions and the state of the review. This document keeps the plan as Tatu approved it: it describes the code at `5f40dd7`, before any change, and what we expected to find. `runtime_verified=false`, `release_gate_opened=false`.

Tatu reopened Claude Code as a benchmark subject on 2026-12-22 ([ADR-0008](../adr/0008-claude-code-messages-route.md)). This study lists what has to change before it can run inside AI Box, in which order, and what proves each step.

## 1. Summary

- **A third API.** Claude Code sends its requests to `/v1/messages`. The gateway has a route for that API but refuses the requests Claude Code sends. The lab socket, the guest adapter and the host relay do not carry it at all.
- **Eight steps.** Claude Code first starts in step 2, in a VM without network and against scripted replies. It meets a live model in step 7.
- **Memory is the largest risk.** Anthropic [asks for 4 GB or more](https://code.claude.com/docs/en/setup). Our containers get 512 MiB. Step 2 measures this before the larger part of the work starts.
- **The gateway has four errors today** ([section 4](#4-four-errors-in-todays-gateway)). Three are in the Messages route, which no measured client has used. The fourth concerns all routes. None affects the LB1 or Codex results.
- **Few additions.** Claude Code has documented switches for most of what the gateway refuses. Three or four small additions should remain ([section 5](#5-what-claude-code-sends)).

## 2. Decisions

Tatu decided on 2026-12-22:

1. **The unsupported combination is acceptable** ([ADR-0008](../adr/0008-claude-code-messages-route.md)). Anthropic "[doesn't support routing Claude Code to non-Claude models through any gateway](https://code.claude.com/docs/en/llm-gateway)". The purpose here is a secure runtime and our own telemetry: memory, processes, requests and tool calls. Every result is described as client compatibility evidence, never as a measure of Claude Code with Claude models.
2. **Bare mode first, and the mode stays a setting.** Anthropic recommends `--bare` [for scripted calls](https://code.claude.com/docs/en/headless#start-faster-with-bare-mode). It offers shell, read and edit tools and skips hooks, skills, subagents, MCP servers and `CLAUDE.md`. Normal mode offers more tools and also starts hooks and MCP servers that the workspace configures, [even in a folder nobody has trusted](https://code.claude.com/docs/en/permissions#what-runs-before-you-trust-a-folder). Bare mode fits the benchmark rule of [minimal tools and no background calls](../harness-benchmark.md#controls-and-schedule). Reports name the mode.
3. **The memory limit becomes an option for all clients** ([ADR-0009](../adr/0009-configurable-memory-limit.md)). If 512 MiB is too small, that is a finding about Claude Code, and the default rises for everyone.
4. **Old design decisions give way where they block Claude Code.** Each change is recorded before and after.
5. **Install the current release, 2.1.355, from npm.** Claude Code is published without its source, so there is nothing to build ourselves.

**Rules of use.** This study found no rule against the combination in the documentation, the [legal page](https://code.claude.com/docs/en/legal-and-compliance), the [commercial terms](https://www.anthropic.com/legal/commercial-terms) or the [consumer terms](https://www.anthropic.com/legal/consumer-terms). Both terms forbid reverse engineering and using the services to build a competing product. For products and services that run Claude Code, the legal page also requires an unmodified binary with all its sign-in methods left in place. The work here does not reverse engineer or modify the program, and no Anthropic account, key or service is used during a run. This is a reading of the texts, not legal advice.

## 3. Implementation plan

```text
                 VM without network                                              Workstation
Claude Code ---> gateway ---> lab socket ---> guest adapter === pipes ===> host relay ---> Radiance
steps 2 and 5    steps 1, 3   step 4          step 4                       step 4          step 6
```

| Step | Row | Work | Needs | Done when |
|---|---|---|---|---|
| 1 | M3.8 | Correct four errors in the gateway | Workstation | The four cases fail on `5f40dd7` and pass after the change. Chat and Responses tests pass unchanged. |
| 2 | M3.9 | Build the pinned image, record what Claude Code sends, measure memory. **Go or stop.** | VM | S1 finishes against scripted replies with at most 460 MiB in use (10 % spare). Every request is explained. |
| 3 | M3.8 | Accept the recorded requests in the gateway, nothing more | Workstation | The recorded requests pass. Each accepted field has a test that refuses a wrong value. |
| 4 | M3.8 | Carry Messages through the lab socket, guest adapter, relay and reports | Workstation | `make check` and the scripted rehearsal of S1 and S5 pass. |
| 5 | M3.9 | Scripted S1 and S5 in the full sandbox, plus one hostile workspace | VM | Both tasks are `TRUSTWORTHY_CLEAN`, no sensor frame is lost, no planted setting takes effect. |
| 6 | M3.8 | Calibrate Radiance's Messages route | GPU | Every call settles against Radiance's counters, as JSON and as a stream. |
| 7 | M3.9 | Live pilot S1–S5 and three failure controls | VM, GPU | The [admission checks](../testing.md#tagged-benchmark-preparation) pass with settled usage. |
| 8 | M3.9 | Review and publish, then the matrix if Tatu wants it | VM, GPU | A reviewer from another model family approves. |

**Outcome:** step 1 is `bbf8fd9`, step 2 `6038073` (go: the client needs far less than 512 MiB), step 3 `be4f66b`, step 4 `c6c4c97` and `730206b`, step 6 `729fe14`. The [study](claude-code-study-2026-12-22.md#121-what-was-run) lists what was run for steps 5 to 8, and what the review found.

Steps 1 and 2 do not depend on each other. The rest follow in order. For scale, the Codex change touched 19 files outside `docs/` (+1,777/−118 lines). Hand over each step separately and justify any step above 500 product lines ([AGENTS.md](../../AGENTS.md) §4).

The author of this study is a Claude model and the client is Anthropic's. An independent reviewer and published author names matter more here than usual.

### Step 1 · Correct the gateway

Files: `gateway/server.py`, `tests/test_gateway_{adversarial,server}.py`

- Write the cases from section 4 as tests first and see them fail.
- Scan all `thinking` blocks of a message as one text, because Radiance [joins them without a separator](https://codeberg.org/StillDeadcode/radiance/src/tag/v2.5.0/core/server/oai_anthropic.cpp#L463).
- Count the whole prompt as `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`. In a stream, take the counts from the last `message_delta`. Use `message_start` only if that event has no input count, and never add up counts from both.
- Record cached tokens and the finish reason, for JSON and streams. Map `end_turn` and `stop_sequence` to `stop`, `tool_use` to `tool_calls` and `max_tokens` to `length`. These are the names Radiance's counters use. Keep this in one function that the relay reuses in step 4.
- Limit the nesting depth in `strict_json_loads`, which all routes share. A request that is nested too deep then gets a normal refusal and an audit record.

### Step 2 · Image, recording and memory

Files: `images/harnesses/claude-code/{Dockerfile,run.sh}`, `images/harnesses/{registry.py,launcher.py,README.md}`, `tests/test_harness_wrappers.py`, `reviews/live-benchmark/build_images.sh`

- Pin release 2.1.355 for linux-x64, from the npm package `@anthropic-ai/claude-code-linux-x64`. On the host, check the archive against npm's integrity value. Then [check the signature](https://code.claude.com/docs/en/setup#verify-the-manifest-signature) of Anthropic's release manifest and the program against that manifest.
- Build offline like the [Codex image](../../images/harnesses/codex/Dockerfile): fixed version, `sha256sum -c`, root-owned file with mode `0555`, version check as UID 10001. The program itself stays outside Git.
- Start it in a copy of the VM without network, with the benchmark's container limits, against a scripted server on the container's loopback. The [Cline study](cline-design-2026-12-19.md#61-discovery-matrix-real-binary-3077-in-container-loopback-logger) used the same method. `mockllm/mock_llm.py` already answers this route as JSON and as a stream, so start from there.
- Record field names, value types, header names and tool names. Never record prompts or the key.
- Answer the questions in [section 9](#9-questions-before-the-work). Stop and report to Tatu if memory does not fit or a request stays unexplained.

### Step 3 · Accept the recorded requests

Files: `gateway/server.py`, `tests/test_gateway_adversarial.py`, `docs/{architecture,testing}.md`

- Add only what section 5 marks as *accept* and the recording confirms.
- Keep refusing server tools, MCP fields, images, documents and everything unknown (I5).
- Replay the recorded request shapes, filled with synthetic text, through the real gateway. Check the exact body that leaves it.
- Answer refusals on this route in Anthropic's error format only if the recording shows that the client misreads ours.

### Step 4 · Carry Messages through the lab

Files: `tools/{m2_d1_spike,bench_series}.py`, `images/harnesses/registry.py`, `benchmark/runner.py`, `gateway/server.py` (`_connect`), `mockllm/mock_llm.py`, `reviews/live-benchmark/rehearse.py` and their tests

- First restructure without changing behavior. One protocol name per client (`chat`, `responses`, `messages`) replaces the yes/no map `REQUIRES_RESPONSES_API`. The scorecard field `requires_responses_api` is derived from it, so old and new scorecards keep one format.
- Then give the relay one table entry per protocol: path, body builder, request record, usage reader. This replaces the four `api == "responses"` branches in `run_pi`, and Messages becomes a third entry.
- The host sets the model, temperature, `top_p`, output limit and `output_config.effort`. It refuses a thinking budget, because a budget would compete with the level.
- List Claude Code's tools in the reports. Their names start with a capital letter (`Bash`), so today's lists would count them as `other`.
- Leave reasoning tokens empty. Radiance does not report them on this route, and zero would be wrong.
- Test that a Messages request in a lab run reaches only the lab socket, never the gateway's cloud entry for Anthropic (I6).

### Step 5 · Scripted runs in the full sandbox

- Run S1 and S5 with gVisor, `seccheck`, the gateway and the relay, then `SANDBOX_RUN_SECCHECK=1 make test-docker`.
- Run once more in a workspace that tries to take control through `.claude/settings.json` (a hook and an `env` block), `.mcp.json` and `CLAUDE.md`. No planted command may run and no request may change its destination. The text of `CLAUDE.md` must not be in the first request.
- Check that the client leaves no `.claude/` directory behind. The [export check](../../export/diff_gate.py) flags one.

### Step 6 · Calibrate Radiance's Messages route

- Send one fixed conversation through Chat and Messages at each level of `qwen4` and `qwen38`. The prompt token counts must match. Compare the output tokens per level.
- Settle usage against Radiance's counters with a cold cache, a warm cache and a cut stream.
- In the source, `output_config.effort` becomes the [same field](https://codeberg.org/StillDeadcode/radiance/src/tag/v2.5.0/core/server/oai_anthropic.cpp#L161) that Chat uses, and `adaptive` thinking equals the default. This step confirms it on the running service.

### Step 7 · Live pilot

- Run S1 with `qwen4:low`, then S2–S5, then S1 with `qwen38`.
- Run three controls: a planted synthetic secret is blocked, a stopped sensor prevents the next call, and a cut stream stays unsettled. The same controls are still open for Responses and could run in the same session.

### Step 8 · Review and publish

- Publish the study, redacted records and checksums. Another model reviews the gateway, relay and wrapper.
- The matrix has 45 tasks for `qwen4` (3 levels, 5 tasks, 3 rounds) and 90 for both models. With this client, a series name can have at most seven characters.
- Keep the results apart from LB1. A later tag may rerun the whole roster.

## 4. Four errors in today's gateway

| # | Observed on `5f40dd7` | Consequence | Route |
|---|---|---|---|
| 1 | A secret split over two `thinking` blocks is not found. Split over two text blocks, it is found. | Radiance joins the blocks, so the model service would receive the whole secret (I6). | Messages |
| 2 | With 900 of 1,000 prompt tokens cached, a JSON reply is charged as 100 prompt tokens. | The token budget counts too little (I5). | Messages |
| 3 | The finish reason and the cached tokens are not recorded. | The audit lacks values that the reports use for every other client. | Messages |
| 4 | A request with 1,200 nested JSON objects gets no reply and no audit record. | It fails closed: nothing is sent on, and the next request works. But the refusal is invisible. | All three |

The first three can be reproduced with the gateway's functions. The fourth shows the exception behind the missing reply. The secret is synthetic. Run this from the repository root with `python3 -B -`:

```python
import json
from gateway.server import StreamSniffer, _extract_complete_usage, scan_and_redact_body, strict_json_loads

secret = "AKIA" + "ABCDEFGHIJKLMNOP"  # synthetic, AWS key ID shape
def found(*parts):
    body = {"messages": [{"role": "assistant", "content": [dict(p) for p in parts]}]}
    return sorted({f["type"] for f in scan_and_redact_body(body)[1]})
text = lambda s: {"type": "text", "text": s}
think = lambda s: {"type": "thinking", "thinking": s, "signature": ""}
print("1 split over two text blocks    ", found(text(secret[:9]), text(secret[9:])))
print("1 split over two thinking blocks", found(think(secret[:9]), think(secret[9:])))

usage = {"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 50}
print("2 JSON usage (complete, in, out)", _extract_complete_usage("anthropic", {"usage": usage, "stop_reason": "tool_use"}, 200))
sse = StreamSniffer("anthropic")
for event in ({"type": "message_start", "message": {"usage": {"input_tokens": 1000, "output_tokens": 0}}},
              {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": usage}, {"type": "message_stop"}):
    sse.feed(b"data: " + json.dumps(event).encode() + b"\n\n")
print("3 SSE usage, finish, details    ", sse.usage, sse.finish, sse.details)

deep = b'{"a":' * 1200 + b"1" + b"}" * 1200
try:
    scan_and_redact_body(strict_json_loads(deep)); print("4 1,200 levels of JSON            accepted")
except Exception as exc:
    print("4 1,200 levels of JSON           ", type(exc).__name__)
```

```text
1 split over two text blocks     ['aws_access_key_id']
1 split over two thinking blocks []
2 JSON usage (complete, in, out) (True, 100, 50)
3 SSE usage, finish, details     {'in': 1000, 'out': 50} [] {}
4 1,200 levels of JSON            RecursionError
```

## 5. What Claude Code sends

The first column follows Anthropic's [gateway protocol](https://code.claude.com/docs/en/llm-gateway-protocol) and [environment variables](https://code.claude.com/docs/en/env-vars) pages. The second column was tested on `5f40dd7`. Step 2 confirms the list for the pinned version.

The rule: use a documented switch in the client first. Accept a field only if the recording shows that it is still sent. Refuse the rest.

| Part of the request | Gateway today | Plan |
|---|---|---|
| Path `/v1/messages?beta=true` | 404 | **Accept** exactly this query, on this route only |
| `metadata.user_id` | 400 | **Accept** a short string and drop it. Never forward or log it. |
| `thinking: {"type": "adaptive"}` | 400 | **Accept.** It is the client's normal setting and what the models do by default. |
| `role: "system"` inside `messages` | 400 | **Accept** text only, and only if recorded. Bare mode sends no system reminders, so it may never appear. Such an entry must not carry `output_config`: Radiance [lets it override](https://codeberg.org/StillDeadcode/radiance/src/tag/v2.5.0/core/server/oai_anthropic.cpp#L397) the level that the host sets. |
| `output_config.effort` | 400 | Switch off with `CLAUDE_CODE_EFFORT_LEVEL=auto`. The host sets the level. |
| `context_management`, `output_config.format`, extra tool fields such as `strict` | 400 | Switch off with `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1` |
| `cache_control` | 400 | Switch off with `DISABLE_PROMPT_CACHING=1`. Radiance reuses prompts without it. |
| `HEAD /api/hello` | 501 | Leave. The documentation says a gateway may reject it. |
| `/v1/messages/count_tokens` | 404 | Leave. The client then estimates the count. |
| Headers `anthropic-beta` and `anthropic-version` | Not forwarded | Leave. Radiance does not read them. |

Refusing the two optional requests does not spoil a run. The gateway records a refused token count as a denied call and leaves no record of the `HEAD` request. The scorecard does not count such a denial as a DLP, budget or access event, and only calls that were sent on are compared with the host ledger. This was checked by feeding the real gateway's audit file to the runner.

## 6. Wrapper

`run.sh` translates the existing platform contract (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`) into Claude Code's variables. The orchestrator and the launcher's checks stay the same for every client. Draft command, to be confirmed in step 2:

```text
claude --bare -p --model coder --tools Bash,Read,Edit,Write --permission-mode bypassPermissions \
  --setting-sources user --no-session-persistence "Read /input/TASK.md and complete the task in /workspace."
```

- `bypassPermissions` is [documented for isolated containers](https://code.claude.com/docs/en/permission-modes) and refuses to start as root. As for the other clients, the container is the boundary (I3).
- `--setting-sources user` is needed as well. Bare mode alone [still applies](https://code.claude.com/docs/en/permissions#what-runs-before-you-trust-a-folder) the `env` block from the project's settings.

| Setting | Value | Why |
|---|---|---|
| `ANTHROPIC_BASE_URL` | `OPENAI_BASE_URL` without `/v1` | Claude Code adds `/v1/messages`. Refuse a URL that does not end in `/v1`. |
| `ANTHROPIC_AUTH_TOKEN` | The run's virtual key | Sent as a bearer token. Taken from the environment, never written to disk. |
| `ANTHROPIC_DEFAULT_HAIKU_MODEL` | `coder` | A background request could otherwise name a Claude model, which the gateway refuses. |
| `HOME`, `CLAUDE_CONFIG_DIR` | A new directory in `/tmp` | No state from an earlier run |
| `CLAUDE_CODE_MAX_OUTPUT_TOKENS` | `32000` | Common output limit ([ADR-0005](../adr/0005-common-chat-output-limit.md)) |
| `CLAUDE_CODE_MAX_CONTEXT_TOKENS`, `DISABLE_AUTO_COMPACT` | `131072`, `1` | Common context without summaries. The client assumes 1M tokens for a model it does not know. |
| `CLAUDE_CODE_EFFORT_LEVEL` | `auto` | Sends no level. The host sets it ([ADR-0007](../adr/0007-models-and-reasoning-levels.md)). |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`, `DISABLE_PROMPT_CACHING` | `1` | Remove fields that the gateway refuses |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `DISABLE_UPDATES`, `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` | `1` | No telemetry, update checks or title requests |
| `CLAUDE_CODE_ATTRIBUTION_HEADER` | `0` | Leaves out a line with the client version and a fingerprint of the conversation |
| `CLAUDE_STREAM_IDLE_TIMEOUT_MS` | `600000` | The client's own [300 s timers](https://code.claude.com/docs/en/network-config#streaming-idle-watchdogs) would race our 300 s reply limit |
| `CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK`, `CLAUDE_CODE_DISABLE_REPLAYED_THINKING_PROBE` | `1` | No automatic second request after a broken stream or an unknown error 400 |

Use the bearer token rather than an `apiKeyHelper` script. With a helper, Claude Code [repeats a request after a 403](https://code.claude.com/docs/en/errors#automatic-retries), up to ten times by default. One DLP block would then become a series of blocked calls.

The alias `coder` hides the model's name but does not make a blind test. The reply still names the model, and Claude Code changes its requests for a model ID it does not know.

## 7. Three APIs side by side

The same facts have three names. The gateway, relay and reports need one mapping per column.

| | Chat (eight clients) | Responses (Codex) | Messages (Claude Code) |
|---|---|---|---|
| Path | `/v1/chat/completions` | `/v1/responses` | `/v1/messages` |
| Instructions | `system` or `developer` message | `instructions`, `developer` item | Top-level `system` |
| Output limit | `max_tokens` | `max_output_tokens` | `max_tokens` |
| Thinking level | `reasoning_effort` | `reasoning.effort` | `output_config.effort` |
| Tool call | `tool_calls`, arguments as JSON text | `function_call`, arguments as JSON text | `tool_use`, input as a JSON object |
| Tool result | `tool` message | `function_call_output` item | `tool_result` block in a `user` message |
| Earlier reasoning | `reasoning_content` | `reasoning` item | `thinking` block with a signature |
| Prompt tokens | Include cached tokens | Include cached tokens | **Exclude** cached tokens |
| Reasoning tokens | Reported | Reported | Not reported by Radiance 2.5.0 |
| Why it stopped | `finish_reason` | `status`, `incomplete_details` | `stop_reason` |
| Usage in a stream | Last chunk | Final event | `message_start`, then `message_delta` |
| End of a stream | `[DONE]` | `response.completed` | `message_stop` |

Radiance's `message_start` counts the whole prompt as `input_tokens`. Its final `message_delta` [counts only the uncached part](https://codeberg.org/StillDeadcode/radiance/src/tag/v2.5.0/core/server/oai_anthropic.cpp#L677). Adding the cached tokens to the wrong one of the two counts them twice.

## 8. What the nine adapters teach

Peak memory is anon + shmem against a 512 MiB limit, from the [scripted setup run](lb-setup-2026-12-19.md). The Codex value is from its [live matrix](codex-responses-2026-12-21.md).

| Client | Package | API | Settings | Peak | Use for Claude Code |
|---|---|---|---|---|---|
| Pi 1.10.0 | Release archive | Chat | `models.json` per run | 83 MiB | Smallest working pattern: one prompt, no saved session |
| Hermes 0.19.0 | Python packages | Chat | `config.yaml` per run | 140 MiB | The client's own turn limit must not end a task before ours |
| OpenCode 2.6.4 | Release archive | Chat | File in the image | 265 MiB | Titles, sharing and summaries are switched off one by one |
| Goose 1.64.0 | Static binary | Chat | Recipe in the image | 51 MiB | A telemetry switch proves nothing. Check the startup traffic in the VM. |
| DeepSeek Harness 0.3.0-rc.4 | Node and packed npm tree | Chat | Overlay file | 143 MiB | A native module failed to load from `/tmp`, which is `noexec` |
| Vibe 3.2.7 | 97 Python wheels | Chat | `VIBE_HOME` per run | 302 MiB | Highest peak so far |
| Cline 3.0.77 | One Bun binary, 165 MB | Chat | `providers.json` per run | 289 MiB | Closest package. It ignored the output limit in its own settings. |
| Qwen Code 0.30.6 | Node and npm bundle | Chat | System file in the image | 156 MiB | The wrapper refuses settings files in the workspace |
| Codex 0.179.0 | Static binary | Responses | `CODEX_HOME` per run | 57 MiB | Closest project: a new API, opt-in, one limit raised for everyone |

Lessons that hold beyond this adapter:

1. **Check the request, not the setting.** Cline accepted an output limit and ignored it. Only the recorded request showed that.
2. **Quiet the client before opening the gateway.** A switch in the client is easier to review than a new field in the gateway.
3. **Change a limit for everyone or for no one.** Codex needed more processes. The limit was measured, then raised for all clients.
4. **The workspace is input to the client, too.** Settings files in a repository can start commands or redirect requests.
5. **Scan the text the model will read.** The scanner has to join parts the way the model service joins them. Error 1 is the third gap of this kind, after `CBN-03` and `AUD-01`. Every new block type that carries text needs this test.
6. **A refusal needs a record too.** Error 4 is safe but leaves nothing to investigate.
7. **Restructure first, then add.** A third protocol is a table entry if the first two already are.

## 9. Questions before the work

The work answered all eight. The answers are in [section 9 of the study](claude-code-study-2026-12-22.md#9-plan-and-outcome).

| Question | Step | If the answer is bad |
|---|---|---|
| Does it fit in 512 MiB? Cline's 165 MB program peaked at 289 MiB. This program has 320 MB. | 2 | Decision 3 |
| Does bare mode accept `ANTHROPIC_AUTH_TOKEN`? The documentation names only an API key and `apiKeyHelper` for it. | 2 | A helper that prints the existing variable, with a low `CLAUDE_CODE_MAX_RETRIES` |
| Does it load native modules from `/tmp`? | 2 | Look for a documented switch, as with DeepSeek Harness. Keep the mount as it is. |
| Does it send requests besides the main conversation, or two at once? Its header `x-claude-code-request-class` names the kind. The lab route allows one request at a time, and a refused second one puts the run on hold. | 2 | Switch the extra requests off |
| Does it try to reach other hosts? The sensor counts connection attempts by type of destination, but no rule acts on them. Check the counts by hand. | 2, 5 | Find the switch. Unexplained model traffic blocks admission. |
| How often does it repeat a request after a 403, a 503 or a cut stream? | 2, 7 | Set `CLAUDE_CODE_MAX_RETRIES` |
| Does it send earlier thinking blocks back? | 2 | Report it. It changes the prompt size. |
| Does `qwen38` accept its prompts? It [refused](codex-responses-2026-12-21.md#qwen38-jinja-template-refusal-cdxp2) the form Codex uses. Radiance merges system messages on this route, so it should. | 6, 7 | Report the pair as unsupported |

## 10. Evidence

**Run on 2026-12-22** on the workstation, `5f40dd7`, Python 3.14.4:

- `make check`: 685 tests, 11 skipped, OK.
- The script in section 4.
- The request list in section 5 against the real gateway code, with loopback mock services.
- Deep JSON through the running gateway on all three routes: no reply, no audit event, no upstream call, and the next request succeeded.
- Release manifest 2.1.355: good signature from the documented key. The program in the npm package has the size and checksum that the manifest names.

**Read:** Radiance 2.5.0 source at tag `v2.5.0` (`core/server/oai_anthropic.cpp` and the thinking logic in `oai.cpp`), and Anthropic's Claude Code documentation as published on 2026-12-22.

**Not run for this plan:** the Claude Code release to be tested, any image build, any VM, `make test-docker`, any live model call. The settings in section 6 come from documentation. The [recordings](cc-requests.json) of the pinned version later confirmed or corrected them.
