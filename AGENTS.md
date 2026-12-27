# AI Box: rules for everyone who works here

The single source of truth for people and for all AI developers. Codex, Antigravity and Cline load this file themselves, Claude Code through the import in [CLAUDE.md](CLAUDE.md).

**Before you start,** read this page, [SECURITY.md](SECURITY.md), your row in the [roadmap](docs/ROADMAP.md), and the line for your change in the [documentation map](docs/README.md). The map names the code and the test, too.

---

## 1. Team and review

| Who | Role |
|---|---|
| **Tatu** (owner) | Decides architecture and priorities, assigns slices, merges to `master` (`--no-ff`), signs off security, tags releases, settles disagreements |
| **Gemini 4 Neon** (Antigravity) | Architect and integrator: cross-cutting slices, integration checks, documents, pictures |
| **Claude Opus 5.6** (Claude Code) | Systems and security: gateway, attestation, sensor, runtime debugging, deep review |
| **ChatGPT 6.3 Astra** (Codex) | Adversarial auditor: threat-model review, contracts, short reproducers (`<=150 LOC`) against real code |
| **Qwen4-35B-A3B** (Cline) | Scoped modules with clear file boundaries: export, command line, fixtures, tooling |

**No model approves its own security-critical code.** A routine slice has one builder and one adversarial reviewer, who is another model and uses the [review rubric](.agents/skills/ai-box-review/SKILL.md). All four models together only at major milestones. [docs/TEAM.md](docs/TEAM.md) shows the way of a slice from start to merge.

---

## 2. Worktrees

Everybody works in one local Git repository, each slice in its own worktree next to it, created from a green `master`:

```bash
python3 -B tools/wt.py create my-slice   # -> ../ai-box-my-slice on feat/my-slice
python3 -B tools/wt.py list
python3 -B tools/wt.py check my-slice    # clean, linear, no whitespace errors
python3 -B tools/wt.py remove my-slice   # after the merge
```

