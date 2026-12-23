# Grok Build (formerly Cursor CLI): feasibility study and plan

**Date:** 2026-12-23 · **Author:** Claude Opus 5.6 (Claude Code) · **Branch:** `feat/adapter-cursor` · **Base:** `e735204` (`v1.3.0`)
**Status:** Approved by Tatu on 2026-12-23 ([ADR-0011](../adr/0011-grok-build-and-shared-limits.md)). Sections 1 to 6 describe the study before the build. `runtime_verified=false`, `release_gate_opened=false`.

Can Cursor's command-line agent run on its own in AI Box, with our gateway as its only model service?

## 1. Result

**Yes, over the Chat route that eight clients already use.** Grok Build `2.0.25` solved S1–S5 in the complete stack: VM without a network device, gVisor with the sensor, evidence barrier, gateway, host relay, verifier and export check. All seven runs with the limits of section 4 were `TRUSTWORTHY_CLEAN` and `READY_FOR_REVIEW`, with no alert and no lost sensor event. **The model's replies were scripted.** No real model has driven this client yet.

- The gateway's code stays as it is. There is no new protocol, no login and no vendor service.
- Two limits shared by all clients have to rise: processes from 64 to 96, and calls in flight on the relay route from 1 to 2.
- A series with this client needs 1024 MiB of memory for every client. At 512 MiB the kernel ended it in 5 of 5 runs.

## 2. Which program

