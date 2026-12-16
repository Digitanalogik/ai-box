# HANDOVER — External Security Audit Brief

> Companion documents: [audit/README.md](../../audit/README.md) (index) · [STATUS-MAP.md](STATUS-MAP.md) (honesty
> ledger) · [BLIND-SPOTS.md](BLIND-SPOTS.md) (grilling register) · [SESSION-AGENDAS.md](SESSION-AGENDAS.md)
> (engagement schedule).

## 1. What this project is

*AI Agent Sandbox — "The Invisible Box"* isolates autonomous AI coding harnesses (AIMO-Orchestrator,
Hermes, Pi, Codex) inside a normal-looking Linux environment while the operator keeps external,
tamper-resistant visibility: pre-key isolation attestation, a causal LLM **Evidence Barrier**
(pre-first-byte gating, streaming and non-streaming), a SQLite-WAL audit collector with a separate
least-privilege enforcer, a fail-closed `O_NOFOLLOW`/dirfd diff-export gate with digest-bound human
approval, an SSRF-hardened egress path, and a Trust & Cost scorecard. Two-stage design: Stage 1
workstation (rootless Docker) today → Stage 2 corporate Kubernetes + local GPU inference later.

Canonical references (read in this order): `AGENTS.md` (rules + 10 invariants I1–I10) →
`README.md` → `docs/architecture.md` → `docs/ROADMAP.md` (F01–F12 flaw register + M0–M4 backlog) →
`SECURITY.md` (trust boundaries, Finnish) → `docs/integration.md` (latest integration review, Finnish).
Machine-readable contracts: `contracts/{audit_event,decision,action_receipt}.schema.json`,
`policy/sandbox.json`, `policy/profiles/`.

## 2. Who built it — and why this audit is structurally different

Every line of this repository was written by **four AI models** (Gemini 4 Neon — architect/integrator;
Claude Opus 5.5 — systems/security; ChatGPT 6.3 Astra/Codex — adversarial auditor; Qwen4-35B-A3B —
scoped features) under one human lead (Tatu). Reviews are **AI-vs-AI cross-model** (author ≠ reviewer,
rubric: `.agents/skills/security-review/SKILL.md`). This engagement is the **first non-AI structural
check**. Beyond classic vulnerability hunting, we explicitly ask the auditor to challenge systematic
AI-team failure modes:

- Tests that assert mock behavior while docs claim real-runtime guarantees (invariant I10 exists
  precisely because of this risk — audit whether it is actually honored).
- Traceability that verifies **ID counts** (58 tasks ↔ 56 decisions ↔ 49 controls via
  `tests/test_traceability.py`) but not semantics.
- Documentation tables drifting from code; "Done"/`Valmis` rows whose acceptance gate was never
  live-run; stale artifacts (e.g. `docs/results/integration.json` is from the 177-test era at
  commit `d751179`; the root `implementation_plan.md` is a historical note).

## 3. Rules of engagement

1. **Read-only.** No commits, pushes, branch changes, host mutations, or network changes. Findings
   and proposed patches only.
2. **Tier-1 execution allowed:** `make check`, `make review`, `make compare-history`,
   `python3 -B -m unittest tests.test_traceability`, `make preflight` (expected: fail-closed
   `PIN_EMPTY`, exit 2). Requirements: Linux, Python ≥3.11, `jsonschema==4.26.0`, `make`, `git`.
3. **Out of scope for execution:** Docker (even `make test-docker`), Incus/KVM VMs, k3s/Cilium,
   `tools/incus_lab.sh`, `lab/vm0/*`, and **any script from the rejected VM-0 package** (see §6).
   These are documented as *reproducible targets on master* for a possible later phase, but
   must not be run now.
4. **Data handling:** synthetic data only. No real API keys, corporate credentials, raw
   prompts/transcripts, `.sqlite`/`.db` files, or personal host paths (AGENTS.md §5, SECURITY.md
   disclosure rules). Report vulnerabilities privately to the owner with version, harmless minimal
   case, and reduced finding.
5. **Process caps:** max 2 review cycles; only CRITICAL/HIGH block; unresolved disagreements
   escalate to the owner for a binding decision (AGENTS.md §4).

## 4. Honest state summary (details in STATUS-MAP.md)

- **Verified in Tier-1 (reproducible now):** 518 tests OK in ~4.6 s, 7 skipped (master @ `8e5a4e9`;
  was 503 at `467b721` before the Stage-2 merge); traceability;
  gateway contract/budget/DLP/barrier logic; WAL collector; enforcer receipts; export gate;
  egress SSRF fixes; attestation; receiver durability (local, single-process); preflight parser;
  k8s manifest parsing; harness wrapper/registry; scorecard.
- **Verified once via gated targets (reproducible with prerequisites, not in `make check`/CI):**
  Tier-2 Docker E2E **6/6** at M1.5 (`make test-docker`, gate env `SANDBOX_RUN_DOCKER_TESTS=1`);
  `PostgresStore` against a disposable **PostgreSQL 18** via `M41_TEST_DSN` (architect-reported
  18/18 incl. blocked-writer concurrent revocation regression; the repo-visible gated test is the
  two-replica concurrency test in `tests/test_postgres_store.py`). The 7 Tier-1 skips are exactly
  6 Docker-E2E + 1 Postgres-DSN test.
- **Static-only:** every Stage-2 claim — `k8s/` manifests, Cilium policies, OTel pipeline, gVisor
  `seccheck` DaemonSet, auth sidecar topology — has never run on a cluster or real gVisor.
