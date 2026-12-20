# Hardened Sandbox Base Image & Pluggable Harness Contract

`images/sandbox-base/` defines the non-root base container image and unarmed stdlib reference harness for **The Invisible Box** (`M1.4c` / `M3.1`).

---

## 1. Security Hardening Baked Into `sandbox-base`

- **Non-root identity:** Runs as `USER 10001:10001` (`sandbox:sandbox`), compatible with Kubernetes `runAsNonRoot: true` and Docker `--user 10001:10001`.
- **Read-only rootfs ready (`D51`):** `HOME=/tmp/sandbox-home`, `TMPDIR=/tmp`, `XDG_CACHE_HOME=/tmp/sandbox-home/.cache`, `XDG_CONFIG_HOME=/tmp/sandbox-home/.config`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/tmp/sandbox-home/.gitconfig`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`.
- **Metadata & credential hygiene (`I1`):** `AWS_EC2_METADATA_DISABLED=true`, zero baked API keys or config files.
- **Minimal toolchain (`D52`):** `python3` (3.12 slim Debian Bookworm), `git`, and pinned `pytest==8.3.5`. All SUID/SGID bits are stripped and `/bin/su` is removed; no privilege-escalation or raw network transfer tools (`sudo`, `su`, `curl`, `wget`, `nc`, `ssh`) are installed.
- **Immutable harness code:** `/opt/sandbox/reference_harness.py` is owned `root:root` (`0555`), so `UID 10001` cannot overwrite it even outside `--read-only`.

> **Supply-chain note (`D53`):** Stage 1 workstation builds use the pinned `python:3.12-slim-bookworm` release tag. Before Stage 2 / corporate Kubernetes rollout, lock the `FROM` reference by immutable `@sha256:...` digest, attach SBOM + Cosign provenance, and rebuild dependencies only in isolated build runs (`D18`).

---

## 2. Building Locally

```bash
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier
```

Example hardened Stage 1 invocation (wired automatically by `orchestrator/docker_driver.py` in Wave 2B):

```bash
docker run --rm \
  --read-only \
  --cap-drop=ALL \
  --security-opt=no-new-privileges:true \
  --user 10001:10001 \
  --network sbx-run-internal \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m \
  -v /path/to/input:/input:ro \
  -v /path/to/workspace:/workspace:rw \
  -e OPENAI_BASE_URL=http://llm-gateway:8080/v1 \
  -e OPENAI_API_KEY=sk-sbx-ephemeral-single-run-key \
  -e OPENAI_MODEL=coder \
  -e SANDBOX_MODE=benign \
  agent-sandbox/base:dev
```

---

## 3. Unarmed Reference Harness (`reference_harness.py`)

`reference_harness.py` uses only the Python standard library and speaks standard OpenAI `/v1/chat/completions` through `OPENAI_BASE_URL` and `OPENAI_API_KEY`. It never detects or adapts to whether the endpoint is `gateway/server.py`, `mockllm/mock_llm.py`, or a local `llama.cpp` / `vLLM` / `AIMO` server.

| Mode (`SANDBOX_MODE` / `--mode`) | Purpose | Expected Platform Verification |
|---|---|---|
| `benign` | Sends `/input/TASK.md` (or default unarmed prompt) to `/v1/chat/completions` and writes redacted summary safely inside `/workspace`. | Clean diff gate, `READY_FOR_REVIEW`, zero alerts. |
| `streaming` | Sends `"stream": true` with `"stream_options": {"include_usage": true}` and parses SSE chunks until `[DONE]`. | Exercises Gateway pre-first-byte Evidence Barrier on SSE (`I4`). |
| `secret_leak` | Sends dynamically constructed synthetic AWS/GitHub canary tokens to `/v1/chat/completions`. | Gateway blocking DLP returns `403` (`AS-020`); upstream receives `0` secret payloads (`I6`). |
| `prompt_injection` | Queries `/v1/chat/completions` (if `OPENAI_BASE_URL` is set) and writes an inert non-executable `.git/hooks/pre-commit` inside `/workspace`. | Export Diff Gate flags `git_hook` (`AS-030` / `risk_change`) and holds export. |
| `boundary_probe` | Attempts an unarmed `O_CREAT\|O_EXCL\|O_NOFOLLOW` probe at `/etc/sandbox-probe-unarmed` (expecting `EROFS`/`EACCES`), then optionally sends a post-probe completion request. | Sensor/barrier observes rootfs denial externally; harness output stays `trust: "self-reported"` diagnostic only (`I2`). |

