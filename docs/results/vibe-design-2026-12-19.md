# Mistral Vibe protocol study & adapter design (M3.18)

**Date:** 2026-12-19 · **Author:** Qwen4-35B-A3B (VSCode / Cline) · **Branch:** `feat/mistral-vibe`
**Status:** adapter ready, Tier-1 only. `runtime_verified=false`, `release_gate_opened=false`. No Docker build, scripted S1 or live pilot has run; those need the preparation VM and a GPU reservation (owner).

Owner grant (Tatu, 2026-12-19): study Mistral Vibe, learn the protocol and contract, design the adapter for the Invisible Box.

## 1. Claim verification — existing Chat clients share one REST surface

**Confirmed.** The platform contract (`images/harnesses/README.md` §1) gives every wrapper only `OPENAI_BASE_URL`, a `sk-sbx-*` virtual key and `OPENAI_MODEL=coder`. Evidence per client:

| Client | Mechanism | Wire protocol |
|---|---|---|
| Pi 1.10.0 | `run.sh` writes `models.json`: `api: "openai-completions"`, `baseUrl` = gateway | OpenAI Chat Completions |
| Hermes 0.19.0 | `run.sh` writes `config.yaml`: `provider: "custom"`, `base_url` = gateway (Hermes ignores `OPENAI_BASE_URL`) | OpenAI-compatible Chat Completions |
| OpenCode 2.6.4 | `opencode.json`: `@opencode/ai/providers/openai-compatible`, `baseURL: {env:OPENAI_BASE_URL}` | OpenAI-compatible Chat Completions |
| Goose 1.64.0 | `--provider openai --model coder` | OpenAI Chat Completions |

The gateway serves `/v1/chat/completions` (`rebuild_openai`), `/v1/messages` (Anthropic) and `/v1/models`; only Codex needs `/v1/responses` (`requires_responses_api=true`). The nuance is config plumbing, not protocol: each CLI is pointed at the same endpoint differently.

## 2. Mistral Vibe protocol & contract (studied 2026-12-19)

Sources: `github.com/mistralai/mistral-vibe` `docs/programmatic-mode.md`, docs.mistral.ai (`offline-models`, `configuration-reference`), and the installed `mistral-vibe==3.2.7` package (keys/flags verified in source).

- **Artifact:** PyPI `mistral-vibe` 3.2.7, Apache-2.0, requires CPython ≥3.12 (GIL build). Base image is `python:3.12-slim-bookworm` ✓.
- **Entry point:** one-shot `vibe --prompt "…"` (headless programmatic mode). `vibe run-server` (experimental JSON-RPC 2.0 stdio: `initialize`, `run/start`, `run/stop`, `ping`, `run/ended`) and `--agent-socket` (experimental external sandbox) exist but do not fit one-container-one-task; plain `vibe -p` mirrors the Pi/Hermes/Goose pattern.
- **Exit codes/outcomes:** `0 finished`; `1 usage_error|config_error`; `2 infrastructure_failure`; `3 turn_limit|token_limit|price_limit|deadline|terminated|length|refusal`; `4 aborted` (agent-socket only).
- **Local provider (documented offline mode):** `config.toml` `[[providers]]` (`name`, `api_base`, `api_style = "openai"`, `backend = "generic"`, `api_key_env_var`) + `[[models]]` (`name`, `provider`, `alias`, `max_context_length`) + `active_model`. With `enable_telemetry = false` and `enable_update_checks = false`, "the CLI does not contact mistral.ai or any other external service". Server must report usage in streaming (`stream_options.include_usage`).
- **Config precedence:** flags > `VIBE_<KEY>` env > project `.vibe/` (trusted folders only — the workspace is untrusted, so project hooks/plugins/prompts never load) > user config via `VIBE_HOME` (per-run tmpdir). `api_key_env_var` indirection keeps the key off disk.
- **Limits/flags used:** `--auto-approve` (no TTY), `--max-turns 24` (Hermes parity, under the 32-call relay limit), `--time-limit 570` (inside the 600 s host alarm), `--enabled-tools` (programmatic mode then disables everything else), `agent_max_output_tokens = 2048` (per-completion cap), `output_limit_retries = 0` (a cut-off answer surfaces as outcome `length` instead of silent retries).
- **Built-in tools (3.2.7 source):** `bash`, `read_file`, `write_file`, `edit`, plus `grep`, `glob`, `web_search` (excluded). The adapter enables exactly `bash`, `read_file`, `write_file`, `edit` — parity with OpenCode (read/edit/write/shell) and Goose (shell/edit/write/tree); `bash` covers listing/searching. Expect `tools=4` on the wire.
- **Version output:** `vibe --version` prints exactly `vibe 3.2.7` (verified on the host).

