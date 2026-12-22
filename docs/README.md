# Documentation Routing Map (AI Agents & Humans)

> **AI Agent Rule (`AGENTS.md` §4 #6):** Read **only** the `ACTIVE` files required for your assigned slice. Skip `docs/fi/` and `FROZEN` unless Tatu explicitly instructs otherwise.

---

## 1. `ACTIVE` — Current Engineering Source of Truth (`PoC v1`)

| File | Audience | Purpose |
|---|---|---|
| **[ROADMAP.md](ROADMAP.md)** | Agents & Lead | **Sole active work tracker.** [§5.6](ROADMAP.md#56-tagged-harness-benchmark) sets M3 priorities, paths and live gates. Sections 3 and 5.6 feed `make backlog`. |
| **[architecture.md](architecture.md)** | Agents & Humans | Core 6-subsystem blueprint, pre-key `/proc` attestation, Evidence Barrier, 3-schema audit pipeline (`D56`), and typed `HOLD` recovery. |
| **[testing.md](testing.md)** | Agents & Operator | 3-Tier safe testing strategy (`make check`, `make test-docker`, `tools/incus_lab.sh`), `P0.1` LAN/host ACL verification, and D1 results and instructions for Pi with VM-local Qwen3 or host Qwen4. |
| **[harness-benchmark.md](harness-benchmark.md)** | Agents & Humans | [Tagged comparison protocol](harness-benchmark.md#tagged-comparison), pluggable harness contract, unarmed `S1`–`S4` fixtures, Independent Verifier, CLI usage, and Trust & Cost Scorecard. |
| **[Pi, Qwen4 and seccheck](results/p21-study.md)** | Agents & Operator | P2.1 live study, four passing S1–S4 suites, control failures and retries, [measured activity](results/p21-q4-suite-04.html) and [checksums](results/p21-evidence.sha256). |
| **[Supervised live round](results/live-round-2026-12-18.md)** | Agents & Operator | NIC-less run VM: 9/9 tasks, per-call provider calibration, inside-out probe, gVisor attestation latency, live failure handling and owner decisions `L1`–`L6`. Follow-up: usage settled against provider counters, live DLP, stream cut and incusd authentication. [Checksums](results/lr-evidence.sha256), [follow-up checksums](results/lr2-evidence.sha256). |
| **[L4 live confirmation](results/l4-live-2026-12-18.md)** | Agents & Operator | Pinned sampling, the four new call fields and `cache_state` on 60 live calls (host and guest agree, usage settled), greedy-decoding repeatability and notes for the harness comparison. [Checksums](results/l4-evidence.sha256). |
| **[Harness comparison](results/harness-compare-2026-12-18.md)** | Agents & Operator | Pi and Hermes, three S1–S4 suites each under fixed model, sampling, runtime and limits: 12/12 each, identical outputs, tokens, cache reuse and where the time goes. Hermes image provenance and wrapper findings. [Checksums](results/hc-evidence.sha256). |
| **[LB1 results](https://github.com/Digitanalogik/ai-box-results)** | Everyone | First tagged benchmark: eight clients, two models, 720 runs. [Interactive report](https://git.viest.in/lb1-v1/), tables, original records and checksums in a separate repository. |
| **[Codex CLI and `/v1/responses` study](results/codex-responses-2026-12-21.md)** | Agents & Operator | Codex 0.179.0 over `/v1/responses` (`7e9e2e3`/`e8f1ebb`): split-part DLP fix (`AUD-01`), `runsc` `nproc=64 / pids=256` measurement (`AUD-02`), scripted S1+S5 (`apply_patch`), full 3-round 45-task live `qwen4` matrix (`low`/`high`/`xhigh` × S1–S5, 45/45, 339/339 settled), `qwen38` Jinja template HTTP 400 finding, `qwen4` Responses calibration and [checksums](results/cdx-evidence.sha256). |
| **[Claude Code in AI Box: study and post-mortem](results/claude-code-study-2026-12-22.md)** | Everyone | Claude Code 2.1.355 over `/v1/messages`: the full matrix of 180 live tasks, bare and normal mode explained, installation from npm, architecture before and after, memory and processes, a forecast for ten instances, failure controls, post-mortem and lessons. [Checksums](results/cc-evidence.sha256). |
| **[Claude Code and `/v1/messages` design study](results/claude-code-design-2026-12-22.md)** | Agents & Lead | The plan from before the work, since carried out: eight steps for M3.8 and M3.9, four reproducible gateway errors, the client's requests and settings, a comparison of the three APIs and lessons from the nine adapters. It describes the code before the change. |
| **[S5 repeat and two-model smoke test](results/lb-smoke-2026-12-19.md)** | Agents & Operator | Eight clients on S5 after the AS-050 fix, what `qwen4` and `qwen38` accept, and S1 with both models at three thinking levels (48/48). |
| **[Live pilot](results/lb-pilot-2026-12-19.md)** | Agents & Operator | All eight clients on live Qwen4, S1 and S5 once each: tokens, time, limits and the false AS-050 alarm (LB-01). Not part of the measured series. |
| **[Live benchmark setup](results/lb-setup-2026-12-19.md)** | Agents & Operator | Cache-reset probe on Radiance, rehearsal of all eight clients on S1–S5 without a model, frozen inputs and what the live pilot must still show. [Checksums](results/lb-evidence.sha256). |
| **[Large-context check](results/ctx-131072-2026-12-19.md)** | Agents & Operator | What ends a larger task early in the box: token budget, call rate, client turn caps, summaries and memory, measured with all six Chat wrappers in the offline VM without a model. Settings for larger tasks. [Checksums](results/ctx-131072-2026-12-19.sha256). |
| **[Vibe protocol study](results/vibe-design-2026-12-19.md)** | Agents & Lead | Mistral Vibe adapter design (M3.18): verified Chat Completions claim for the existing clients, offline wheelhouse pin 3.2.7, gateway compatibility analysis and pilot checklist. Design study from before the live runs. |
| **[Qwen Code scripted S1](results/qc-s1-07.md)** | Agents & Operator | Qwen Code 0.30.6, verified edit and overwrite replies, [checksums](results/qc-s1-07.sha256) and [initial memory failure](results/qc-s1-06.md). Scripted run from before the live pilot. |
| **[CLI agent screening](results/cli-screening-2026-12-19.md)** | Agents & Operator | Documentation review of further clients, with checks for the Qwen Code and Cline CLI adapters, reasons for leaving others out and what the gateway hides about the model. No client was run. |
| **[P2.6 build-vs-adopt review](results/p26-build-vs-adopt-2026-12-18.md)** | Agents & Lead | What this repository builds per layer, with measured cost and live evidence, against E2B, agent-sandbox, LiteLLM, Docker Sandboxes and sandbox-runtime. Recommendation and revisit triggers, corrected after Astra's review. Decided in [ADR-0002](adr/0002-adopt-nothing-new-lock-stack.md). |
| **[Pi research report](results/pi-study-2026-12-16.md)** | Agents & Operator | Step 4 conclusions, limitations, review provenance and [evidence checksums](results/pi-evidence-2026-12-16.sha256). |
| **[Pi run log](results/pi-live-2026-12-16.md)** | Agents & Operator | VM setup, verifier rebuild and [first](results/pi-suite-01.html) and [repeat](results/pi-suite-02.html) Pi + Qwen3 suites. S1–S3 passed twice. S4 stayed on hold. |
| **[results/vm-rehearsal-2026-12-15.md](results/vm-rehearsal-2026-12-15.md)** | Agents & Lead | First live dark Incus KVM VM rehearsal log (`P0.1` 7/7 ACL PASS, `make test-docker` 6/6, `S1`–`S4` reference scorecard, observed live findings). |
| **[ADR-0009](adr/0009-configurable-memory-limit.md)** | All contributors | The client's memory limit becomes a setting with one default for all clients, recorded in the plan and in every attempt. |
| **[ADR-0008](adr/0008-claude-code-messages-route.md)** | All contributors | Owner decision to run Claude Code over the Messages route as an opt-in benchmark subject, reported separately. Carried out. |
| **[ADR-0007](adr/0007-models-and-reasoning-levels.md)** | All contributors | Two models at every thinking level as a list, set by the host. 300 s per reply and one wide set of task limits. |
| **[ADR-0006](adr/0006-cold-cache-series.md)** | All contributors | Empty the prompt cache before every benchmark task by swapping the model. Three rounds, common limits for S1–S5. |
| **[ADR-0005](adr/0005-common-chat-output-limit.md)** | All contributors | Common 32,000-token output limit for all eight Chat clients, with wrapper paths and settings for M3.19. |
| **[ADR-0004](adr/0004-require-qwen-code-and-cline.md)** | All contributors | Owner decision to require Qwen Code and Cline CLI in the first tagged benchmark. The planned roster has eight Chat clients. |
| **[ADR-0003](adr/0003-reopen-stage1-benchmark.md)** | All contributors | Owner decision to reopen Stage 1 for the tagged benchmark. OpenCode and DeepSeek Harness are the first new clients. |
| **[adr/0002-adopt-nothing-new-lock-stack.md](adr/0002-adopt-nothing-new-lock-stack.md)** | Agents & Lead | Owner decision on `P2.6`: adopt nothing new, lock the stack and close PoC v1 as completed research and development. ADR-0003 supersedes the freeze and archive plan. |
| **[adr/0001-runtime-d1-decision.md](adr/0001-runtime-d1-decision.md)** | Agents & Lead | Binding empirical `D1` decision: **GO `gVisor (runsc) + seccheck`** inside the LAN-isolated Incus KVM VM (`1.75×` p50 overhead, `0` drops over 22,578 frames). |
| **[results/d1-gvisor-spike-2026-12-16.md](results/d1-gvisor-spike-2026-12-16.md)** | Agents & Operator | Full `M2.1`–`M2.3` live gVisor/`seccheck` benchmark log, exact versions/SHAs, and operational lessons learned. |
| **[results/attest-latency-2026-12-17.md](results/attest-latency-2026-12-17.md)** | Agents & Lead | Measured pre-key attestation latency on real held containers behind the `I3` "about 1 ms" claim (p50 ~0.92 ms, p95 1.0–1.2 ms): scope, command, raw output, honest limits. Not a release gate. |

---

## 2. `REFERENCE` — Team Playbook, Visuals & Flagship Audits

| File | Purpose |
|---|---|
| **[TEAM.md](TEAM.md)** | 4-model multi-agent operating model (`tools/wt.py`, cross-model review, Reality-Reset guardrails). |
| **[audit/README.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit/README.md)** | Summary index for the 2026-12-15 cold external audits ([EXTERNAL-AUDIT-FABLE.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit/EXTERNAL-AUDIT-FABLE.md), [EXTERNAL-AUDIT-CARBON.md](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit/EXTERNAL-AUDIT-CARBON.md)) that produced `P0`–`P3`. |
| **[images/PROMPTS.md](images/PROMPTS.md)** | Inventory and master regeneration prompts for the diagrams under `docs/images/`. |

---

## 3. `FI` — Finnish Operator & Executive Guides (`docs/fi/`) *(Humans only; AI code agents skip)*

See **[fi/README.md](fi/README.md)**:
- **[fi/ESITTELY.md](fi/ESITTELY.md)** — Executive & architectural overview.
- **[fi/AI-BOX-Projektiesittely.pdf](fi/AI-BOX-Projektiesittely.pdf)** — Two-page Finnish project summary for decision-makers (PoC v1, 2026-12-18).
- **[fi/QUICKSTART-LIVE.md](fi/QUICKSTART-LIVE.md)** — Copy-paste terminal guide for local Docker, local LLM, and LAN-isolated Incus KVM VM runs.
- **[fi/KAAVIOT.md](fi/KAAVIOT.md)** — 5-level visual architecture & Mermaid sequence/process/state diagrams.
- **[fi/TIETOTURVA-YHTEENVETO.md](fi/TIETOTURVA-YHTEENVETO.md)** — Distilled security & 7-audit synthesis (`I10` proof table, P1 results, P2.1 limits, Stage-2 veto gates).
- **[fi/AI-JOHTAMINEN.md](fi/AI-JOHTAMINEN.md)** — Multi-agent AI leadership case study & Reality-Reset retrospective.

---

## 4. `FROZEN — FUTURE VISION` (Do NOT Edit Until Stage-2 Unlock)

- **[k8s-deployment.md](k8s-deployment.md)** — Stage 2 Enterprise Kubernetes (`k8s/`, Cilium, Postgres, Auth Sidecar, OTel). Kept at this path because frozen `k8s/README.md` links here. **Frozen per `AGENTS.md` §4 #1** until `PoC v1` completes `>= 10` consecutive real live VM runs and a real target cluster or sponsor exists.

---

## 5. Development History

The full development history, with every commit, review and the first benchmark tag, is in **[ai-box-dev](https://github.com/Digitanalogik/ai-box-dev)**. This repository starts at `v1.0.0` from its commit [`8975225`](https://github.com/Digitanalogik/ai-box-dev/tree/8975225bb4f107b97813dbc71b392e0d0d1067a6). Commit SHAs, branch names and `archive/*` tags in documents written before `v1.0.0` refer to that repository.

It also holds the documents that were left out here:
- **[`docs/archive/`](https://github.com/Digitanalogik/ai-box-dev/tree/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive)** — Finnish Phase-0 baseline (`D1`–`D56`), W01/W02 instructions, the M1 sprint and the pre-audit pack.
- **[`docs/audit/`](https://github.com/Digitanalogik/ai-box-dev/tree/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit)** — External audits of 2026-12-15 (Fable and Carbon).
- **[`reviews/`](https://github.com/Digitanalogik/ai-box-dev/tree/8975225bb4f107b97813dbc71b392e0d0d1067a6/reviews)** — W01/W02 review suites. The scripts cited by `docs/results/` are still in this repository.
