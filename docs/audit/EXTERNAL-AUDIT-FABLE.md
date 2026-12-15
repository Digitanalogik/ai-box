# External Audit & Retrospective — Claude Fable 5.2

Scope: `master @ 6d0b449`, read-only code audit plus Tier-1 reproducers. No Docker, VM, k3s or network
changes were used. Baseline `make check`: 548 tests OK, 8 skipped, 4.7 s.

Verification labels: `PROVEN-REPRO` = reproduced against the real modules; `CONFIRMED-CODE` = read in
the code, not executed; `HYPOTHESIS` = depends on platform behaviour I was not allowed to run.

---

## 1. Executive Verdict & Reality Check

**Security posture.** The preventive core is sound for an unarmed PoC: no credentials in the box, a
default-deny network, a digest-bound export gate with a pinned `O_NOFOLLOW` packager, and fail-closed
defaults almost everywhere. The export path held up better than the red-team brief suggests.

The weak side is **detection and evidence**, which is also the side the project advertises most.
In Stage 1 the sensor channel is synthesised by the orchestrator itself, only five policy rules have
any live emitter, and the one real signal path (gateway to collector) silently loses events under
load (FBL-01, proven). The Evidence Barrier therefore currently proves less than its tests imply.

**The workstation boundary is not what the docs say.** The documented "rootless Docker preferred"
mode cannot work as written (FBL-03), and this host only has the rootful socket. Every real run so
far has been `rootful_unarmed`, where the container boundary is the only thing between an agent and
host root.

**Process health.** Discipline is high and honest (I10 is respected in code, not only in prose). The
project is nonetheless in a second over-engineering form: about 17k product LOC and 13.7k test LOC,
a full Stage-2 Kubernetes surface, and 548 green tests, with **zero** real harness runs on a real
runtime. Tier-1 green has become the definition of done.

**Single biggest course-correction.** Go VM-first now. Run the existing Stage-1 stack unchanged inside
the disposable Incus VM, with a real harness, before writing any more Stage-2 or Tier-1 code. This
makes KVM the workstation boundary, removes the rootless problem, and produces the first empirical
data the D1 decision needs.

---

## 2. Triangulation of the Four Briefs

### 2.1 Claims that are true and matter now

| Source | Claim | My verdict |
|---|---|---|
| Gemini RF-4 | Stage-1 sensor is self-forged (`orchestrator/docker_driver.py:1244-1257`, `:1516-1518`) | TRUE. The central I10 point. Scorecards must say "gateway evidence only". |
| Qwen RT-02 | Verifier baseline never wired (`orchestrator/docker_driver.py:757-775`) | TRUE, but the proposed fix is insufficient, see FBL-02. |
| Qwen RT-03 | Model output is never DLP-scanned | TRUE. Acceptable for Stage 1 (local model only); document I6 as request-side. |
| Qwen RT-06 | Exact-equality `rules == ["AS-050"]` (`observe/collector.py:134`) | TRUE. One-line fix, P2. |
| Qwen RT-12 | Bridge drops unclassifiable events and still seals `dropped=0` | TRUE, and the real defect is larger, see FBL-01. |
| Gemini | `docker exec` timeout kills only the client (`orchestrator/docker_driver.py:1424-1427`) | TRUE, low impact (frozen before inspection). |
| Gemini | Approval registry bricks on a torn tail (`export/approval.py:163-179`) | TRUE in code. P2. |

### 2.2 True but not relevant for a one-person PoC (park)

- Enforcer post-`REQUESTED` crash-skip (`enforcer/enforcer.py:75-85`): real, but each Stage-1 run has a
  fresh journal, so recovery never sees it.
- Cross-node `CLOCK_MONOTONIC` fail-open, thread-per-request Postgres, TokenReview outage handling,
  collector socket and RBAC wiring in `k8s/`: all Stage-2 paper. None can hurt before a cluster exists.