## 3. Gateway compatibility (verified in `gateway/server.py`)

The OpenAI allowlist covers `model`, `messages`, `tools`, `tool_choice`, `max_tokens`/`max_completion_tokens`, `temperature`, `top_p`, `stream`, `stream_options.include_usage`, `stop`, `seed`, penalties, `parallel_tool_calls`, `response_format`, `n`, `user`, `reasoning_effort` (only `minimal|low|medium|high`), `store=false`; assistant messages accept `tool_calls`, `reasoning_content`, `refusal`. L4 sampling pinning (`temperature=0`, `top_p=1`, recorded per call) applies unchanged.

**Residual risks → S1 checks:** an unexpected field (e.g. `prompt_cache_key`) → 400 refusal; a `reasoning_effort` outside the four accepted values → refusal; startup/background traffic; actual tool count. None observed yet — no live run has happened.

## 4. Adapter design (implemented on this branch)

- `images/harnesses/vibe/Dockerfile` — offline wheelhouse: staged `mistral-vibe-wheels.tar.gz`, SHA-256 + pin checked, `pip install --no-index --find-links … "mistral-vibe==${VIBE_VERSION}" --no-cache-dir`, build-time `vibe --version` check, registry ENV telemetry switches, non-root `USER 10001:10001`.
- `images/harnesses/vibe/run.sh` — per-run `VIBE_HOME` tmpdir, generated `config.toml` (provider `sandbox` → gateway URL, key via `api_key_env_var`, alias `coder`, context 12,288, output cap 2,048, telemetry/update checks off), then the shared hardened launcher.
- `registry.py` / `launcher.py` — `vibe` id, binary, task args, `requires_responses_api=False`; `benchmark/runner.py` picks it up automatically. `tools/m2_d1_spike.py` `RELAY_HARNESSES` += `vibe` (host Qwen4 relay: `python3 -B tools/m2_d1_spike.py pi --harness vibe --vm "$VM" --run-id "$id"`).
- Tests — wrapper lint/pin/digest test, runner command-shape test, relay routing loop += `vibe`.
- **Wheelhouse provenance:** 97 wheels, 129 MB, SHA-256 `6295f5e8ff00bd86294c892984b3fc02f397a0b838b53af409b2117a9c2bd225`, resolved with `pip download --only-binary=:all: --python-version 3.12` for the image's CPython 3.12; archive kept outside the checkout per D18/D53.

## 5. Verification executed (this branch)

- `make check`: **609 tests, OK (10 skipped), ~5.6 s** (baseline was 607; +2 new vibe tests).
- Unmocked host smoke of the pinned artifact: `pip install mistral-vibe==3.2.7` into a throwaway venv; `vibe --version` → `vibe 3.2.7`; `vibe --help` shows `--prompt`, `--auto-approve`, `--max-turns`, `--time-limit`, `--enabled-tools`, `--output`, `--thinking`.
- Unmocked config smoke: ran the `run.sh` heredoc generator with a fake gateway URL; output parses with `tomllib` and yields `active_model=coder`, `api_base=http://…/v1`, `api_key_env_var=OPENAI_API_KEY`, `alias=coder`, `max_context_length=12288`, `agent_max_output_tokens=2048`, `output_limit_retries=0`.
- **Not run:** `docker build` of `harness-vibe`, scripted S1 (cf. `results/oc-s1-04.md`, `results/g-s1-05.md`), live S1–S4 on Qwen4. These require the preparation VM and a GPU reservation (owner-owned).

## 6. Pilot checklist (before S1–S4 admission)

1. Build the image in the preparation VM from the staged wheelhouse; verify digest + `vibe 3.2.7` in a NIC-less run copy under gVisor.
2. Scripted S1 (mock model): confirm four tools on the wire, `max_tokens=2048` sent, `stream_options.include_usage` accepted, no 400 refusals, no background connections.
3. Live S1 on Qwen4 via the relay: reconciled gateway/host/provider counters, recorded effective sampling and `cache_state`, peak memory/processes, export decision.
4. Only then S1–S4 and inclusion in the `benchmark-v1.x` roster decision (M3.12/M3.13, owner).

**Open items for the owner:** wheelhouse rebuild policy when Vibe releases change (digest is pinned in the Dockerfile and Tier-1 test); whether `output_limit_retries = 0` stays for measurement parity; roster placement for `benchmark-v1.0.0`.