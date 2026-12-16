# Security Policy & Trust Boundaries

This document defines the security model, trust boundaries, operational safe-use limits, and honest verification status of **AI Agent Sandbox ("The Invisible Box")**.

---

## 1. Trust Model

- **Trusted Control Plane:** Host/VM OS kernel, this reviewed repository, local operator, `orchestrator/`, `gateway/`, `observe/`, `enforcer/`, `export/`, `policy/`, and the networkless `images/verifier/` container.
- **Untrusted Subject:** Any input repository content or prompt inside `/input` or `/workspace`, third-party AI coding harnesses (`Pi`, `Hermes`, `AIMO`, `Codex`), LLM outputs, and agent `stdout`/`stderr` (always treated as `trust: "self-reported"` diagnostic text only).

Security decisions are made **exclusively from external platform observations** — never from harness self-reports or unverified workspace files.

---

## 2. Ten Non-Negotiable Security Invariants (`I1`–`I10`)

| ID | Invariant | Enforcing Component(s) |
|---|---|---|
| **I1** | **Zero real provider keys inside the sandbox** — Stage 1 issues per-run revocable virtual keys (`sk-sbx-...`) unconditionally redacted by the gateway; frozen Stage 2 uses a UID-isolated JWT sidecar. | `gateway/server.py`, `images/harnesses/launcher.py` |
| **I2** | **Untrusted output never drives security decisions** — harness `stdout` is diagnostic only (`trust: "self-reported"`). | `orchestrator/docker_driver.py`, `images/verifier/verify.py` |
| **I3** | **External pre-key isolation attestation** — mounts (including strict `:ro` destination allowlist & `/proc/*` masks), `CapEff=0`, `NoNewPrivs=1`, `Seccomp=2`, UID/GID `10001`, and IPv4/IPv6 routes are verified externally before execution. | `orchestrator/attest.py`, `orchestrator/docker_driver.py` |
| **I4** | **Causal Evidence Barrier (pre-first-byte)** — both JSON and SSE streaming responses wait for Collector clearance (`/barrier`) before Byte 1; sensor outage fails closed (`503`). | `gateway/server.py`, `observe/collector.py` |
| **I5** | **Strict input & budget validation** — allowlist JSON rebuild rejects unknown fields, duplicate keys, bad `max_tokens`, oversized payloads, and server-side fetch/MCP tools; atomic token reservations in SQLite WAL. | `gateway/server.py`, `gateway/store.py`, `gateway/contract.py` |
| **I6** | **Blocking DLP & zero silent failover** — concatenated multi-part secret scanning blocks (`403`) by default; unavailable local AI backend fails closed instead of routing to cloud. | `gateway/server.py`, `gateway/config.json` |
| **I7** | **3-schema separation & least-privilege enforcer** — `sandbox.audit.v1`, `sandbox.decision.v1`, and `sandbox.action_receipt.v1` stay separate (`D56`); Collector and SIEM hold zero kill rights (`D44`). | `contracts/*.schema.json`, `observe/`, `enforcer/enforcer.py` |
| **I8** | **Safe untrusted filesystem handling** — stop writers and freeze `/workspace` before reading; use `dirfd`-pinned `O_NOFOLLOW` opens; reject symlinks, hard links, special files, and ambiguous paths. | `export/packager.py`, `export/diff_gate.py`, `images/verifier/verify.py` |
| **I9** | **Crash-safe fail-closed state** — storage/queue errors never mask `STOP_AND_QUARANTINE`; idempotent crash recovery on enforcer receipts; `AS-100` requires `>=3` distinct high-severity rule families within 120 s (`D25`). | `observe/collector.py`, `observe/wal.py`, `enforcer/enforcer.py` |
| **I10** | **Honest verification claims** — never set `runtime_verified=True` or open release gates from mocked Tier-1 tests alone. | All runners, scorecards, and docs |

---

## 3. Safe Execution Boundaries (What Is Permitted Where)