Cursor was [renamed Grok Build](https://forum.cursor.com/raw/179623) on 2026-11-30. Since 2.0 its terminal client contains [Cursor's agent harness](https://docs.grok.com/build/whats-new).

| Program | Fits? | Why |
|---|---|---|
| **Grok Build CLI `2.0.25`** (stable) | **Yes** | Its [settings](https://docs.grok.com/build/settings/reference) support an own model endpoint. With one configured, Cursor's harness runs locally |
| [`xai-org/grok-build`](https://github.com/xai-org/grok-build) on GitHub | No | Source of the 1.x client. Cursor's harness is not in it |
| Cursor CLI `cursor-agent`, 2026.12.15 | No | Without a Cursor login it stops at once: "Authentication required". Its `--endpoint` option names Cursor's own API, not a model service |
| Version `3.35` on the download page | No | That is the desktop app |

The release is one Linux x64 file of 340 MB, SHA-256 `beab55874d800d0c12946f349f2508e83c64cf4773c03f377611dafcf30e6f6f`, equal to the published value. It is not open source.

## 3. Contract

Recorded with a scripted service on loopback. Repeated runs sent identical requests.

| | Grok Build `2.0.25` over Chat |
|---|---|
| Start | `grok -p PROMPT -m coder --always-approve` |
| Model service | `$HOME/.grok/config.toml`: `base_url`, `env_key = "OPENAI_API_KEY"`, `api_backend = "chat_completions"` |
| Requests | `GET /v1/models`, then streamed `POST /v1/chat/completions` with `Authorization: Bearer` |
| Body | `messages` with plain text, function `tools`, `tool_choice: "auto"`, `max_tokens: 32000`, `stream_options.include_usage` |
| First request | 62,597 bytes with the pins of section 5, 81,233 without |
| Tools | 18 with the pins, among them `Shell`, `Read`, `StrReplace` and `Write` |
| Extra call | One small request per session, 1,164 bytes, asks for a title. It leaves together with the first real call. No documented setting stops it |
| Virtual key | Only in the environment. None of the 462 files that the client leaves in `/tmp` contains it |
| Summaries | Automatic at 85 % of the context. `auto_compact_threshold_percent = 100` turns them off. Tested up to 95 % |

The gateway refuses this client's Responses and Messages requests: input items without `type`, and the field `cache_control`. Chat needs neither.

## 4. What it needs

| | Measured | Limit today | Needed |
|---|---|---|---|
| Processes and threads | 79–80 at the peak, 66 with `UV_THREADPOOL_SIZE=1`. 64 fails, 80 fails without that setting | 64 | **96** |
| Calls in flight | 2 at the start | 1 on the relay route | **2** |
| Memory | 391–511 MiB in use, up to 670 MiB with file cache | 512 MiB, an option | **1024 MiB** |
| gVisor's host tasks | 59–64 | 256 | Enough |
| `/tmp` | 14.5 MiB | 64 MiB, `noexec` | Enough, see below |

- **Correction, 2026-12-23: 64 does not fail, it is slow.** The client's shell tool starts a helper program. At 64 the helper cannot start, and the tool waits for it: S1 was solved in 3 of 3 runs, but took 48 s instead of 6. The decision for 96 stands.
- **Processes.** A burst of 200 forks at 96 reached 221 of 256 host tasks, and the container lived on. At 128 it reached 256 and the sandbox died. 96 is therefore close to the ceiling. This burst had 1024 MiB. [ADR-0011](../adr/0011-grok-build-and-shared-limits.md) says what happens at 512.
- **Calls in flight.** With a limit of 1 the gateway refuses one of the first two calls. The client repeats it after 2 s and solves the task, but the refusal raises `AS-021`, and the result goes on hold. The relay handles calls one after another under both limits.
- **Unpacking.** At its first start the client unpacks 385 MB and runs programs from there. The image does this at build time, offline, in 46 s. All 617 files match the vendor's checksum list. The client compares file times to the nanosecond, and image layers keep whole seconds. The image therefore sets whole seconds in the files and in the client's own list of times, a text file. The program itself is not changed.

## 5. Quiet and closed

By the vendor's documentation, root-owned pins in `/etc/grok/requirements.toml` outrank flags, environment, user settings and the workspace. The draft's pins turn off hosted models, updates, telemetry, uploads, cloud agents, indexing, web access, subagents, memory, and the settings of other clients.

| Check | Result |
|---|---|
| Contact with the vendor | None. No proxy request and no DNS lookup, with or without the pins. The sensor saw two network connections in each run, both to the gateway |
| Was that check able to fail? | Yes. With an invented vendor key and no endpoint, the unpinned client looked up `api.x.ai` 42 times |
| Pins without an endpoint | The client refuses to start: "hosted inference is turned off" |
| Repository with 26 planted files (hooks, MCP servers, rules, settings) | Nothing ran, and no planted text reached the model, with or without the pins |
| Was that check able to fail? | Yes. With `--trust`, 11 traps fired |

The wrapper must never pass `--trust`. The export gate does not hold `.grok/` yet, so step 1 adds it.

This matters more than usual. In July 2026 the older client was found to [upload whole folders](https://simonwillison.net/2026/Jul/15/grok-build/) to the vendor's storage. The vendor turned that off. A box without a network device does not depend on such promises.

## 6. When something fails

| Event | What the client does |
|---|---|
| `403` | Stops at once, exit 1 |
| Token budget spent (`429`) | One repeat, then exit 1 with the reason |
| `503` that does not end | By default it was still repeating the call after 7 minutes and 21 attempts. **With `max_retries = 3` it gives up** after 67–76 s and 12 attempts, exit 1. The documented deadline of 300 s did nothing, and neither did one of 20 s in the user file, the environment or the pins |
| Reply cut off | Carries out tool calls that arrived complete, repeats the request, exit 1 after 40 s |
| Too little memory | The kernel ends it. The series reports `memory limit` |

## 7. Decisions

| Question | Decision |
|---|---|
| Add the client as `grok-build`, pinned to `2.0.25`, over Chat? | Yes |
| Processes from 64 to 96, for every client? | Yes. Results from before are then not directly comparable, as after the change for Codex |
| Calls in flight on the relay route from 1 to 2, for every client? | Yes. 2 is the gateway's own default. The budget is reserved for each call before it leaves |
| 1024 MiB for every client in a series with this one? | Yes, through the existing option. The default stays at 512 MiB |
| Accept the changed list of file times in the image? | Yes, named in the ADR. The alternative is an executable `/tmp` of more than 385 MB, which weakens the box |
| May we publish results? | **Open, Tatu decides.** xAI's [consumer terms](https://x.ai/legal/terms-of-service) of 2026-10-27 say nothing about benchmarks or about publishing results. They ask for permission to use the brand, and they send developers and businesses to the Enterprise Terms, which we have not read yet |

**Rules of use.** Only documented settings, the shipped guide and requests to our own endpoint were used. Nothing was decompiled. [Cursor's terms](https://cursor.com/terms-of-service) of 2026-09-03 forbid reverse engineering and probing the service. They allow published benchmarks only with everything others need to repeat them.

## 8. Plan

Two points were missing in the first version of this plan. Both follow from the second call in flight.

- **A call that waits.** The relay sends the model one call at a time, so the second call waits in the VM. It was cleared before it began to wait. If the run is stopped in the meantime, it must not reach the model.
- **Patience.** A reply may take 300 s, and with thinking some do. The title call goes first and thinks too, so the main call can wait that long before it gets its first byte. A client that gives up earlier would end the session.

| Step | Files | Done when |
|---|---|---|
| 1. Two shared limits | `orchestrator/docker_driver.py`, guest side of `tools/m2_d1_spike.py` | A fork burst at 96 leaves the sandbox alive. A call that waits is not sent after a stop |
| 2. Wrapper | `images/harnesses/grok-build/`, registry, launcher, list of relay clients, tool names, `.grok/` in `export/diff_gate.py` | The image builds offline from the pinned file, and the static checks pass |
| 3. Recorder | `reviews/grok-build/` | One command repeats the claims of sections 3, 5 and 6 and the patience check. Each protection has a run in which it is missing |
| 4. Rehearsal | `reviews/live-benchmark/` | S1–S5 are clean. Another client gives the same result as before |
| 5. Controls in the complete stack | `reviews/grok-build/`, `reviews/claude-code/capacity.py` | A secret, a dead sensor, a cut reply, a hostile repository and two sessions at once: each was triggered and held |
| 6. Live pilot | `tools/bench_series.py run --pilot --memory-mib 1024` | S1 first, then S1–S5 with both models at every thinking level, 30 tasks. Every call is settled, and no sensor event is lost |
| 7. Study and handoff | `docs/` | An attack review by a model from another family. Tatu merges |

## 9. What this study does not show

- How well a real model works with this client's tools and its long first prompt, and whether the title call empties the model's prompt cache.
- The controls of step 5, and how long the client waits.
- Anything about other versions. The vendor releases often, so each new version needs a new recording.
- An independent review. None has taken place, and `make test-docker` was not run.

## 10. For the next client

1. **Test with the limits of the real run.** The first gateway test allowed two calls in flight, the runner allows one. Only the rehearsal of the complete stack showed the hold.
2. **A documented setting can do nothing.** The retry deadline and the setting for the title's model had no effect. Provoke the event, count the requests, and wait long enough: a first test of 45 s hid that `max_retries` does work.