- **Blocked (fail-closed by design):** all of M2 (`sensor/gvisor/pinned.json` empty → `make
  preflight` = `PIN_EMPTY` exit 2); Incus VM never provisioned; no `runsc` binary has ever been
  executed in this project's history. Natural EROFS denials are **not observable** by the current
  sensor (every lab run carries a deliberate AS-090 gap — `docs/lab-results.md`).
- **In review / just merged:** `feat/m4-stage2-gateway` merged into master (`d09a84b`, master now
  `8e5a4e9`) while this pack was prepared — its +1025 lines were AI-reviewed only (Round-1
  S2G-1..3, Round-2 passed) and must be re-audited on master; `feat/m3-benchmark-runner`
  (`5f94d19`, +2541 lines) is the last unmerged tail, handoff + review pending.
- **Rejected material:** the original VM-0 package (delete-without-ownership reproduction,
  connection-error-as-network-outage, cleanup-after-failed-evidence — `docs/integration.md` §3).
  W02 open items: Q3 (external watchdog), N4 and P4 (recovery-marking skips), D57 (proposed
  response-hold decision).

## 5. Reproduction commands and expected output

```bash
make check            # expect: Ran 518 tests ... OK (skipped=7), <5 s (master @ 8e5a4e9)
make review           # Tier-1 + reviews/* regression suites (read-only audits already in repo)
make compare-history  # frozen historical suites; exit 1 with 3 named expected deltas is normal
make preflight        # expect: BLOCKED PIN_EMPTY, exit 2 (fail-closed; no runsc binary)
make backlog          # regenerates out/AI-Agent-Sandbox-roadmap.html (writes only to out/, gitignored)
bash docs/audit/tools/refresh_evidence.sh   # re-print this pack's pinned facts (read-only)
```

`make lab` (bubblewrap canary matrix) **may not run** on the auditor's host if unprivileged userns
is restricted (e.g. Ubuntu `apparmor_restrict_unprivileged_userns=1`) — treat that as an environment
finding, not a code failure. Do not weaken host protections to make it run.

## 6. Forbidden / do-not-touch list

- `archive/w02-offline-experiments`, `archive/w02-qwen-q3c` tags and W02 offline simulator tracks —
  read-only history; do not revive.
- Original VM-0 ZIP scripts (`vm0.sh` etc.) — rejected; even the "expected" failure reproductions
  must not be used as runbooks.
- `master`, sibling worktrees, `.git/config`, hooks — never modify.
- Real credentials, prompts, transcripts, databases — never commit or request.

## 7. Finnish-legacy glossary (critical for reading the legacy corpus)

Much of `docs/backlog.md`, `decisions.md`, `validation.md`, `integration.md`, `lab-results.md` and
`reviews/*/README.md` is Finnish. Load-bearing terms:

| Finnish | English | Finnish | English |
|---|---|---|---|
| Valmis | Done (verified, scoped) | Osittain | Partial |
| Estynyt | Blocked (external capability needed) | Avoin | Open (not implemented) |
| Muutettu | Changed/Moved | Myöhemmin | Later (out of first profile) |
| Vaihe / Portti | Phase / Gate | työjono | backlog/queue |
| katselmus | review | päätös (D-n) | decision register |
| vastaanotin | receiver | anturi | sensor |
| isäntä | host | työnjako | work admission (host gate) |
| sulku | seal/drain | näyttö | evidence |
| koematriisi | test matrix | hävikki | loss/drop |
| luotettu / epäluotettava | trusted / untrusted | estää | to block/deny |

Backlog statuses are load-bearing: `Osittain` (partial) ≠ `Valmis` (done). Gate paragraphs
("Portti N on kiinni/suljettu") define phase acceptance; work may be `Valmis` while its gate stays
closed.

## 8. What we require from the audit (priority order)

a. **Threat-model validation** against invariants I1–I10 and decisions D1–D56 — challenge the
   decisions themselves, especially **D1** (gVisor vs Kata/microVM runtime choice, made with zero
   real-runtime data), D45 (observe-vs-enforce modes), D57 (proposed response hold).
b. **Adversarial code review** of security-critical paths: `gateway/server.py` (barrier, budget,
   DLP), `observe/receiver.py` + `observe/queue.py` (durability, host gate), `orchestrator/attest.py`
   + `docker_driver.py`, `export/*` (diff gate, packager, approval), `egress/egress_proxy.py`,
   `enforcer/enforcer.py`, plus the merged Stage-2 adapter (`gateway/stage2.py`) and the unmerged
   benchmark-runner branch. Reproducers ≤150 LOC against **real
   modules** (existing rubric — no mock frameworks).
c. **Evidence-honesty verdict:** for each `Done`/`Valmis` row and each Stage Gate 0–6
   (`docs/backlog.md`), state which claims deserve skepticism and **what evidence would change the
   auditor's mind** for each open gate.
d. **Roadmap critique:** is M2-first (Incus runsc spike) the right next move, or should Stage-2
   static gaps / the two in-review branches / Wave-3 blockers be reordered? Propose a re-ordered
   P0–P2 backlog with explicit stop conditions.
e. **Blind-spot challenge:** work through `BLIND-SPOTS.md`; add what the 4-AI team systematically
   missed; attack the parts of the system with the thinnest evidence.
f. **Minimum credible path to a production pilot** (workstation → corporate K8s), with an explicit
   list of what must remain false/unverified until then.

**Deliverable format** (mirrors `.agents/skills/security-review/SKILL.md` §3, plus two audit-only
sections): verdict `APPROVE | REQUEST_CHANGES | ESCALATE_TO_OWNER`; verified checks (exact commands,
pass counts); findings table `ID | Severity (CRITICAL/HIGH/MEDIUM/NIT) | File:Line | Exploit/Failure
path | Minimal fix`; residual risks; **Roadmap critique** (d); **Evidence-honesty verdict per Done
row** (c).
