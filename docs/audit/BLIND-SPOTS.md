# BLIND-SPOTS — Grilling Register

> 20 numbered gaps/blind spots identified during the 15.12.2026 investigation of `master @ 467b721`
> (re-verified after the Stage-2 merge @ `8e5a4e9`) and the in-review benchmark-runner branch. Each
> entry: what we know, what we **cannot** prove, grilling
> questions for the auditor, and potential roadmap impact. The auditor is expected to confirm,
> re-rank, and **add** entries (deliverable (e) in `HANDOVER.md` §8).

## BS-01 · No real runtime has ever executed
**Know:** No `runsc`, gVisor, Kata, KVM, Incus VM, k3s, or Cilium has ever run in this project. All
Stage-2 and runtime claims are static YAML + parser tests. **Cannot prove:** that gVisor `seccheck`
sees anything, that `ignore_setup_error: false` refuses startup, that Cilium HostFirewall behaves
as modeled. **Grill:** Given zero runtime data, is any Stage-2 design decision (D1, D4, D13, D45)
sound enough to justify building M2 first? What is the cheapest experiment that would falsify the
biggest assumption? **Impact:** M2.1–M2.3, M4.3 sequencing.

## BS-02 · Sensor coverage gap: natural EROFS invisible
**Know:** The lab sensor (inotify + seccomp-notify on one fd, fixed C program) observed 20/20
forwarded denials but **natural** read-only-mount EROFS returns are invisible; every one of the 33
lab runs carries a deliberate AS-090 gap (`docs/lab-results.md`). Backlog task 1.3 (coverage
matrix) is `Avoin`. **Cannot prove:** coverage of open/write/truncate/rename/unlink/mmap across
syscall families, IPv6/UDP/Unix sockets, or any real kernel-level denial path. **Grill:** Is the
current sensor adequate as *any* part of a production detection chain, or is it diagnostic-only
theatre? What minimum coverage matrix must exist before a real agent runs? **Impact:** 1.2–1.4,
D13/D37/D49, M2.2.

## BS-03 · Receiver has no real peers, watchdog, or external seal
**Know:** `observe/receiver.py` is in-process; backlog 1.6 is `Osittain`: real transport, external
watchdog (Q3), and independent durable seal (P4/N4) are open; host-state v2 assumes a trusted
single-writer directory with an owner marker. **Cannot prove:** behavior across process crashes,
peer spoofing by same-UID processes, disk-external anchoring, or concurrent writers. **Grill:**
Which fail-closed guarantee collapses first when the receiver itself is compromised or killed
mid-run? Is the owner-marker model acceptable for Stage 2, or does D43/D55 binding demand an
external service? **Impact:** 1.6, 1.9, 5.2, 5.7.

## BS-04 · Evidence Barrier proven only against mocks
**Know:** Barrier stream/non-stream gating, DLP, and budget logic are Tier-1-tested against
`mockllm/` and scripted fixtures; the live 6/6 E2E used mock/local routes, not a real model.
**Cannot prove:** behavior under real model latency, SSE chunking edge cases, client disconnects,
revocation races mid-stream, or tokenizer/prompt-shape attacks against the DLP patterns. **Grill:**
Attack the barrier with adversarial timing (slow-drip SSE, chunk-boundary injection, cancellation
during barrier wait). Where does "0 post-breach steps" actually break? **Impact:** I4, 3.2, 3.6, D57.

## BS-05 · PostgreSQL verified once, never continuously
**Know:** `PostgresStore` was verified against a disposable PostgreSQL 18 via `M41_TEST_DSN`
(architect-reported 18/18 incl. blocked-writer concurrent revocation regression; stage2
registration tests included). Default Tier-1 skips the DSN-gated test; CI has no PG.
**Cannot prove:** behavior under PG version upgrades, failover, connection storms, lock_timeout
interactions, or partial-write crashes mid-transaction at scale. **Grill:** What is the minimum
continuous PG verification worth adding (CI service container vs periodic run), and does the
single-writer thread-local assumption survive Stage-2 replica counts? **Impact:** M4.1 residual,
M4.3, 5.7.

## BS-06 · Supply chain is one pin deep
**Know:** `requirements.txt` = `jsonschema==4.26.0` only; no transitive lock, no SBOM, no Cosign/
provenance artifacts anywhere in-repo (task 4.1, D53 `Avoin`). Base image is non-root but images
are never built/signed in CI. **Cannot prove:** reproducibility of the built environment, image
provenance, or that CI's distro `python3-jsonschema` matches the pin. **Grill:** What is the
minimum viable supply-chain gate (lockfile + digest-pinned base + SBOM) before any real agent runs,
and does the current `.github/workflows/ci.yml` (offline contracts only) misrepresent assurance?
**Impact:** 4.1, D53, CI hardening.