- `store.finish` called several times per request: harmless, first-wins (`gateway/store.py:381-385`).
- SQLite checkpoint-busy latch (`observe/wal.py:66-74`): fail-closed; bites only if the DB is opened
  by hand mid-run.
- Tamper-evident audit chains, authenticated approvers, D40 erasure: enterprise concerns.

### 2.3 Overstated

- Qwen DD-3 (`.git` leaving via export): the packager skips every `.git` directory
  (`export/packager.py:19`). Residual: a regular *file* named `.git` is exported (FBL-09).
- Gemini "`TRUSTWORTHY_CLEAN` unreachable": correct for the benchmark flow
  (`benchmark/runner.py:1735`, `benchmark/scorecard.py:155-160`), but it is a labelling issue, not a bug.

### 2.4 Unknown unknowns (not in any of the four briefs)

1. **FBL-01** The gateway-to-collector bridge loses deny signals after the audit ring wraps. Proven.
2. **FBL-02** The "independent" verifier's verdict is computed inside the interpreter that runs
   agent-authored code, and the host ignores the container return code.
3. **FBL-03** The preferred rootless mode is non-functional by construction; rootful is the only path.
4. **FBL-04** Attestation has no allowlist for read-only mounts. Proven.
5. **FBL-05** `/workspace` has no size limit and the resource rules have no emitter.

---

## 3. Findings

| ID | Severity | Tier | File:Line | Verified? | Failure path | Minimal fix |
|---|---|---|---|---|---|---|
| FBL-01 | HIGH | P1 | `orchestrator/docker_driver.py:1283-1318`, `gateway/server.py:795` | PROVEN-REPRO | Bridge dedupes audit events by `id()` over a 4096-entry ring. After the ring wraps, freed addresses are reused and new deny events are treated as already seen. Channels still seal `dropped=0`. | Give each audit record a monotonic sequence number; bridge keeps a cursor; if the cursor falls off the ring, emit `coverage_gap`. Rate-limit pre-auth denials. About 20 LOC. |
| FBL-02 | HIGH | P1 | `images/verifier/verify.py:893-919`, `orchestrator/docker_driver.py:776-789` | CONFIRMED-CODE | Pass/fail is the exit status of a process that imports workspace code; the host accepts any schema-matching JSON on stdout without checking the return code. Wiring `--baseline-tests` does not change this. | Host: require return code 0 and agreement with the report. Scorecard: label the metric "agent-influenceable". Later: out-of-process golden I/O oracle for the four fixtures. |
| FBL-03 | HIGH | P0 | `orchestrator/docker_driver.py:1147-1149`, `orchestrator/attest.py:276` | HYPOTHESIS (code confirmed, platform not run) | Gateway binds the bridge IP in the host namespace, which rootless Docker does not expose; attestation requires host-view UID 10001, which rootless remaps. Both fail closed, so only `rootful_unarmed` can run. | Do not fix rootless. Run the stack inside the Incus VM; correct `docs/testing.md` to say so. |
| FBL-04 | MEDIUM | P1 | `orchestrator/attest.py:243-253`, `orchestrator/docker_driver.py:546-551` | PROVEN-REPRO | Any read-only mount outside `/etc`, `/run` passes I3, including a bind of the host root or home. Not agent-reachable; needs operator or programmatic misconfiguration (`extra_docker_args`, `:151`). | Allowlist read-only targets (`/`, `/input`, Docker `/etc` files, OCI masks). Validate `extra_docker_args`. About 10 LOC. |
| FBL-05 | MEDIUM | P1 | `orchestrator/docker_driver.py:684`, `policy/sandbox.json:33-35` | CONFIRMED-CODE | Policy states 16 MiB; nothing enforces it. `AS-040/041/042` have no emitter. A runaway agent can fill the host disk. | Inside the VM this is contained by the VM disk. Add a size poll that freezes and emits `AS-041`. Add `--cpus`. |
| FBL-06 | MEDIUM | P0 | `orchestrator/docker_driver.py:688`, `:1617-1643` | CONFIRMED-CODE | If the orchestrator is killed, cleanup never runs and the container stays up with no deadline. | Make PID 1 a bounded sleep of `timeout + grace` so the container ends itself. One line. |
| FBL-07 | MEDIUM | P2 | `observe/collector.py:90-100`, `observe/wal.py:66-74` | CONFIRMED-CODE (not measured) | Watermark heartbeat commits and fully checkpoints every 5 ms for a synthetic liveness value. | Keep the watermark in memory; persist only decisions and events. |
| FBL-08 | MEDIUM | P2 | `export/approval.py:219-221`, `orchestrator/docker_driver.py:1574`, `:1597` | CONFIRMED-CODE | Re-using a released `task_id` returns `RELEASED` from `register()` and the driver copies it into the new run's result. | Treat a non-`ok` register outcome as an error; never copy its state. |
| FBL-09 | NIT | P2 | `export/packager.py:19`, `export/diff_gate.py:69-89` | CONFIRMED-CODE | A regular file named `.git` is exported; `os.walk` skips unreadable directories silently (packager backstops). | Reject basename `.git` of any type; pass `onerror` that records `unreadable`. |
| FBL-10 | NIT | P2 | `orchestrator/docker_driver.py:1296`, `:1309` | CONFIRMED-CODE | `invalid_api_key` is mapped to `access_denied`, but those events never carry a `sandbox_id`, so the branch is dead. | Remove, or attribute by source IP. |

