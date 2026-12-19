# Cline CLI protocol study & adapter design (M3.15)

**Date:** 2026-12-19 · **Author:** Qwen4-35B-A3B (VSCode / Cline) · **Branch:** `feat/cline-cli`
**Status:** adapter ready; Tier 1 `make check` green (626 tests, 11 skipped). `runtime_verified=false`, `release_gate_opened=false`. Docker image build, scripted S1, live S1 and S2–S4 have not run; those need the preparation VM and a GPU reservation (owner).

Follow-up to [ADR-0004](../adr/0004-require-qwen-code-and-cline.md) (Tatu requires Cline CLI in the benchmark) and the [screening study](cli-screening-2026-12-19.md#checks-for-the-two-adapters). Facts below were extracted from the published artifact and its CLI reference, then verified by running the binary on the host with an isolated HOME.

## 1. Artifact and pin

- npm `cline@3.0.77` is a wrapper; the platform binaries ship as separate packages. `@cline/cli-linux-x64@3.0.77` contains `package/bin/cline`, a self-contained Bun-compiled ELF (165 MB, dynamically linked against glibc); no Node or Bun is needed at build or run time.
- Staged tarball `cline-linux-x64-3.0.77.tar.gz` (55,538,417 bytes), SHA-256 `6f9f6e3f7aae2b1a68a1fdfddcfa59c1326931e9ca8dfd80e8ef0cc7a60e43f2`. The download matches the registry's sha512 integrity and sha1 shasum exactly (recomputed 2026-12-19).
- `cline --version` → `3.0.77`, rc 0, no writes to HOME.

## 2. Protocol and configuration (verified in the 3.0.77 binary)

- Provider id `openai-compatible` maps to `@ai-sdk/openai-compatible` (Chat Completions) — the same REST surface as the other Chat clients. `requires_responses_api=false`.
- `cline auth -p openai-compatible -k <key> -m coder -b <url>` is the non-interactive quick setup (no TTY needed). It writes `providers.json` as `{version, lastUsedProvider, modes, providers.<id>.{settings:{provider, apiKey, model, baseUrl}, updatedAt, tokenSource}`.
- The provider settings schema accepts `maxTokens`/`contextWindow` (positive integers) at the `settings` level — the adapter pins 2,048 / 131,072 like every other Chat client.
- `CLINE_PROVIDER_SETTINGS_PATH` and `CLINE_GLOBAL_SETTINGS_PATH` override the settings file paths (verified in the binary); the adapter uses both, so the virtual key lives only in a per-run `mktemp -d` directory and never touches the image or a shared home.
- Telemetry: `DO_NOT_TRACK` / `CLINE_TELEMETRY_DISABLED` (any non-"0"/"false" value) or `telemetryOptOut` in the global settings. Global settings also carry `autoUpdateEnabled` (default true → adapter sets false) and `compactionStrategy` (default "agentic" → adapter sets "off", matching the `--compaction off` flag).
- Workspace trust: without `CLINE_TRUST_WORKSPACE=1` the CLI refuses an untrusted folder (observed: `cline config` errored with the trust message; `CLINE_TRUST_WORKSPACE=1` resolved it). The image sets it.
- `CLINE_LOG_ENABLED=0` disables runtime file logging.
- The hand-written adapter `providers.json` (auth shape + caps) parses cleanly: `cline config --json` with `CLINE_PROVIDER_SETTINGS_PATH` pointed at it exited 0.

## 3. One-shot run shape

- `cline "<task>"` runs a headless task and exits; yolo by default (no approval channel in headless mode, same posture as DeepSeek/Vibe). `-t` stays 0 (no client timeout); there is no turn-limit flag, so the host call limit and timeout are the only stoppers.
- Registry task args: `-P openai-compatible -m coder --compaction off <DEFAULT_TASK_PROMPT>`.
- Avoid `-z/--zen` (hub) and `--worktree`.

## 4. Open checks (scripted S1 / NIC-less VM)

- Cline still contacts its servers for feature flags (`api.cline.bot`, persisted cache with fallback). Prove the NIC-less run clean; no known env switch disables it.
- Record the one-shot tool surface on the wire. `cline config --json` lists the full catalog (`read_files`, `editor`, `run_commands`, `search_codebase`, `fetch_web_content`, `ask_question`, `skills`, `spawn_agent`, `teams`, `ux_verifier`); the one-shot selection may differ. Check that sub-agent/team tools stay off and record any `other` proposals.
- Verify the 2,048 cap and the 131,072 context declaration are effective (effective sampling per the protocol); check context reuse and background calls.
- Hub daemon: confirm one-shot mode does not spawn it (`ensureHub` exists in the binary; `--zen` is not passed).

## 5. Verification executed (this branch)

- Tier 1 `make check`: 626 tests, 11 skipped, green. New: `test_cline_uses_per_run_provider_settings_and_caps` (runs the real generator in-process), `test_cline_uses_openai_compatible_provider_and_standard_task`; the context/compaction parity test now covers Cline.
- Unmocked smoke (≤50 LOC, host): `resolve_harness("cline")` command tuple; generator output (caps, settings, normalized base URL, key field); launcher fail-closed (`invalid_binary` diagnostic, rc 3, no key echo). All passed.
- Not run: Docker image build, scripted S1, live S1, NIC-less traffic check.