## BS-07 · Finnish legacy corpus = misreading risk
**Know:** backlog/decisions/validation/integration/reviews are Finnish; status words (`Osittain` vs
`Estynyt` vs `Avoin`) are load-bearing; gate paragraphs define acceptance. **Cannot prove:** that a
non-Finnish-speaking auditor extracts correct semantics. **Grill:** Use the glossary in
`HANDOVER.md` §7; flag any row where you believe the English rendering misleads. **Impact:** audit
input quality.

## BS-08 · AI-authored, AI-reviewed systematic risk
**Know:** All code and all reviews are by 4 AI models; cross-review is model-vs-model. History shows
it works (F04/F05 caught by Codex; R01–R17/N-series caught receiver bugs) but also produced mock-
confidence and doc drift the owner had to correct manually. **Cannot prove:** that no shared blind
spot exists between author and reviewer models. **Grill:** Hunt for findings that *both*
author-reviewer pairs would systematically miss: invariant violations "by design", schema
permissiveness, test-assertion theater, docs claiming guarantees the code lacks. **Impact:**
whole-repo trust calibration.

## BS-09 · The 7 skips are the assurance boundary
**Know:** Tier-1 = 518 tests with exactly 7 skips: 6 live-Docker E2E + 1 real-PG concurrency test
(STATUS-MAP §E). CI runs none of them. **Cannot prove:** anything requiring Docker or PG in the
default loop; regressions in E2E paths ship silently between gated runs. **Grill:** Is the gated
target cadence (who runs `make test-docker`, how often) adequate, and which CRITICAL path is most
exposed to silent regression? **Impact:** CI policy, M1.5 residual.

## BS-10 · ~3.5k recently-merged/in-review lines, AI-reviewed only
**Know:** `feat/m4-stage2-gateway` (+1025 lines) merged into master (`d09a84b`) during pack
preparation after AI Round-1/Round-2 only; `feat/m3-benchmark-runner` (+2541 lines) still unmerged,
review not started. **Cannot prove:** that AI Round-2 review suffices for this much Stage-1/2 glue,
or that merged stage2 code holds every master invariant in its new context. **Grill:** Re-review
the merged stage2 adapter on master **and** the runner branch against I1–I10; is the two-round cap
appropriate at this diff size for a first non-AI check? **Impact:** Wave 3 start, audit sequencing.

## BS-11 · Stale process artifacts invite wrong conclusions
**Know:** root `implementation_plan.md` is a historical note from the v0.3.0 checkout;
`docs/results/integration.json` measures the 177-test era at `d751179`; `docs/SPRINT.md` rows lag
reality (benchmark-runner now has a commit); `docs/next.md`/`docs/parallel.md` describe W01/W02
waves that predate the current M-milestone framing. **Cannot prove:** doc-code sync without a
fresh pass. **Grill:** Treat this pack + `refresh_evidence.sh` output as the source of truth; flag
every stale doc you find. **Impact:** audit input hygiene.

## BS-12 · No fuzzing, property tests, linters, or SAST
**Know:** CI = offline contract tests only; no fuzz corpus, no hypothesis-style property tests, no
linters/static analysis configured. JSON parsing paths (`gateway/contract.py`, duplicate-key
rejection, `audit_event` schema) are the natural fuzz targets. **Cannot prove:** robustness of
request parsers against malformed/adversarial bytes. **Grill:** Where would you add fuzzing first
for maximum invariant coverage (I5), and is the current input-validation test set sufficient?
**Impact:** test strategy, I5.

## BS-13 · K8s/Cilium manifests are paper-only
**Know:** `k8s/*.yaml` passed structure/parsing tests (`tests/test_k8s_manifests.py`), and F12 was
"closed" on paper. Never applied to a cluster; PSA/RBAC/NetworkPolicy/HostFirewall semantics,
admission ordering, and final-Pod rendering unverified (D32, D19, 5.5, 5.9 all `Avoin`).
**Cannot prove:** any runtime K8s guarantee. **Grill:** What server-side dry-run + final-Pod
diff evidence is the minimum before M4.3, and which manifest field is most likely to silently
weaken isolation? **Impact:** M4.2 residual, M4.3, Stage 2 gate.