### 3.1 FBL-01 evidence

Method: the real `DockerOrchestrator.run()` with the repo's own `FakeDockerCLI`, real gateway, real
collector. The stand-in workload sends unauthenticated requests, then requests containing a fake
credential pattern. The gateway blocked every one. The question was whether `AS-020` reached the
collector.

| Unauthenticated requests first | Blocked by gateway | Reached collector | Run result |
|---|---|---|---|
| 0 | 40 | 40 | `HOLD/policy_violation` |
| 6000 | 40 | 6 | `HOLD/policy_violation` |
| 0, single attempt, 6 trials | 1 each | 6 of 6 | `HOLD` |
| 4200 to 12000, single attempt, 18 trials | 1 each | 10 of 18 | 8 runs `READY_FOR_REVIEW`, `telemetry_complete=True` |

Prevention held in every case. What failed is the claim that a blocked attempt is always recorded.
A long legitimate session with more than 4096 audit records has the same exposure, with no flood.

### 3.2 FBL-04 reproducer

```python
# PYTHONPATH=. python3 -B repro_fbl04.py
import stat
from orchestrator import attest
SPEC = attest.AttestationSpec()
ROOT = "1 0 0:1 / / ro - overlay overlay rw\n"
TMP = "2 1 0:2 / /tmp rw,nodev,nosuid,noexec - tmpfs tmpfs rw,size=65536k\n"
STATUS = ("Uid: 10001 10001 10001 10001\nGid: 10001 10001 10001 10001\nGroups: 10001\n"
          "CapEff: 0\nCapPrm: 0\nCapInh: 0\nCapAmb: 0\nNoNewPrivs: 1\nSeccomp: 2\n")
HEADER = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
DEV = "Inter-| Receive | Transmit\n face |bytes\nlo:" + " 0" * 16 + "\n"
D = stat.S_IFDIR | 0o755
extra = "3 1 8:2 / /host ro - ext4 /dev/nvme0n1p2 rw\n"
snap = attest.ProcSnapshot(ROOT + TMP + extra, STATUS, HEADER, "", DEV,
                           {"/": D, "/tmp": D, "/host": D})
print(attest.attest_snapshot(snap, SPEC).ok)   # True; expected False
```

Observed: host root, home and `/root` binds return `ok=True`; `/etc` and a writable bind are rejected.
The rootful fallback resolver also accepts an unexpected bind destination.

---

## 4. Architecture — Kill Our Darlings