| Environment | Allowed Workloads | Required Guardrails & Known Limits |
|---|---|---|
| **Tier 1 · Local Host (`make check`)** | Unprivileged unit, contract, and traceability tests | Runs pure Python in temporary directories (`<5 s`). No root, no Docker, no network mutation. |
| **Tier 2 · Host Rootful Docker (`make test-docker`)** | **Unarmed synthetic probes only** (`reference` harness, mock or `127.0.0.1`-bound local model) | Set `DOCKER_HOST=unix:///var/run/docker.sock` (rootless Docker is unsupported in PoC v1). Rootful `docker` group is root-equivalent, and Docker `--internal` does **not** block host services bound to `0.0.0.0` on the bridge gateway — **never bind a host LLM to `0.0.0.0`**, and **never run untrusted repos or third-party harnesses directly on the host**. |
| **Tier 3 · LAN-Isolated Incus KVM VM (`tools/incus_lab.sh`)** | **Required boundary for untrusted repos, real third-party harnesses (`Pi`/`Hermes`), and `runsc` experiments** | `tools/incus_lab.sh` enforces Incus `agent-sandbox-offline` / `online` ACLs blocking RFC1918 home LAN, link-local, and host gateway addresses. Transfer code into the VM **only via `git archive`** — never bind-mount host directories, `.git` credentials, or SSH keys. Always re-lock `offline` before running harnesses. |
| **Stage 2 · Corporate Kubernetes (`k8s/`, `gateway/stage2.py`)** | **NOT READY (`FROZEN / STATIC-ONLY`)** | Never deploy to a live cluster until PoC v1 completes `>=10` real live VM runs and passes all 8 Stage-2 promotion veto gates ([docs/fi/TIETOTURVA-YHTEENVETO.md](docs/fi/TIETOTURVA-YHTEENVETO.md) §5). |

> **Worktree trust boundary:** Local Git worktrees (`tools/wt.py`) share `.git` and your OS UID. They are strictly for **trusted coding agents developing this repository** — never point an untrusted target agent at a Git worktree.

---

## 4. Honest Verification Status (`I10`)

- **Verified:** Tier-1 contracts/modules (552 tests), Tier-2 live Docker E2E (6/6), and Tier-3 dark Incus KVM VM network ACLs (7/7 PASS) + `S1`–`S4` reference rehearsal ([docs/results/vm-rehearsal-2026-12-15.md](docs/results/vm-rehearsal-2026-12-15.md)).
- **Not Yet Verified (`runtime_verified=False`):** Real kernel syscall sensor (`runsc` `seccheck` in `M2`), real third-party coding harness + local model live VM runs (`P1`), and Stage 2 Kubernetes/Cilium/OTel (`M4`).
- **Known Open `P1` Hardening Items:** Tracked transparently in [docs/ROADMAP.md](docs/ROADMAP.md) §5.2 (`P1.1`–`P1.5`) — gateway audit ring cursor, verifier baseline-test mounting, explicit rootless refusal & `127.0.0.1` LLM check, pre-dispatch barrier & expanded `diff_gate` rules, and live harness runner wiring.

---

## 5. Legacy Phase-0 Lab & Offline Artifact Warnings

- **Local bubblewrap canary (`make lab`):** Shares the host Linux kernel and network namespace and exercises a fixed synthetic C probe (`lab/probe.c`) without root. Never attach real repositories, credentials, or external agents to `make lab`.
- **Legacy `HostGate` / `TrustedReceiver` (`observe/receiver.py`):** Requires a private, trusted-supervisor-owned state directory; `HostGate.open_state` supports v2 state only and never accepts untrusted or concurrent writers.
- **Historical `lab/vm0/` & rejected external VM-0 bundle:** Repository `lab/vm0/` is an offline wire/canary test module only. Never run scripts from any pre-W02 external VM-0 archive on your host or guest (see [docs/archive/phase0/integration.md](docs/archive/phase0/integration.md)).

---

## 6. Reporting Security Issues

Report suspected vulnerabilities privately to the repository owner with:
1. Exact Git commit SHA.
2. Minimal, harmless reproducer (`<=150 LOC` where applicable).
3. Redacted observation showing the violated invariant (`I1`–`I10`).

Never include real API keys, corporate credentials, raw private prompts, or personal host paths in reports or commits.