1. Check where you are before you edit: `git rev-parse --show-toplevel`, `git branch --show-current`, `git status --short --branch`.
2. Edit **only** the paths named in the [brief](docs/TEAM.md#1-brief) of your slice. Never edit `master`, other worktrees, `.git/config`, hooks or unrelated modules.
3. If a shared contract (`contracts/`, `policy/`) has to change, stop and propose a minimal commit on `master` to Tatu first.
4. Run `make check` before the handoff, and the Docker tests when you touched runtime code.
5. Stage files by name (`git add -- <files>`), run `git diff --cached --check`, commit with a prefix such as `[M3.21]`, and follow the [handoff checklist](.agents/skills/slice-handoff/SKILL.md).

> **Trust boundary.** Worktrees share `.git` and your user account. They are for trusted agents that build the sandbox. Never point an untrusted or benchmarked agent at one. Those run only inside the sandbox.

### Offline contracts

Report the local `make check`, the cross-model review and GitHub Actions separately. Local commits can go to review before they are published. CI is pending until the push, and while it runs. None of this gives the right to push or merge.

After a push, look up the branch's own `push` run of `.github/workflows/ci.yml` for the exact branch and full SHA ([how](docs/testing.md#offline-contracts)). After an authorized integration, do the same for the final `master` SHA, even if its last commit only changes documents. A `pull_request` run checks another commit and does not count. If a pull request has a merge commit, check that one separately.

Report the full SHA, run URL, `status` and `conclusion`. Say so if a run is missing, inaccessible or cancelled. Work is complete only when the required run is `completed` and `success` and the other gates pass.

---

## 3. Ten Non-Negotiable Cybersecurity Invariants

1. **I1 · Zero real provider keys inside the sandbox:** Stage 1 uses single-run revocable virtual keys (`sk-sbx-...`) unconditionally redacted by the gateway; Stage 2 supports UID-isolated Auth Sidecars (`JWT` outside agent container).
2. **I2 · Untrusted output never drives security decisions:** Agent `stdout` (`trust: "self-reported"`) is diagnostic only.
3. **I3 · External pre-key isolation attestation:** Verify mounts (including `/proc/*` read-only masks), caps `0`, `NoNewPrivs=1`, `Seccomp=2`, UID, and IPv4+IPv6 routes externally before agent execution.
4. **I4 · Evidence Barrier:** Require Collector clearance before upstream dispatch and therefore before the first response byte for both JSON and SSE. Unavailable monitoring fails closed (`503`).
5. **I5 · Strict input & budget validation:** Reject negative/zero/bool/float `max_tokens`, unknown fields, duplicate JSON keys, oversized bodies, and provider-side fetch/MCP tools.
6. **I6 · Blocking DLP & zero silent failover:** Verified secret patterns block by default; unavailable local AI backend fails closed rather than routing to cloud.
7. **I7 · Strict 3-schema separation & least-privilege enforcer:** Keep `sandbox.audit.v1`, `sandbox.decision.v1`, and `sandbox.action_receipt.v1` distinct (`D56`); Collector and SIEM never hold container/cluster kill rights (`D44`).
8. **I8 · Safe untrusted filesystem handling:** Freeze writers before inspection; use `O_NOFOLLOW` + `dirfd`-pinned reads; reject symlinks, hard links, special files, and ambiguous names.
9. **I9 · Crash-safe fail-closed state:** Storage/queue errors never mask a critical `STOP_AND_QUARANTINE`; `AS-100` requires `>=3` *distinct* high-severity rule families within 120 s (`D25`).
10. **I10 · Honest verification claims:** Never set `runtime_verified=True` or open release gates from synthetic unit tests alone (see [SECURITY.md](SECURITY.md)).

---

## 4. How we work

1. **Stage 1 is active, Stage 2 is frozen.**
   Never relax isolation, telemetry, DLP, budgets or human export approval to admit a client. Run third-party clients only in disposable Incus KVM copies without a network device, with synthetic fixtures and no provider credentials. Tatu owns release tags. A tagged series follows the [protocol](docs/harness-benchmark.md#tagged-comparison). Keep series apart: Codex and Claude Code are opt-in and reported by protocol, and new measurements are never mixed with LB1.
   **Frozen paths:** `k8s/`, `gateway/{stage2,postgres_store,auth_sidecar,token_review}.py` and `tests/test_k8s_manifests.py`. Do not edit them, and do not build the enterprise ideas parked with them (P3). Do not hold up Stage 1 with enterprise hypotheticals.
2. **Small slices with a purpose.**
   A slice fits into one review sitting. There is no hard limit, but explain the scope in the handoff above 500 net lines of product code. The brief names the roadmap row or the observed live failure, the paths, and the exact run the slice enables. Pilot S1 before a suite. Keep pilots apart from tagged evidence. Delete or reuse before you add. Never copy security code of the host, such as a path walker, a redactor, a URL check or a budget limit: share it when a second place needs it. `launcher.py` runs in the container and stays self-contained.
3. **Two agents, two rounds.**
   Only `CRITICAL` and `HIGH` findings block a merge. After one fix commit, whatever is still disputed goes to Tatu. Never write code to appease a reviewer.
4. **Check at real boundaries, once.**
   Validate untrusted data where it enters: HTTP, command line, container files. No type checks for trusted internal calls, such as `type(x) is not bool`. A finding is `CRITICAL` or `HIGH` only if an untrusted repository, prompt or client in the sandbox can (a) reach or harm the host or the home network, (b) get real or planted secrets or `sk-sbx-*` keys past the gateway, (c) smuggle files, symlinks or sleeping hooks past `attest`, `diff_gate`, `packager` or `verifier`, (d) get around token or time budgets or crash and quarantine recovery, or (e) fake `runtime_verified` or `TRUSTWORTHY_CLEAN`.
5. **No unmocked proof, no merge.**
   Mocked unit tests are necessary and never sufficient. Every handoff and every `APPROVE` on runtime, gateway, export or runner code contains the output of a short (`<=50 LOC`) unmocked test across modules, of `make test-docker` or of a live VM command. Write "confirmed" only for commands you ran, otherwise "not run". Report passed tests, readiness for review and human approval separately.
6. **One tracker, one home for each fact.**
   Open work stands only in [docs/ROADMAP.md](docs/ROADMAP.md). [docs/README.md](docs/README.md#where-a-fact-belongs) says where everything else belongs. Skip `docs/fi/` and frozen documents unless Tatu asks for them. **`DOC!`** from Tatu asks for the README, the roadmap and `docs/fi/` ([skill](.agents/skills/docs-update/SKILL.md)). Update the guides that your change affects. Publish evidence without secrets or prompts in `docs/results/` and never overwrite an earlier study. New decisions are English ADRs of 40 lines at most in `docs/adr/`.
7. **Stop and ask Tatu one concrete question** if the change handles a failure nobody has observed, serves several users, nodes or clusters, simulates something that could run in the VM, is mostly ceremony around code that never ran live, exceeds the slice, or hardens the same function for the third time. When a live run fails, fix the smallest thing and run it again.

What earlier slices and audits taught us is in [docs/LESSONS.md](docs/LESSONS.md).

---

## 5. Forbidden

- Never run `git add .`, `git reset --hard`, `git clean -fd` or a force-push.
- Never commit real API keys, corporate credentials, raw prompts or transcripts, `.sqlite`/`.db` files, `.bundle`/`.zip` archives or personal host paths.
- Never change [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev), the history from before `v1.0.0`, and do not revive its W02 offline probes.