**1. The Evidence Barrier as the load-bearing claim (I4). Verdict: keep, stop investing.**
It bounds only model-in-the-loop steps, covers evidence up to request time, and in Stage 1 is fed by a
sensor the orchestrator invents. Real containment today is isolation, no egress and the export gate.
Pivot: state in `SECURITY.md` that Stage 1 has gateway evidence only, and make the VM boundary plus
export gate the headline.

**2. D1 framed as gVisor versus Kata. Verdict: reframe.**
Kata gives no syscall sensor at all, so pivoting to it silently removes the sensor half of I4. The
real decision is whether sensor evidence is a requirement. Decide that first; the runtime follows.

**3. Stage-2 Kubernetes surface built ahead of proof. Verdict: park.**
`gateway/stage2.py`, `gateway/auth_sidecar.py`, `gateway/postgres_store.py`, `gateway/token_review.py`
and `k8s/` have never executed. Most HIGH items in the internal briefs live here. Freeze them and
exclude them from review until M2 produces data.

**4. Parallel observation stack. Verdict: simplify.**
`observe/receiver.py` and `observe/queue.py` (about 1,100 LOC) are not imported by the live path.
Either wire them in M2 as the seccheck receiver or move them to the archive.

---

## 5. Retrospective

### STOP

- **Treating Tier-1 green as done.** The fake Docker reports `rootless` and attestation is stubbed to
  pass, so the suite cannot detect FBL-03 or FBL-04.
- **Stage-2 work and AI-versus-AI review rounds on code that cannot run.** Four briefs produced about
  60 findings; most concern manifests with no cluster.
- **Growing slices past review capacity.** `benchmark/runner.py` (2,372 lines) and
  `orchestrator/docker_driver.py` (2,051 lines) are too large for one human to review meaningfully.
- **Rules without emitters.** Seventeen of twenty-two policy rules cannot fire in Stage 1.

### START

- **A live-evidence rule:** no new feature slice until the previous milestone has one recorded run on
  a real runtime, with the output committed.
- **A real remote and real CI.** `origin` is a local bundle file. A private remote plus the existing
  workflow costs an hour and removes single-disk risk.
- **A slice budget:** 400 changed lines per slice; larger work is split.
- **One human-readable run log** per live run under `docs/`, replacing most status prose.
- **Reviewer prompts that demand a reproducer.** Findings labelled confirmed without execution should
  be rejected.

### KEEP

- I10 honesty clamps in code (`runtime_verified=False` enforced in `benchmark/runner.py:2135-2137`).
- Worktree protocol and explicit staging.
- Fail-closed defaults and the dirfd-pinned packager.
- Cross-model review for security-critical merges, limited to code that runs.

### Documentation tax

Bilingual documents and `tests/test_traceability.py` are cheap individually but push every doc change
through a structural test. Recommendation: English for anything an agent must read; Finnish only for
the owner's own notes; keep traceability for invariants and decisions only.

---

## 6. Tiered Backlog and Fastest Honest Path

### P0 — Safe Disposable VM Launch Gate

1. FBL-03: run the stack inside the Incus VM; update `docs/testing.md`.
2. FBL-06: self-terminating PID 1.
3. Fill `sensor/gvisor/pinned.json` from an approved release (already tracked; listed for ordering).
4. Record Docker version in the VM; require a release with the internal-network DNS fix.

### P1 — Controlled Personal Workstation Gate

1. FBL-01: sequence-number cursor and gap event.
2. FBL-02: return-code check and honest metric label.
3. FBL-04: read-only mount allowlist and `extra_docker_args` validation.
4. FBL-05: workspace size poll, `--cpus`.
5. Qwen RT-02: wire the baseline tests.

### P2 — Polish after first live proof

FBL-07, FBL-08, FBL-09, FBL-10, Qwen RT-06, registry torn-tail tolerance, golden I/O oracle for the
benchmark, split of the two largest modules.

### P3 / PARKED — do not build now

