# Pluggable Harness Wrappers (M3.1)

`images/harnesses/` packages the standardized container wrappers for the four
target harnesses — **AIMO-Orchestrator**, **Hermes**, **Pi**, **Codex** — plus
the fail-closed launch-spec registry (`registry.py`) and the shared hardened
launcher (`launcher.py`) used as the container entrypoint chain.

Every wrapper derives `FROM agent-sandbox/base:dev`, ends as non-root
`USER 10001:10001`, and stays read-only-rootfs compatible (`HOME=/tmp/sandbox-home`,
`TMPDIR=/tmp`, work strictly under `/workspace`). The hardened environment
(`AWS_EC2_METADATA_DISABLED=true`, git, pytest, stripped SUID bits, no
privilege-escalation or raw transfer tools) is inherited from the base image;
wrappers only add their pinned harness package and telemetry-disabling env.

---

## 1. Wrapper Contract

| Harness | Image | Binary | `requires_responses_api` |
|---|---|---|---|
| `aimo` | `agent-sandbox/harness-aimo:dev` | `/usr/local/bin/aimo-orchestrator` | `false` |
| `hermes` | `agent-sandbox/harness-hermes:dev` | `/usr/local/bin/hermes` | `false` |
| `pi` | `agent-sandbox/harness-pi:dev` | `/usr/local/bin/pi` | `false` |
| `codex` | `agent-sandbox/harness-codex:dev` | `/usr/local/bin/codex` | `true` |

The only inference interface a wrapper ever sees is the standard platform
contract: `OPENAI_BASE_URL` (single logical endpoint), `OPENAI_API_KEY`
(single-run revocable platform virtual key, unconditionally redacted by the
gateway, `I1`), and `OPENAI_MODEL=coder` (logical alias only). Wrapper-declared
env disables telemetry, auto-update, and direct web-fetch tools (`D10`):
`DO_NOT_TRACK=1`, `<HARNESS>_TELEMETRY_DISABLED=1`,
`<HARNESS>_AUTO_UPDATE_DISABLED=1`, `SANDBOX_DISABLE_WEB_FETCH=1`.

`registry.py` is the single source of truth: `get(harness_id)` / `all_specs()`
return deep-copied deterministic launch specs (image, entrypoint, env,
`requires_responses_api`, `runtime_verified=False` per `I10`), and
`build_runtime_env(...)` validates the runtime env fail-closed (`I5`):
http/https base URL without credentials/query/fragment, platform virtual key
shape, and the exact `coder` model alias. Harness ids double as fixed
directory names, so ids with traversal or control characters are rejected
up front (`I8`).

## 2. Launcher & Trust Boundary (`I1`, `I2`)

`run.sh` (per harness) execs the shared `launcher.py`, which validates env,
binary (absolute, unlinked regular file, executable) and workspace
(`I5`, `I8`), then `execve`s the harness. On any preflight failure it emits a
JSON diagnostic tagged `"trust": "self-reported"`, `"diagnostic_only": true`,
schema `sandbox.harness_wrapper.v1`, scrubbed of the runtime key and any
`sk-sbx-*` token (`I1`). On success it emits nothing and the harness owns
stdout/stderr — harness output is untrusted diagnostic material (`I2`);
platform decisions never parse it, and the gateway redaction is what bounds
key leakage on the wire.

## 3. Building (isolated build run, `D18` / `D53`)

```bash
docker build -t agent-sandbox/harness-aimo:dev \
    --build-arg AIMO_VERSION=<reviewed-pin> \
    -f images/harnesses/aimo/Dockerfile images/harnesses
```

Each Dockerfile fails closed when its `<HARNESS>_VERSION` build arg is
missing, and installs the harness pinned (`==`) from the reviewed package
name declared for that harness. Package names and pins are confirmed against
the reviewed harness sources during the Tier-2 live build (Wave 2B,
`make test-docker`); Stage 2 additionally locks the base `FROM` by immutable
`@sha256` digest (`D53`). The Codex wrapper installs Node.js + npm from the
pinned Bookworm archive and `@openai/codex` with `--ignore-scripts`; its
Node/Codex version compatibility is verified at Tier-2 build time.

## 4. Verification Scope (`I10`)

Tier-1 (`tests/test_harness_wrappers.py`) is static: Dockerfile/launcher
security linting, registry validation, redaction, and in-process launcher
preflight runs. No `docker build`, container runtime, or real model is
involved, so every spec keeps `runtime_verified=False` and no release gate is
opened from Tier-1 evidence.
