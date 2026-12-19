# Mistral Vibe protocol study & adapter design (M3.18)

**Date:** 2026-12-19 · **Author:** Qwen4-35B-A3B (VSCode / Cline) · **Branch:** `feat/mistral-vibe`
**Status:** adapter ready; reviewer-run scripted S1 passed (5/5 calls, READY_FOR_REVIEW). `runtime_verified=false`, `release_gate_opened=false`. Docker image build, live S1 and S2–S4 have not run; those need the preparation VM and a GPU reservation (owner).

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
- **Limits/flags used:** `--auto-approve` (no TTY), `--max-turns 1000` and no `--time-limit`, so only the host's limits stop a task (24 turns and 570 s until the [large-context check](ctx-131072-2026-12-19.md)), `--enabled-tools` (programmatic mode then disables everything else), `agent_max_output_tokens = 2048` (per-completion cap), `output_limit_retries = 0` (a cut-off answer surfaces as outcome `length` instead of silent retries).
- **Built-in tools (3.2.7 source + scripted S1 measurement):** the source lists `bash`, `read_file`, `write_file`, `edit`, plus `grep`, `glob`, `web_search`; the scripted S1 measured **eight** tools on the wire because `--enabled-tools` does not remove Vibe's subagent and background-process tools, and the agent prompt tells the model to delegate "when in doubt", adding model calls. The adapter enables `bash`, `read_file`, `write_file`, `edit` via flags and sets `enable_subagents = false`, `enable_background_processes = false` and `strict_config = true` in config → expect `tools=7`. Owner may keep Vibe defaults instead (drop the two config lines, expect 8 tools).
- **Context:** the adapter declares 131,072 tokens like every Chat client (owner decision 2026-12-19). Vibe 3.2.7 exits 1 (config error, before any request) below 13,334 (`completion_profile/bounds.py`).
- **Automatic summary:** Vibe cannot turn it off. At 131,072 it would start at 71,072 tokens by default and no later than 107,072 (window minus 24,000; a higher value is capped with a warning). The adapter sets 107,072 and `compaction_max_output_tokens = 2048`, because a summary request without a cap gets the gateway default of 1,024. The other Chat clients make no summary request, so compare prompts above 107,072 tokens with care.
- **Version output:** `vibe --version` prints exactly `vibe 3.2.7` (verified on the host).

## 3. Gateway compatibility (verified in `gateway/server.py`)

The OpenAI allowlist covers `model`, `messages`, `tools`, `tool_choice`, `max_tokens`/`max_completion_tokens`, `temperature`, `top_p`, `stream`, `stream_options.include_usage`, `stop`, `seed`, penalties, `parallel_tool_calls`, `response_format`, `n`, `user`, `reasoning_effort` (only `minimal|low|medium|high`), `store=false`; assistant messages accept `tool_calls`, `reasoning_content`, `refusal`. L4 sampling pinning (`temperature=0`, `top_p=1`, recorded per call) applies unchanged.

The scripted S1 exercised the replay path: Vibe sends each earlier tool call back with its stream-delta `index`. `rebuild_openai` now accepts `index` only as a non-negative integer and never forwards it (`tests/test_gateway_server.py`).

**Residual risks → live S1 checks:** startup/background traffic; actual tool count (7 expected); a `reasoning_effort` outside the four accepted values → refusal. The unexpected-field risk is reduced, but the allowlist stays strict.

## 4. Adapter design (implemented on this branch)