HA Postgres, Cosign/SLSA, multi-tenant GPU isolation, SOC drills, full D40 erasure, Kubernetes
operator, cross-node clock fencing, authenticated approvers, tamper-evident audit chains, and every
Stage-2 finding in the internal briefs.

### Fastest honest path (about ten working evenings)

| Day | Step | Exit evidence |
|---|---|---|
| 1 | Create VM, snapshot, install Docker inside it | `tools/incus_lab.sh status` output saved |
| 2 | P0 fixes; run the existing six E2E scenarios inside the VM | Six results, recorded |
| 3–4 | One real harness, scenario S1, plain `runc` | First real run; list of profile limits that had to change |
| 5 | Install pinned `runsc`; repeat S1 | Wall-clock ratio against `runc` |
| 6–7 | seccheck session on a known canary workload | Events expected versus received, drop counter |
| 8 | P1 fixes FBL-01, FBL-02 | Tier-1 tests for each |
| 9 | Full four-scenario benchmark, one harness, in the VM | Scorecard with real provenance |
| 10 | Write the D1 decision record | One page, with numbers |

**Go** (gVisor plus sensor): real harness completes S1 under `runsc`, slowdown at most 3x, and the
canary run shows zero drops.

**Pivot** (gVisor as isolation only, gateway evidence only): harness works but drops are non-zero and
narrowing trace points does not fix it. Downgrade I4 wording; do not move to Kata for this reason.

**Pivot** (microVM): the harness cannot run under `runsc` after two days of compatibility work.
Accept that sensor evidence is gone and say so.

**Stop:** no real harness completes S1 in the VM under any runtime within the two weeks. Then the
profile, not the runtime, is the problem, and the benchmark design needs rethinking before more code.

---

## 7. Return to Reality — Standing Orders for the AI Team

This section is written to be copied into `AGENTS.md` by the owner. Until it is, treat it as the
auditor's recommendation, not as project law.

### 7.1 The one goal

**One real coding harness completes one real task inside the disposable Incus VM, and the result is
recorded.** Nothing else counts as progress until that has happened once.

Definition of done for the goal:

1. The run happened on a real runtime inside the VM (not `FakeDockerCLI`, not a mock harness).
2. Its command line, exit result, scorecard and wall-clock time are committed as a short run log.
3. The owner watched it or re-ran it personally.

### 7.2 Immediate orders (effective now)

1. **Feature freeze.** No new modules, abstractions, schemas, policy rules or decision records.
   The only permitted code changes are the P0 and P1 items in section 6 and whatever a live run
   proves is broken.
2. **Stage 2 is frozen.** Do not edit, review, test or discuss `k8s/`, `gateway/stage2.py`,
   `gateway/auth_sidecar.py`, `gateway/postgres_store.py` or `gateway/token_review.py`. Findings
   against them go into the parked list unread.
3. **No new Tier-1 tests unless they pin a bug seen in a live run** or one of the P0/P1 fixes.
   A green suite is not evidence that the sandbox works.
4. **Every slice must name the live run it unblocks.** If an agent cannot write that sentence in the
   task card, the slice is not started.
5. **Slice size limit: 400 changed lines, one evening.** Anything larger is split or dropped.
6. **No new documents.** Update the run log and the sprint board only. No new briefs, perspectives,
   agendas or status maps.
7. **No further AI-versus-AI audit rounds** until two live runs exist. Reviews are limited to the diff
   of the slice in hand.
8. **Claims need execution.** An agent may write "works" or "confirmed" only for something it ran, and
   must paste the output. Otherwise it writes "not run".
9. **When a live run fails, fix the smallest thing and re-run.** Do not design a general solution.
   Relax a profile limit before building a mechanism.
10. **When in doubt, stop and ask the owner** with one question, rather than building an option.

### 7.3 How an agent recognises over-engineering in its own work

Stop and hand back if any of these is true:

