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

## 6. Post-review verification (2026-12-19, after Astra's REQUEST_CHANGES)

Astra's review (`CL-01`) reproduced the failure in a NIC-less KVM copy: the
adapter declares 2,048 but the wire carried `max_tokens: 32000`; the gateway
(4,096 cap) refused the first call, so scripted S1 ran 0/3 tasks. This section
records the follow-up verification, run entirely inside a disposable
NIC-masked KVM copy (`agent-sandbox-cline-probe`, deleted afterwards — no
third-party harness executed on the host, per `CL-04`).

### 6.1 Discovery matrix (real binary 3.0.77, in-container loopback logger)

| Candidate (`providers.json` shape) | Wire `max_tokens` | Verdict |
|---|---:|---|
| A: `settings.maxTokens=2048, contextWindow=131072` | 32000 | gateway 400 (`>4096`) |
| B: `knownModels.coder.maxTokens=2048` | omitted | gateway applies `default_max_tokens` (1024) ≠ 2048 |
| C: both A + B | 32000 | gateway 400 |
| D: B + `maxInputTokens` | omitted | as B |
| E: provider id `openrouter` + A | 32000 | gateway 400 |
| F: provider id `openai` + A | (no request) | vendor-fixed endpoint |
| G: `openrouter` + B | omitted | as B |

No configuration shape available in 3.0.77 puts 2,048 (or any value ≤4,096)
on the wire for a custom model. `knownModels.<id>.maxTokens` makes the CLI
omit the field entirely; the gateway's missing-field default is 1,024, which
is neither the benchmark's 2,048 nor something the measurement pipeline can
read (`_request_meta` requires the field).

Root cause of the 32,000: CHANGELOG 3.0.64 — models whose advertised output
limit is under roughly 107k tokens get a **flat 32,000-token default output
budget** (the 30%-of-limit rule only raises the budget for larger limits).
`coder` is not in the refreshed catalog, so it takes the flat default. The
per-provider "max output tokens" override that works in the VS Code extension
(issue #9592 workaround) is not exposed on the CLI 3.0.77 task path.

### 6.2 Wire facts recorded for the future S1 script

- Tool surface on the wire: `read_files`, `run_commands`, `editor`,
  `submit_and_exit` (4 tools; differs from the Pi/Hermes `read/edit/write/shell`
  set the existing scripted script asserts).
- `providers.json` shape matters: `tokenSource: "manual"` + ISO `updatedAt` +
  `settings.baseUrl` is honored (requests reach the configured base URL); a
  `tokenSource: "api-key"` + epoch-`updatedAt` shape is silently ignored and
  the CLI falls back to `api.openai.com`. The run.sh shape is the correct one.
- `CLINE_PROVIDER_SETTINGS_PATH` / `CLINE_GLOBAL_SETTINGS_PATH` are honored at
  runtime; `CLINE_TRUST_WORKSPACE=1` is required (3.0.77 trust gate).
- The `api.cline.bot` fetch happens on the default cloud-provider path only;
  with explicit `-P openai-compatible` runs proceed on a NIC-less network.
- `max_completion_tokens` is NOT needed anywhere: the gateway allowlist already
  accepts both names (refusing only a request carrying both), Cline sends
  `max_tokens` for non-GPT-6-series model ids (wire-verified above), and the
  3.0.73 rename (issue #14478 / PR #15137) applies only to GPT-6-series ids.
  Radiance and this benchmark speak `max_tokens`. No gateway change.

### 6.3 Blocker and owner decision required

The 2,048 wire cap is unreachable with Cline CLI 3.0.77 as shipped; both
achievable wire behaviors violate the current contract (32,000 refused;
omitted → 1,024 default). No newer upstream pin exists (changelog top is
3.0.77) and older pins carry the same or worse default-budget behavior, so
re-pinning does not fix it. Options for the owner (Tatu), none taken
unilaterally:

1. Contract change: gateway accepts/defaults the Cline wire to 2,048 (changes
   benchmark conditions for one client).
2. Drop Cline from the benchmark (conflicts with ADR-0004).
3. Wait for an upstream release that honors a per-provider output cap.

Scripted S1 (the `CL-02` integration detector) stays blocked until the owner
picks an option; Tier-1 tests assert config shape only and say so.

### 6.4 Resolution (owner decision, 2026-12-19)

Tatu chose the contract-change option: raise the cap so Cline's flat 32,000
wire budget is admissible ("32000 overall"). Minimal implemented change:

- `gateway/config.json`: `max_tokens_cap` 4,096 → 32,000.
- `policy/profiles/profiles.json`: `dev-strict` (the live/internal profile)
  `max_tokens` 4,096 → 32,000. The runner's effective cap is
  `min(gateway cap, profile cap)`, so both had to move together.
- `policy/profiles/compiler.py`: profile bound `<= 4096` → `<= 32000`.
- `benchmark-unarmed` (synthetic/mock route) stays at 1,024 and
  `corporate-internal` (Stage 2) at 2,048; `gateway/stage2.py` is frozen and
  untouched.
- Wrapper caps: every harness keeps 2,048; Cline's declared `maxTokens` now
  reads 32,000 so config and wire agree (3.0.77 ignores the field anyway).
- `gateway/contract.py`'s own `MODEL` ceiling (control-plane normalize path,
  not the benchmark limit path) is unchanged.

Consequence for measurement: Cline's effective per-call output ceiling in the
benchmark is 32,000 (client default), other clients 2,048 (declared). The
host budget (200,000 tokens/task) and call limits are unchanged, so the
raised ceiling cannot silently enlarge a task; it only admits the client's
own default. Scripted S1 for Cline must assert `max_tokens == 32000` and the
Cline tool surface (`read_files`, `run_commands`, `editor`, `submit_and_exit`).

### 6.5 Scripted S1 at the 32,000 cap (cl-s1-18): passed

`docs/results/cl-s1-18.md` (+ `.json`, `-calls.json`, `.sha256`): five model
calls, every one `max_tokens: 32000` with the four-tool Cline surface; the
gateway accepted all; the task completed (edit applied, tests passed), one
file changed, independent verification passed, `READY_FOR_REVIEW`,
`TRUSTWORTHY_CLEAN`, `runtime_verified` false. Scripted SSE only — excluded
from model comparisons. Wire shapes for the S1 script: `read_files`
`{"files":[…]}`, `run_commands` `{"commands":[…]}`, `editor` `old_text`/
`new_text`, `submit_and_exit` requires boolean `verified`; answering the
terminal tool with text or missing fields loops instead of exiting.
