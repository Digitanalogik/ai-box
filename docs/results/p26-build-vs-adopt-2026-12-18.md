# P2.6 build-vs-adopt review

**2026-12-18 · ROADMAP `P2.6` · Claude Opus 5.5, owner-requested · Reviewed by Astra · Decided by the owner: [ADR-0002](../adr/0002-adopt-nothing-new-lock-stack.md)**

**Recommendation: adopt nothing new now; keep building only the trust logic.** The commodity layers are already adopted: Incus KVM, Docker, gVisor with seccheck, the harnesses and the model server. What this repository builds is the logic between those layers:

- attestation before the key is issued;
- the Evidence Barrier;
- strict request rebuilding and DLP;
- the export gate;
- the scorecard.

None of the candidates provides that logic. Adopting E2B or agent-sandbox would mean porting it onto their platforms. Adopting LiteLLM would weaken it and put a package compromised twice in 2026 next to the provider key. The measured cost of the logic is small. Revisit when one of the triggers below occurs.

## What this repository builds, and what it costs

Product code, excluding the frozen Stage 2 paths and tests. Costs come from today's live runs.

| Layer | Built on | Our code (lines) | Invariants | Measured cost | Live evidence |
|---|---|---:|---|---|---|
| Run VM boundary | Incus 6.0.5 KVM, NIC-less ephemeral copies | `incus_lab.sh`, admission check | host and LAN isolation | guest agent ready in 4.4–4.9 s | [every live round](live-round-2026-12-18.md) |
| Container sandbox, attestation, freeze | Docker 29, gVisor `runsc` | orchestrator 3,031 | I3, I8 | start to attested 44.9 ms p50 | [33 runsc timings](lr-attest-runsc.json) |
| Telemetry and evidence | gVisor seccheck | observe 652 in use (+1,092 legacy), sensor 428 | I4, I9 | zero drops in the live round, L4 and the comparison | [live outage control](live-round-2026-12-18.md#failure-handling) |
| Gateway | Python stdlib, SQLite WAL | gateway 2,211 | I1, I4, I5, I6 | barrier 20 ms + relay 14 ms per call (p50) | [calibration](hc-observations.json), [live DLP](live-round-2026-12-18.md#dlp-on-the-live-path) |
| Host relay (lab only) | Incus exec session | about 350 | settlement, VM admission | — | 11 sessions and 210 calls today, all settled ([L4](l4-live-2026-12-18.md), [comparison](harness-compare-2026-12-18.md)) |
| Export gate | none | export 711 | I8 | — | every task's frozen digest |
| Verifier and scorecard | pytest in a networkless container | benchmark 3,516, verifier 1,139 | I2, I10 | verify about 0.5 s per task | [harness comparison](harness-compare-2026-12-18.md) |
| Harness wrappers | Pi 1.10.0, Hermes 0.19.0 | launcher and registry 436, `run.sh` files | I1, I5 | — | 24/24 comparison tasks |

The Box costs about 35 ms per model call and under 0.1 s per task before the key is issued, against 2.3–4.1 s of model time and 1–6.6 s of harness time per task ([comparison](harness-compare-2026-12-18.md#results)). Speed is no reason to replace it.

## Candidates

| Candidate | Would replace | What it is (sources below) | Fit with our constraints | Verdict |
|---|---|---|---|---|
| **E2B, self-hosted** | run VM and container sandbox | Apache-2.0 Firecracker microVM platform. Self-hosting uses Terraform on KVM-capable hosts. E2B Embed, a single-node package for one Linux x86-64 host with KVM (Docker Compose, Terraform or Kubernetes), shipped in autumn 2026. | Embed would fit one workstation. It still has no hook for attestation before the key or for telemetry-gated dispatch, so I3 and I4 would be ported onto it. | Not now |
| **kubernetes-sigs/agent-sandbox** | orchestration of sandbox pods | `Sandbox` CRDs with templates, claims and warm pools. It delegates isolation to gVisor or Kata through RuntimeClass. Releases since early 2026. | Needs a Kubernetes cluster. Stage 2 is frozen until a real cluster or sponsor exists. | Stage 2 candidate |
| **LiteLLM** | gateway, or the host relay | Proxy with virtual keys, budgets, routing and pre- and post-call guardrail hooks. Secret detection is an Enterprise feature. PyPI releases were compromised with credential stealers in March and October 2026. | No Evidence Barrier. A refuse-unknown allowlist (I5) and blocking DLP (I6) would become custom hooks in a much larger dependency. On the host it would sit next to `AIZEN_API_KEY` (see `C3`). | No |
| **Docker Sandboxes** | run VM and container sandbox | MicroVM per agent session; egress through a host proxy that terminates TLS. Supported on Linux (Ubuntu 24.04 or later with KVM, `docker-sbx` package) as well as macOS and Windows. Central policy is a paid add-on. | A proxied egress path replaces our NIC-less design, and there is no attestation or seccheck hook. | Not now |
| **Anthropic sandbox-runtime** | inner sandbox | bubblewrap and a filtering proxy on Linux. Research preview, Apache-2.0. | Shares the host kernel, like the Phase-0 `make lab` canary, which [SECURITY.md](../../SECURITY.md) keeps away from real repositories. | No, for untrusted harnesses |

## Where to double down

1. **Export gate (I8).** No candidate offers a frozen, symlink-safe export with a diff gate and approval bound to a digest. Next: `P2.3` (approval registry) and the walker consolidation in `P2.5`.
2. **Scorecard and verifier.** The harness comparison separated outcomes from cost with usage reconciled per call: the same outputs, 2.7 times the prompt tokens and twice the harness time. That is the evidence a buyer of harness trust needs. Next: `P2.7` (out-of-process verifier) and `C6` (telemetry for verdicts).
3. **Gateway strictness.** Two real harnesses ran unchanged through the refuse-unknown rebuild once configured. The only refusal was the mock profile's token cap ([finding 3](harness-compare-2026-12-18.md#findings-while-setting-up-hermes)).
4. **Code diet (`P2.5`).** `observe/receiver.py` and `observe/queue.py`, 1,092 lines, are imported only by tests, reviews and each other. Move them under `lab/` as planned. `egress/` (488 lines) is wired into the orchestrator and tested, but NIC-less run VMs never use it. Keep it tested and do not extend it.

## Revisit triggers

| Trigger | Re-evaluate |
|---|---|
| Several concurrent runs, or a shared service for a team | E2B (Embed on one host, or self-hosted) against an Incus API service. Port attestation and telemetry first. |
| Stage 2 unlock (live-run count and a real cluster or sponsor) | agent-sandbox with a gVisor RuntimeClass under the frozen Stage 2 design |
| More than one upstream model provider | A router behind our gateway on the host, pinned with hash-checked wheels and never in the sandbox path |
| Docker Sandboxes gains a no-egress mode and hooks for attestation and telemetry | Docker Sandboxes as the run boundary |

## Limits

1. **Desk review.** No candidate was installed or run. Facts about them come from their documentation and press coverage as of 2026-12-18; check them again before any adoption.
2. **One workstation.** Costs were measured on one host with one GPU and one model slot. A multi-user service changes the economics.
3. **Owner decision.** The owner adopted the recommendation on 2026-12-18 and locked the stack ([ADR-0002](../adr/0002-adopt-nothing-new-lock-stack.md)).
4. **Corrections after review.** Astra (AST-03) found two platform claims out of date: E2B Embed has shipped as a single-node package, and Docker Sandboxes supports Linux. Both rows are corrected above. Neither verdict changes, because attestation before the key and telemetry-gated dispatch are still missing.

## Sources

- E2B: [open source overview](https://e2b.dev/open-source), [infrastructure README](https://raw.githubusercontent.com/e2b-dev/infra/main/README.md), [self-hosting guide](https://raw.githubusercontent.com/e2b-dev/infra/main/self-host.md), [enterprise page](https://e2b.dev/enterprise), [product updates (E2B Embed)](https://e2b.dev/resources/product), [Arm install guide for Embed](https://learn.arm.com/install-guides/e2b/)
- agent-sandbox: [repository](https://github.com/kubernetes-sigs/agent-sandbox), [Kubernetes blog, 2026-03-20](https://kubernetes.io/blog/2026/03/20/running-agents-on-kubernetes-with-agent-sandbox), [documentation](https://agent-sandbox.sigs.k8s.io/docs/)
- LiteLLM: [proxy documentation](https://docs.litellm.ai/docs/simple_proxy/), [secret detection (Enterprise)](https://docs.litellm.ai/docs/proxy/guardrails/secret_detection), [March 2026 security update](https://docs.litellm.ai/blog/security-update-march-2026), [October 2026 compromise](https://www.helpnetsecurity.com/2026/10/22/litellm-compromised-supply-chain-attack-pypi-docker/)
- Docker Sandboxes: [launch post](https://www.docker.com/blog/docker-sandboxes-run-claude-code-and-other-coding-agents/), [product page](https://www.docker.com/products/docker-sandboxes/), [install on Linux](https://docs.docker.com/ai/sandboxes/install/)
- Anthropic sandbox-runtime: [repository](https://github.com/anthropic-experimental/sandbox-runtime)
