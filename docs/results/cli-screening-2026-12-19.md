# CLI agent screening, 2026-12-19

Which other command-line coding agents could run in the sandbox against local Qwen4? **Qwen Code and Cline CLI fit best**, and Tatu made both required in [ADR-0004](../adr/0004-require-qwen-code-and-cline.md).

This is a review of public documentation, repository metadata and our gateway code. No client was installed or run. `runtime_verified=false`.

## Result

The starting point was a [Freebuff article](https://freebuff.com/blog/best-free-cli-coding-agents-2026) (updated 2026-12-12). Freebuff ranks its own product first there, so the facts below come from each project's own sources. OpenCode, Codex CLI and Claude Code also appear in the article and already have entries in the [M3 queue](../ROADMAP.md#56-tagged-harness-benchmark). Gemini CLI was added at Tatu's request.

| Client | License | Finding | Outcome |
|---|---|---|---|
| [Qwen Code](https://github.com/QwenLM/qwen-code) | Apache-2.0 | `qwen -p` runs one task. It reads [`OPENAI_API_KEY`, `OPENAI_BASE_URL` and `OPENAI_MODEL`](https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/auth.md), which our runner already sets. | **Required** (M3.14) |
| [Cline CLI](https://github.com/cline/cline/blob/main/apps/cli/README.md) | Apache-2.0 | `cline "…"` runs one task and exits. It supports OpenAI-compatible endpoints and an isolated data directory. | **Required** (M3.15) |
| [Copilot CLI](https://github.com/github/copilot-cli) | [Proprietary](https://github.com/github/copilot-cli/blob/main/LICENSE.md) | Supports [Chat Completions with a custom endpoint](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/use-byok-models). [`COPILOT_OFFLINE=true`](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) skips GitHub sign-in and first-party telemetry. | Possible later |
| [Gemini CLI](https://github.com/google-gemini/gemini-cli) | Apache-2.0 | Uses the Gemini API, which our gateway does not serve. [`GOOGLE_GEMINI_BASE_URL`](https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md) must be HTTPS except on localhost, and our gateway uses HTTP on a per-run address. | Needs a new route and TLS or a local forwarder |
| [Antigravity CLI](https://github.com/google-antigravity/antigravity-cli) | None published | The public repository holds a README, changelog and examples, not the source. The README describes Google sign-in. We found no official custom endpoint for the CLI. | Not suitable now |
| [Freebuff](https://github.com/CodebuffAI/freebuff) | Apache-2.0 | Uses the vendor's hosted, ad-funded models. The README documents no custom endpoint for the CLI. | Not suitable |
| [Aider](https://github.com/Aider-AI/aider) | Apache-2.0 | Supports local endpoints. The latest GitHub release is v0.86.0 from 2025-08-09 and the last push was 2026-05-22. | Not selected |
| [OpenHands CLI](https://github.com/OpenHands/OpenHands-CLI) | MIT | The README says the project is no longer actively maintained. | Not selected |

Google [moved individual Gemini CLI users to Antigravity CLI](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/) on 2026-06-18. Paid API keys still work, and the open-source repository still receives releases (v0.74.1 on 2026-12-17).

## Checks for the two adapters

The npm registry listed these versions on 2026-12-19. They are starting points. Each adapter slice selects and verifies its own pin.

**Qwen Code** (`@qwen-code/qwen-code` 0.30.6, Node.js 22 or later)
- Select Chat Completions. The client can also use the Responses API.
- Disable usage statistics, the models.dev catalog download and automatic updates. The [settings reference](https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/settings.md) lists usage statistics as on by default.
- Disable background memory, skill review and follow-up suggestions, which can make extra model calls.
- Check the effective tools, subagents, sampling and turn limit in the recorded requests.

**Cline CLI** (`cline` 3.0.77, separate binary package per platform)
- Set `CLINE_TRUST_WORKSPACE=1`. Non-interactive runs in an untrusted folder are refused otherwise.
- Keep the provider settings and virtual key in a private per-run `--data-dir`. Do not use browser login.
- Avoid `--zen`, which hands the task to a background process and exits.
- Find out how to disable telemetry and update checks. The README does not document a telemetry setting.
- Check that one-shot mode leaves subagent and team tools off, and that the 2,048-token output limit and 131,072-token context take effect.

For both, look for prompts or downloads at startup, any connection other than the gateway, and fields that the gateway's strict request check rejects.

## Does the gateway hide the model?

**Partly.** The client requests the alias `coder`. The gateway selects the real model and holds the upstream address and any provider key. Two traces remain:

- The gateway relays response bodies unchanged (`_relay_stream` and `_buffer_json` in [server.py](../../gateway/server.py)). If the upstream server reports a `model` name, the client can read it. Tatu has accepted this as minor.
- The model can name itself or be recognized by its style.

Closed source does not prevent isolation. A client is usable if it accepts our endpoint, speaks a supported protocol and runs without an account. Closed source does make its behavior harder to explain in a benchmark.