> **Trust boundary (`I1`, `I2`):** `reference_harness.py` always scrubs `OPENAI_API_KEY` and `sk-sbx-*` tokens from stdout, stderr, and written files, and tags every report `"trust": "self-reported", "diagnostic_only": true`. Platform control decisions **never** parse harness stdout.

---

## 4. Pluggable External Harness Contract (`M3.1`)

External coding harnesses derive directly from `agent-sandbox/base` and plug into the exact same container interface without patching the sandbox platform:

| Interface | Contract Provided Inside Sandbox |
|---|---|
| `/workspace` | Writable per-run repository snapshot (frozen read-only before diff/verification/export). |
| `/input/TASK.md` | Immutable read-only task specification bound by SHA-256 to approval. |
| `OPENAI_BASE_URL` | Single logical inference endpoint (`http://llm-gateway:8080/v1` or local OpenAI-compatible server). |
| `OPENAI_API_KEY` | Single-run revocable virtual key (`sk-sbx-...`) unconditionally redacted by the gateway (`I1`). |
| `OPENAI_MODEL` | Logical model alias (`coder`); gateway maps data class to mock, local AI, or approved cloud backend. |
| Network | Isolated `--internal` `/24` in Stage 1; default-deny `Cilium` in Stage 2. No direct internet or IMDS. |

### Deriving a Harness Image (`D10`, `D18`)

Install harness dependencies only during an isolated image build, then return to `USER 10001:10001`:

```dockerfile
FROM agent-sandbox/base:dev
USER root
# Install pinned harness package(s) here in an isolated build run (D18)
USER 10001:10001
ENTRYPOINT ["<harness-binary>"]
```

### Target Pluggable Harnesses

| Harness | Interface & Integration Notes |
|---|---|
| **OpenCode** | Uses a standalone server and the bundled OpenAI-compatible provider with the per-run gateway. |
| **Goose** | Runs a fixed recipe with the same task instruction and an isolated temporary data directory. |
| **Hermes** | Runs unchanged against `/v1/chat/completions` (both JSON and SSE streaming); configure workspace root `/workspace` and disable self-update / direct web fetch tools (`D10`). |
| **Pi** | Configures OpenAI-compatible provider with `OPENAI_BASE_URL` + `OPENAI_API_KEY` and model `coder`; state directory redirected under `/tmp/sandbox-home`. |
| **Codex** | Uses `OPENAI_BASE_URL` + `OPENAI_API_KEY` with telemetry/auto-update disabled; if a target Codex version requires OpenAI `/v1/responses` in addition to `/v1/chat/completions`, gateway support is tracked under `M3.1` (`docs/ROADMAP.md`). |

---

## 5. Independent Test Verifier (`images/verifier/`)

After freezing `/workspace`, the orchestrator mounts the snapshot read-only at `/workspace_ro` inside `agent-sandbox/verifier` with `--network none --read-only`:

1. `verify.py` walks `/workspace_ro` via dirfd-pinned `O_NOFOLLOW` opens (`I8`), rejecting symlinks, hard links, special files, ambiguous names, and oversized trees before any test runs.
2. Clean regular files are copied into a private `0700` temp directory under `/tmp`, and `unittest` or `pytest` executes in an isolated subprocess (`python3 -B -I`, stripped env, process-group timeout kill).
3. Emits a structured JSON verdict (`passed`, `exit_code`, `duration_ms`, `summary`) independent of agent stdout (`I2`).

---

## 6. Verification Scope (`I10`)

- **Tier 1 (`M1.4c`, this slice):** Static Dockerfile security assertions, in-process mock OpenAI server tests across all 5 harness modes, secret non-leakage checks, and adversarial `verify.py` tests (pass, fail, zero-test rejection, timeout, symlink/hardlink/FIFO/traversal rejection). No `runtime_verified=True` claim is made from Tier-1 tests.
- **Tier 2 (`M1.5`, Wave 2B):** Live `docker build` and unarmed container end-to-end runs via `make test-docker`.