- `images/harnesses/vibe/Dockerfile` — offline wheelhouse: staged `mistral-vibe-wheels.tar.gz`, SHA-256 + pin checked, `pip install --no-index --find-links … "mistral-vibe==${VIBE_VERSION}" --no-cache-dir`, build-time `vibe --version` check, registry ENV telemetry switches, non-root `USER 10001:10001`.
- `images/harnesses/vibe/run.sh` — per-run `VIBE_HOME` tmpdir, generated `config.toml` (provider `sandbox` → gateway URL, key via `api_key_env_var`, alias `coder`, context 131,072, summary from 107,072, output cap 2,048, telemetry/update checks off), then the shared hardened launcher.
- `registry.py` / `launcher.py` — `vibe` id, binary, task args, `requires_responses_api=False`; `benchmark/runner.py` picks it up automatically. `tools/m2_d1_spike.py` `RELAY_HARNESSES` += `vibe` (host Qwen4 relay: `python3 -B tools/m2_d1_spike.py pi --harness vibe --vm "$VM" --run-id "$id"`).
- Tests — wrapper lint/pin/digest test, runner command-shape test, relay routing loop += `vibe`.
- `gateway/server.py` — `rebuild_openai` accepts the replayed tool-call `index` (non-negative integer) and drops it before forwarding.
- **Wheelhouse provenance:** 97 wheels, 129 MB, SHA-256 `8a6d449520651c1719827c6ba73ef3c2577587e4cd943480ce981cbabf191321`, resolved with `pip download --only-binary=:all: --python-version 3.12` for the image's CPython 3.12 and packed with a deterministic tar command (`--sort=name`, fixed `--mtime`, `--owner/--group=0`, `gzip -n`) so the digest is reproducible from a fresh download (the reviewer reproduced it independently, and the builder re-verified it); archive kept outside the checkout per D18/D53.

## 5. Verification executed (this branch)

- `make check`: **610 tests, OK (10 skipped)** (607 baseline; +2 vibe tests from the adapter commit, +1 gateway replay test from the review fix).
- Reviewer-run scripted S1 with this branch plus the review fixes: real CLI under gVisor against the gateway and verifier, model replies scripted; 5/5 calls, READY_FOR_REVIEW, peak 314 MiB of the 512 MiB limit, all four intended tools worked (including reading `/input/TASK.md`), key never on disk, workspace `AGENTS.md`/`.vibe/` ignored, no outside connections, no extra model calls.
- Deterministic wheelhouse re-verified: fresh `pip download` + the documented tar command reproduced `8a6d4495…` (fetch-only; no harness executed on the host).
- Unmocked host smoke of the pinned artifact (pre-review; later flagged against SECURITY.md §3 — host residue removed): `pip install mistral-vibe==3.2.7` into a throwaway venv; `vibe --version` → `vibe 3.2.7`; `vibe --help` shows `--prompt`, `--auto-approve`, `--max-turns`, `--time-limit`, `--enabled-tools`, `--output`, `--thinking`.
- Unmocked config smoke: ran the `run.sh` heredoc generator with a fake gateway URL; output parses with `tomllib` and yields `active_model=coder`, `api_base=http://…/v1`, `api_key_env_var=OPENAI_API_KEY`, `alias=coder`, `max_context_length=131072`, `auto_compact_threshold=107072`, `agent_max_output_tokens=2048`, `output_limit_retries=0`, `strict_config=true`. The Tier-1 test now runs this real generator instead of string-matching the template.
- **Not run:** `docker build` of `harness-vibe` (reviewer built the pre-fix archive; re-verify with the deterministic one), live S1–S4 on Qwen4. These require the preparation VM and a GPU reservation (owner-owned).

## 6. Pilot checklist (before S1–S4 admission)

1. Build the image in the preparation VM from the staged deterministic wheelhouse; verify digest + `vibe 3.2.7` in a NIC-less run copy under gVisor.
2. ~~Scripted S1 (mock model)~~ **done** (reviewer, 2026-12-19): four intended tools on the wire, replayed `index` accepted and dropped, `stream_options.include_usage` accepted, no 400 refusals, no background connections; seven tools with subagents/background off.
3. Live S1 on Qwen4 via the relay: reconciled gateway/host/provider counters, recorded effective sampling and `cache_state`, peak memory/processes (314 MiB scripted peak to watch), export decision.
4. Only then S1–S4 and inclusion in the `benchmark-v1.x` roster decision (M3.12/M3.13, owner).

**Open items for the owner:** tools default vs. seven (drop the two config lines and expect 8 tools if defaults are preferred); wheelhouse rebuild policy when Vibe releases change (digest is pinned in the Dockerfile and Tier-1 test); whether `output_limit_retries = 0` stays for measurement parity; roster placement for `benchmark-v1.0.0`; merge order vs. `feat/deepseek-harness` (8 conflicting files; second merge rebases).