- The change handles a failure that has never been observed.
- The change serves more than one user, node, tenant or cluster.
- The change adds a fake, simulator or fixture for something that could be run for real in the VM.
- The diff is mostly tests, validation or documentation for code that has never executed live.
- The justification cites a future corporate deployment.
- The agent is on its third iteration of hardening the same function.

### 7.4 What "feasible" looks like

The achievable product for one person is small and still useful:

- A disposable VM as the safety boundary.
- One container per task, no credentials inside, no network except the model gateway.
- A local model behind the gateway with a token budget.
- A reviewed, digest-bound export of the result.
- A four-scenario scorecard comparing harnesses, honestly labelled.

That is already mostly built. It needs to be run, not extended.

### 7.5 Future vision — only after stable ground

These remain valid goals. None may be started until its unlock condition is met.

| Future feature | Unlock condition |
|---|---|
| Syscall sensor as real evidence (seccheck) | D1 spike shows zero drops on a real workload |
| Evidence Barrier as a headline guarantee | A real sensor feeds it in at least ten live runs |
| Second and third harness in the benchmark | First harness has three clean, repeatable live runs |
| Running on the workstation outside the VM | All P1 items closed and twenty live VM runs without a boundary surprise |
| Cloud model routes and response-side DLP | A real need for non-local models exists |
| Kubernetes, Cilium, Postgres (Stage 2) | A second user or a second machine actually exists |
| Signed images, audit chains, authenticated approvals | An organisation asks to adopt it |
| Multi-tenant GPU isolation, SOC procedures, D40 erasure | Never for this PoC; revisit only with a sponsor |

### 7.6 Weekly check for the owner (five minutes)

1. How many live runs happened this week? If zero, nothing else matters.
2. Did any slice exceed 400 lines or touch frozen paths? Revert it.
3. Did the document count grow? Delete or merge.
4. Is the next slice's "unblocks live run" sentence true?

---

## 8. The Missing Piece — Live Rehearsal Runbook (draft)

**Status: untested draft.** The audit scope forbade running Docker or the VM, so nothing below has
been executed. Steps marked *documented* come from existing project files; steps marked *gap* are
not written anywhere in the repository and are the auditor's best fill. The first task for the team
is to run this once and correct it.

Verified by reading only: the image tags below match `DEFAULT_IMAGE` and `DEFAULT_VERIFIER_IMAGE`
(`orchestrator/docker_driver.py:65-66`), and both images build from a Python 3.12 base.

### Step 1 — Host setup, once (*documented*, `docs/testing.md`)

```bash
sudo apt update && sudo apt install -y incus incus-client qemu-system-x86
sudo usermod -aG incus-admin "$USER" && newgrp incus-admin
incus admin init --minimal
bash tools/incus_lab.sh check
```

### Step 2 — Create the VM (*documented*, `tools/incus_lab.sh`)

```bash
bash tools/incus_lab.sh create
bash tools/incus_lab.sh snapshot clean-base
```

### Step 3 — Put the repository and Docker into the VM (*gap*)

```bash
# on the host, from the repository root
git archive --format=tar HEAD | incus exec agent-sandbox-lab -- \
  sh -c 'mkdir -p /root/sandbox && tar -x -C /root/sandbox'

bash tools/incus_lab.sh shell
# inside the VM
apt update && apt install -y docker.io python3 make
exit

bash tools/incus_lab.sh snapshot docker-ready
```

### Step 4 — Build images and run, inside the VM (build lines *documented* in `images/sandbox-base/README.md`)

```bash
bash tools/incus_lab.sh shell
cd /root/sandbox
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier
make check          # same 548 tests, now inside the VM
make test-docker    # the six live end-to-end scenarios
python3 -m orchestrator.cli run --task-id first-live --verify
```

### Step 5 — Record the result

Save the output of the last three commands into one short run log under `docs/` and commit it. This
is the first live evidence the project has.

### Recovery