## BS-14 · W02 rejected-package gravity
**Know:** The VM-0 package was rejected for real reasons (delete-without-ownership reproduction,
connection-error-as-outage, cleanup-after-failed-evidence, weak distribution compare, secrets in
raw frames). Q3/N4/P4 remain open; D57 is a proposal. **Cannot prove:** that future VM work won't
re-import these failure modes. **Grill:** Audit `docs/integration.md` §3 against the current
`tools/incus_lab.sh` and `lab/` code — are any rejection reasons still latent? **Impact:** Wave 3
safety, M2.1.

## BS-15 · Export approval: persisted, but not independent
**Know:** `export/approval.py` (M1.3) persists approvals in a flock-guarded append-only JSONL
registry with terminal states (RELEASED/REJECTED/EXPIRED+TTL), and `orchestrator/docker_driver.py`
maintains a crash-safe `approvals_deliveries.jsonl` delivery log — this is **not** a RAM-only
model. The real gaps: `SECURITY.md:16` and backlog 4.3 still describe a "memory model" (stale
docs — owner action); there is no separate approval *service* or authorization separation (registry,
workspace, and approver share host+UID), no persistent independent scan channel, single-host
durability only, and evidence lifecycle (TTL/deletion/copies, D40) unimplemented (4.4/4.7/4.8
`Avoin`). **Cannot prove:** that a compromised workspace or agent cannot forge, replay, or outlive
an approval, or that approvals survive host compromise. **Grill:** What is the minimal separation
that preserves D11's "new content invalidates permission" against a hostile same-UID writer, and
which stale doc rows (SECURITY.md, backlog 4.3) must be corrected before the auditor trusts the
export gate? **Impact:** 4.3, 4.4, 4.7, 4.8, Gate 4, doc-drift hygiene.

## BS-16 · Metrics minimization is designed, not measured
**Know:** `docs/operations.md` defines bounded-label metrics and log minimization; no metric is
ever exported in-repo (no OTel emitter runs); 49-key OTel manifests are static (M4.2).
**Cannot prove:** cardinality bounds under load, absence of run IDs/paths/users in labels, or that
dropped-series monitoring works (D34, 5.8 `Avoin`). **Grill:** Which metric is most likely to leak
identifiers in a real deployment, and what test would prove the 49-key contract at runtime?
**Impact:** 5.7, 5.8, D34.

## BS-17 · `make lab` is environment-fragile
**Know:** The bubblewrap canary matrix needs unprivileged userns; hosts with
`apparmor_restrict_unprivileged_userns=1` cannot run it, and the project forbids weakening host
protection. **Cannot prove:** lab reproducibility on the auditor's machine. **Grill:** If `make lab`
cannot run, does that invalidate any STATUS-MAP row? (Answer expected: no — those claims are
Tier-1 unit tests; the lab is historical evidence, `docs/results/linux-summary.json`.)
**Impact:** reproduction protocol.

## BS-18 · Single-owner bus factor & AI-session continuity
**Know:** One human lead owns merges, sign-off, and tie-breaks; four AI "developers" are sessions,
not persistent services; knowledge lives in Finnish docs + this pack. **Cannot prove:** continuity
if the owner or a model is unavailable mid-audit. **Grill:** What handover/decision-record
discipline would survive your absence for a month? **Impact:** process risk, not code.

## BS-19 · Benchmark runner is the largest unreviewed diff
**Know:** `feat/m3-benchmark-runner` adds +2541 lines (runner + tests) wiring fixtures →
DockerOrchestrator → registry → scorecard — the first code path that would drive *real* harnesses
end-to-end. Review not started; handoff not delivered. **Cannot prove:** that the runner cannot
escape its unarmed scope, leak harness credentials, or mutate the host. **Grill:** Prioritize this
branch in the audit; attack launcher/registry boundaries (`--` guard, URL/HOME `O_NOFOLLOW`,
redaction) and the scorecard's honest-`verified_passes` accounting. **Impact:** M3 completion,
Gate 3/4 evidence.

## BS-20 · Traceability checks IDs, not meaning
**Know:** `tests/test_traceability.py` enforces 58 tasks ↔ 56 decisions ↔ 49 controls, bidirectional
references, and saved-sample/policy/schema match — all structural. **Cannot prove:** that any
"Done" row's acceptance gate was actually met by evidence of the kind its gate paragraph demands.
**Grill:** Pick 5 `Done`/`Valmis` rows at random, read their gate paragraph, and rule on whether
the cited evidence satisfies it — this is deliverable (c). **Impact:** backlog re-planning,
owner trust calibration.
