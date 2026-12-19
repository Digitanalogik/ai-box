# ADR-0005 — Use 32,000 output tokens per call for all eight Chat clients

- **Date** 2026-12-19
- **Status** Accepted by Tatu. Implementation and verification tracked in [M3.19](../ROADMAP.md#56-tagged-harness-benchmark).

## Why

The [eight clients](0004-require-qwen-code-and-cline.md) use the same local Qwen4 model. Different output limits can change truncation, reasoning and the number of tool calls needed to finish a task.
Cline CLI 3.0.77 ignored the 2,048 setting and requested 32,000. Raising the gateway and `dev-strict` ceilings in `228256a` admitted [five scripted calls](../results/cl-s1-18.md). Other wrappers still requested less. This interim difference ends before the tagged comparison.

## Decision

Use exactly **32,000** (decimal `32000`) as the requested and effective output ceiling per Chat Completions call, including reasoning. Apply it to all eight clients, including the Pi and Hermes controls. Actual output can be shorter.
Keep the declared context at 131,072, temperature 0 and top_p 1. Standard tasks retain 200,000 total tokens, 32 calls and 600 seconds. Keep the existing rules for separately sized larger tasks.
Keep strict validation, the 1,024 missing-field default, synthetic and Stage 2 profiles, and isolation unchanged. Do not silently clamp or fill in a benchmark value for a client. No field rename is needed.

## Implementation map

Paths are relative to `images/harnesses/`. Recheck them on the integrated revision.

| Client | File | Setting to verify at 32,000 |
|---|---|---|
| Pi | `pi/run.sh` | `models[].maxTokens` |
| Hermes | `hermes/run.sh` | `max_tokens` |
| OpenCode | `opencode/opencode.json` | `models.coder.limit.output` |
| DeepSeek Harness | `deepseek/sandbox.cordis.yml` | `models[].maxTokens` |
| Goose | `goose/Dockerfile` | `GOOSE_MAX_TOKENS` |
| Mistral Vibe | `vibe/run.sh` | `agent_max_output_tokens` and `compaction_max_output_tokens` |
| Qwen Code | `qwen-code/settings.json` (M3.14) | `samplingParams.max_tokens` for `coder` |
| Cline CLI | `cline/run.sh` | Keep `settings.maxTokens` at 32,000. Verify the CLI default on the wire. |

## Consequences

The host reserves the full output allowance before dispatch. Compared with 2,048, each call needs 29,952 more tokens available up front. Complete calls settle against actual usage.
Check long responses and context pressure under the [pilot procedure](../testing.md#common-chat-output-limit). Report any incompatible client or limit to Tatu before changing controls. Preserve earlier studies as evidence of their original settings.