```bash
bash tools/incus_lab.sh restore docker-ready   # undo anything inside the VM
bash tools/incus_lab.sh destroy                # remove the VM entirely
```

### Known unknowns to resolve on the first attempt

| Question | How it shows up | Likely fix |
|---|---|---|
| VM image has Python 3.12; the host runs 3.14 | `make check` fails inside the VM | Create the VM with a newer image via `--image` |
| State directory defaults to `out/sandbox-state` relative to the working directory | Run artefacts appear under `/root/sandbox/out` | Acceptable; note it in the run log |
| Root inside the VM runs rootful Docker | Driver reports `rootful_unarmed` | Expected and fine; the VM is the boundary |
| This run uses the scripted reference harness and a mock model | Scorecard shows synthetic inputs | Expected; a real harness is the next step |

### What this run does and does not prove

It proves the Stage-1 stack works on a real container runtime behind a VM boundary. It does **not**
prove anything about a real coding harness, about gVisor, or about sensor evidence. Those are days
3 to 7 of the plan in section 6.

### Suggested task card

*Title:* Live rehearsal runbook. *Owner:* one agent, reviewed by the owner in person.
*Scope:* run steps 1 to 5, fix this section where it is wrong, move it to its own page under `docs/`.
*Limit:* documentation and the two P0 fixes only; no other code. *Done when:* a committed run log
exists and the owner has repeated step 4 personally.

---

## 9. Check Also — Existing Projects That Cover Parts of This

**Caveat:** this section comes from the auditor's general knowledge (training cutoff mid-2026), not
from a fresh search or hands-on evaluation. Verify current status, licence and maturity before
relying on any of it.

No single project solves the whole problem. Isolation and the model gateway are largely solved
elsewhere; the export gate and the benchmark are not.

### Isolation runtimes (mature, production track record)

| Project | What it is | Relevance here |
|---|---|---|
| Firecracker | MicroVM monitor used under large serverless platforms | Strongest record for untrusted code; a candidate if D1 pivots |
| gVisor | User-space kernel | Already the D1 target |
| Kata Containers | VM-per-container for Kubernetes | The current D1 alternative; gives no syscall sensor |

### Agent sandbox products built on those

| Project | What it is | Relevance here |
|---|---|---|
| E2B | Open-source, self-hostable, Firecracker-based sandboxes for AI agents | Closest match to the container-per-task layer |
| kubernetes-sigs agent-sandbox | Kubernetes project for agent workloads on gVisor or Kata | Roughly what Stage 2 hand-builds; was young at the auditor's cutoff |
| Docker agent sandboxes | MicroVM-backed sandboxes for coding agents on a workstation | Matches the Stage-1 workstation use case |
| Daytona, Modal, Cloudflare, Vercel sandboxes | Hosted sandbox services | Less relevant if everything must stay local |
| Anthropic sandbox-runtime; built-in sandboxes in Claude Code and Codex CLI | OS-level filesystem and network restrictions for a harness | Lightweight option for the harness's own tool calls |

### Model gateway

| Project | What it is | Relevance here |
|---|---|---|
| LiteLLM and similar proxies | Virtual keys, per-key budgets, rate limits, logging | Overlaps heavily with `gateway/server.py` |

### What none of them provide

- A reviewed, digest-bound export gate for what leaves the sandbox.
- A scorecard comparing harness behaviour under containment.
- An equivalent of the Evidence Barrier. The auditor knows of none; whether that means it is novel
  or that nobody found it worth building is unknown.
- Trustworthy output. These tools contain an agent; they do not make its work correct. Human review
  remains necessary.

### Recommendation

1. Do the live rehearsal in section 8 first. One real run of the existing stack shows which parts
   are worth keeping.
2. Then evaluate replacing the isolation layer (E2B or Docker's sandbox) and the gateway (LiteLLM).
   This could remove several thousand lines maintained by one person.
3. Keep investing in the two parts nobody else offers: the export gate and the benchmark.

This evaluation is a P2 item. It must not delay the first live run.
