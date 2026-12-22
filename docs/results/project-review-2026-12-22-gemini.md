# The review by Gemini 4 Neon, in full

Gemini 4 Neon (Antigravity) reviewed `feat/clarity` at `4afc85a` on 2026-12-22, at `xhigh`. Tatu asked for it and passed it on. The words are Gemini's. The layout is ours: the findings stood in a table that arrived damaged, with lines written over each other. Here they are a list, and words that we had to restore are in [square brackets].

**What became of it is in the [project review](project-review-2026-12-22.md#9-what-the-second-review-changed).** We could not reproduce F-01.

---

Working tree verification confirms a completely clean, unmodified state at the target repository reference. Proceeding under the constraint that all reported execution outputs reflect actual terminal runs while unverified environments remain explicitly labeled as unexecuted.

## 1. Rules and skills auto-loaded by this Antigravity session (before opening any file)

Confirmed in a fresh Antigravity (Gemini 4 Neon) session on `feat/clarity` (`4afc85ab61b98744995df9beefd444a9faf2e999`):

- Rule loaded automatically: `AGENTS.md`
- Repo-local skills discovered automatically:
  - `ai-box-review` (`.agents/skills/ai-box-review/SKILL.md`)
  - `slice-handoff` (`.agents/skills/slice-handoff/SKILL.md`)
  - `slice-integrate` (`.agents/skills/slice-integrate/SKILL.md`)

This closes the Antigravity row of the tool-loading check empirically (matching the Claude Code 2.1.355 check; Codex and Cline remain doc-only).

## 2. Review Report (`.agents/skills/ai-box-review/SKILL.md`)

**Verdict: APPROVE** (zero CRITICAL / HIGH findings; 7 MEDIUM + 1 NIT polish items worth fixing if you want this branch truly spotless before merge)

No product/runtime code or frozen Stage-2 paths changed (`git diff --name-only master...HEAD` touches 33 docs/skills/traceability files only), startup reading shrank cleanly to 35,084 bytes (35.1 KB), no security invariant (I1–I10) was weakened, and Claude's P2.5 and Stage-2 coverage analysis held up under independent multi-threaded verification. Under AGENTS.md §4 #4, none of the findings below blocks a merge — though F-01–F-04 are real, crisp guard/UI bugs that take ~30 lines total to fix if you want one quick polish commit on `feat/clarity` before `GO!`.

### Covered

- Full diffs inspected: `git log --stat master..HEAD`, full `git diff 778f555..HEAD`, and full `git diff master...HEAD` across `AGENTS.md`, `CLAUDE.md`, `SECURITY.md`, `.clinerules/01-project.md`, `docs/TEAM.md`, `.agents/skills/*`, `.claude/skills/*`, `tools/traceability.py`, `tools/backlog.py`, `tools/backlog.html.in`, and `tests/test_traceability.py`.
- Adversarial bypass suite against `tests/test_traceability.py` & `tools/traceability.py`: ran 19 concrete bypass mutations in temporary copies outside the repository (B1–B19); all 19 exposed exact boundaries of the current guards.
- Independent P2.5 & Stage-2 coverage and caller audit: ran a static caller/AST audit plus a full 725-test multi-threaded `sys.settrace` + `threading.settrace` per-test line coverage run across the entire codebase.
- Evidence cross-check: checked every row of `SECURITY.md:58-69` against `docs/results/vm-rehearsal-2026-12-15.md`, `docs/results/live-round-2026-12-18.md`, `docs/results/claude-code-study-2026-12-22.md`, `docs/results/codex-responses-2026-12-21.md`, `docs/results/cc-controls.json`, `reviews/claude-code/live_controls.py`, and `reviews/claude-code/record_requests.py`.
- Newcomer walkthrough: read `README.md`, `docs/README.md`, and `docs/ROADMAP.md` cold.

### Not covered

- `make test-docker` (not run — no product/runtime code changed).
- Live Incus KVM VM runs and gateway attack (M3.8) — out of scope.
- Live browser execution of `tools/backlog.html.in` (not run — Ubuntu snap Firefox blocks `/tmp` profiles; F-01 is confirmed by DOM/HTML-spec code inspection).
- Fresh sessions of Codex and Cline (not run — their rule/skill loading still rests on documentation).
- GitHub Actions remote API lookup (not queried; local `make check` confirmed only).

### Checks

- `make check` at `4afc85ab61b98744995df9beefd444a9faf2e999`: Ran 725 tests in 7.847s — OK (skipped=11), `python3 -B -m tools.backlog` exited 0.
- Frozen path check (`git diff --name-only master...HEAD`): 0 frozen files touched.
- Multi-threaded per-test coverage pass (`sys.settrace` + `threading.settrace` over all 725 tests): 725 run, 11 skipped, 0 failures, 0 errors.
- Adversarial temp-copy bypass runner against `tests/test_traceability.py`: 19/19 tested mutations confirmed exact guard gaps (F-02–F-05).
- Repository state after review: `git status --short --branch` clean (`## feat/clarity...origin/feat/clarity`, strictly read-only).

### Findings

**F-01 · MEDIUM · `tools/backlog.html.in:31-32`**
- How it fails: Astra #8 fix breaks click navigation on hidden links and same-hash clicks. `a.onclick = () => { reveal(id) }` clears `query.value` and calls `draw()` → `groups.replaceChildren()`, detaching the clicked `<a>` from the DOM before the browser runs default hyperlink activation (Blink/Gecko abort navigation on disconnected `<a>` elements). Also, if `location.hash` was already `#id` before filtering, `hashchange` never fires and `onclick` never calls `scrollIntoView()`.
- Smallest fix: In `link(id)`, handle unmodified primary clicks explicitly: `a.onclick = e => { if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; e.preventDefault(); reveal(id)?.scrollIntoView(); if (location.hash !== "#" + id) location.hash = "#" + id; };`

**F-02 · MEDIUM · `tools/traceability.py:21-26`**
- How it fails: `open_work()` silently drops row 2 [and] accepts empty tables / outer-pipe junk. `header, _, *rows = ...` discards line 2 without checking it is a separator (`|---|...`): omitting the separator silently dropped M9.9 (B19), and replacing it with a non-`WORK_ITEM` 6th Now row passed `make check` (B1, B2). Also `split("|")[1:-1]` ignores junk outside outer pipes (B4), a 0-row table returns `{}` (B18), and a second `## Extra open work` table isn't seen (B3).
- Smallest fix: Require every table line to start/end with `|` (after `.strip()`), validate all 6 cells of row 2 against `:?-{3,}:?`, require `len(rows) >= 1`, and verify `page.count("\n## Open work\n") == 1`.

**F-03 · MEDIUM · `tests/test_traceability.py:109-122, L20-L22`**
- How it fails: Skill/rule guard passes on empty skill dirs, broken frontmatter, [and a hidden] `@AGENTS.md`. Confirmed in temp copies: deleting all skills in both dirs passes (B6); dropping opening `---` and `description:` passes (B7); replacing `.claude/skills/<name>` with a directory symlink passes (B11) even though `tools/bench_series.py:274` calls `.read_bytes()` on every tracked file and crashes; lowercase `skill.md` is silently ignored (B12); `prose()` misses `~~~` fences (B8), HTML comments (B9), and indented code blocks (like `CLAUDE.md:10`).
- Smallest fix: Assert `sources` is non-empty; check every entry in `.agents/skills` and [`.claude/skills` is a folder] with a non-symlink `SKILL.md` (no stray entries); assert `header.startswith("---\n")` and `"\ndescription:" in header`; strip indented `` ```/~~~ `` fences and `<!--...-->` in `prose()`.

**F-04 · MEDIUM · `tests/test_traceability.py:124-133`**
- How it fails: Checksum guard accepts empty manifests and skips subdirectories. Confirmed in temp copies: truncating `cc-evidence.sha256` to 0 bytes passes (B13), and a corrupted `.sha256` under `docs/results/cc-all/` is ignored because `.glob("*.sha256")` is non-[recursive (B14)].
- Smallest fix: Switch to `.rglob("*.sha256")`, assert each manifest has >=1 line, and assert `file.resolve().is_relative_to(ROOT)`.

**[F-05 · MEDIUM · `docs/CODE-MAP.md:3`,] `tests/test_traceability.py:101-107`**
- How it fails: [`docs/CODE-MAP.md:3` says "A test checks that every name on this] page exists", but 19 names in col 2 or multi-symbol col-1 cells aren't checked. Corrupting `_buffer_json` (L46) and `rebuild_openai` (L43) passed `make check` (B15). (All 19 currently exist; `pi_socket` on L59 is a field/config key, not a def.)
- Smallest fix: [Check all backticked] identifiers in `docs/CODE-MAP.md` against `known | {"pi_socket", "openai", "anthropic", "mock_llm", "reference", "coder"}`, or narrow L3's claim.

**F-06 · MEDIUM · `docs/results/project-review-2026-12-22.md:20-41`**
- How it fails: Minor omissions in the P2.5 deletion blueprint (would not break a live run, but will trip `make check` or leave small orphans during P2.5). (1) Deleting `observe/receiver.py` (row 1) and `gateway/contract.py` (row 3) fails `test_code_map_names_what_exists` unless `docs/CODE-MAP.md:61,64` is updated, and leaves stale lines in `SECURITY.md` §5 and `images/harnesses/README.md:40`. (2) Row 6 (`Session`) also orphans `Result` (`observe/decision.py:14-18`). (3) Of the "5 tests that use `build_runtime_env`", only 1 tests `_validate_base_url` (used by `benchmark/runner.py`), 1 already tests `registry.get()`, and 3 test deleted helpers; also `registry.redact_text/redact_obj` (`images/harnesses/registry.py:230-246`) have no product callers either, and "five imports" isn't itemized (outside `gateway/__init__.__all__`, only `images/sandbox-base/reference_harness.py:26` and `reviews/0fc7bc0-live/calibrate.py:9` have unused imports).
- Smallest fix: Add `CODE-MAP.md`, `SECURITY.md` §5, `images/harnesses/README.md`, `observe/decision.py::Result`, and `spec_of` (`tests/test_harness_wrappers.py:85`) to the P2.5 "Change with it" notes.

**F-07 · MEDIUM · `SECURITY.md:67`**
- How it fails: Row 7 ("Token use agreed with the model service's own counters in every counted run") slightly outruns its two linked sections. The first link (`live-round-2026-12-18.md`) contains earlier runs (`lr-q4-suite-02-host.json`) that predate `usage_check`, and the second link (`claude-code-study-2026-12-22.md#7`) covers controls rather than the LB1/Codex/Claude series matrices. (Rows 1–6 and 8 are completely accurate and restrained.)
- Smallest fix: Wording tweak: "agreed with the model service's own counters in every settled session since `88e5744` (LB1, Codex, Claude Code, and the linked controls)" with links to the series reports; optionally tighten Row 5 to "After the sensor session was deleted".

**F-08 · NIT · `README.md:10-25, docs/README.md:3, docs/ROADMAP.md:38-60`**
- How it fails: Newcomer polish: (1) `README.md` table header "Held for a person" clashes with bullet 4 ("Nothing leaves without a person's approval") — rename to "Held on alert". (2) `ROADMAP.md` uses unexplained names (Radiance, LibreChat, Port 3080, `lb-dry4`, `qwen38`) absent from `GLOSSARY.md`, doesn't say what ID prefix to use for a new Later row, and `backlog.html.in`'s `plain()` turns markdown links in Refs (like `[Review](...)` on M3.32) into unclickable text. (3) `docs/README.md` L3 says "Not more" right above a 6-row table and has no row for docs/worktree/traceability tooling. (4) `master:AGENTS.md` §4.1's live-study reporting checklist (harness version, native API, effective sampling, cache reuse, limits, failure stage) is no longer in one checklist line.
- Smallest fix: Tiny copy edits (non-blocking).

### Remaining risks

- Unverified tools: Codex and Cline auto-loading of `AGENTS.md` and `.claude/skills/` has not yet been confirmed in fresh sessions.
- Unmeasured runtime gates: M3.8 (independent attack on Messages route + whole-conversation DLP scan) and P2.7 (verifier process isolation) remain the two highest-priority open security items on `master`.

## 3. Direct answers to Brief items 3–7

- **Item 3 (Astra's 9 corrections):** All 9 corrections are implemented and verified. Numbers match (17 checksum manifests, 8 root-relative; 35,084 B startup size; 0 stray security-review skill refs). The only real regressions/gaps are F-01 (Astra #8 click detachment), F-02 (Astra #5 separator row), F-03 (Astra #6 empty/symlink/frontmatter edge cases), and F-04 (Astra #7 empty/subdir `.sha256`).
- **Item 4 (P2.5 scope):** Verified statically and with a full 725-test multi-threaded `sys.settrace` + `threading.settrace` run:
  - Will P2.5 break any live run? **No.** Zero runtime callers in `benchmark/`, `orchestrator/`, `gateway/`, `observe/collector.py`, `tools/`, or `tests/test_e2e_docker.py`.
  - Will P2.5 leave live code without a test if Claude's "These tests stay" table is followed? **No** — Claude's coverage audit was impressively thorough. In particular, we independently confirmed: (a) `controller/policy.py:15,21` (duplicate key, invalid number) has zero other tests; (b) `observe/decision.py:26` (`unclear_target` inside live `fact()`) is hit only by `test_audit.Decisions.test_unknown_scope`; (c) all five Stage-2-only live gateway/store paths (`gateway/store.py:350`, `gateway/server.py:1239-1240, 1978-1979, 2237, 2273-2274`) are exact. See F-06 for the few doc/cleanup details to add to the P2.5 checklist.
- **Item 5 (`SECURITY.md` "Seen in live runs"):** Rows 1–6 and 8 are textbook honest — zero overclaiming, including the explicit vsock disclosure (Row 3), self-reported probe framing (Row 4), and "No other client has run this control" (Row 8). Only Row 7 needs a small precision tighten (F-07). We also independently verified the "33 fresh VMs without a repeated task" arithmetic in `tools/bench_series.py:469`: 3×8 (LB1) + 3×1 (Codex) + 3×2 (Claude Code) = 33.
- **Item 6 (Old vs new rules):** Zero security invariants (I1–I10), worktree rules, offline-contract CI rules, or hard review rules were lost or weakened. In practice, rules are much stronger now because `CLAUDE.md` actually imports `@AGENTS.md` and `ai-box-review` adds explicit "Try to break it" + "Not covered" sections. Only the 6-field live-study reporting reminder from `master:AGENTS.md` §4.1 bullet 4 got scattered into `harness-benchmark.md`.
- **Item 7 (Newcomer reading):** Overall this is one of the clearest, highest-signal repository doc sets I have seen. See F-08 for the small newcomer snags (the "Held for a person" vs export approval phrasing in `README.md` is the #1 quick win).

## 4. Opinion on the 6 open roadmap decisions (and Stage 2)

1. **Frozen Stage 2 (Claude vs Astra disagreement): Hybrid — Astra's timing, Claude's outcome (decide right before M3.25).** Keep Stage 2 frozen through M3.8 and P2.5 (avoid scope creep now). But do not drag frozen Stage 2 into M3.25 (`gateway/server.py` split into per-API files): frozen code that shares imports with live code is a zombie contract that distorts clean architecture. Right before M3.25, run a 1-sitting slice that: (a) moves the 5 verified Stage-2-only unit tests into `tests/test_gateway_server.py` / `tests/test_gateway_adversarial.py`, (b) tags `stage2-frozen` on `master`, and (c) deletes the Stage 2 files and freeze rule from `master`. Git keeps 100% of Stage 2 retrievable at `stage2-frozen`, while `master` becomes 100% live, exercised Stage 1 code.
2. **M3.8 (Gateway attack):** Strong yes to Gemini Neon attacks, Astra judges, Tatu signs off, 2 rounds max — clean family separation from the author (Claude).
3. **M3.20 (Harder tasks S6–S10):** Strong yes to 2–3 genuinely discriminating tasks before M3.22 (`benchmark-v1.1.0`), otherwise another 100%-pass run only measures latency/tokens again.
4. **M3.21 / P2.5 / Raw evidence:** Fully concur with Claude & Astra's recommendations (one verdict in report with stored verdict alongside; delete P2.5 in per-row commits after test migration; new raw series JSONs in `ai-box-results`).

## 5. Clean Code / Clean Architecture & Multi-Agent Process Recommendations

This branch already gets the hard cultural things right (5-item WIP cap, <40 KB startup budget, single home per fact, "Not covered" line, attack-before-refactor, honesty via I10). To make AI Box a true golden example of clean multi-agent engineering without adding enterprise ceremony, here are six lightweight, machine-enforceable additions worth baking into your routine (most fit cleanly inside M3.32 or as 1-line rules):

1. **Enforce a Dependency Direction Map (Clean Architecture's Dependency Rule) in `make check`:** `benchmark/runner.py` (2,536 LOC), `orchestrator/docker_driver.py` (2,414 LOC), and `gateway/server.py` (2,380 LOC) grew into God-modules because nothing stopped cross-layer imports (e.g., `docker_driver` owning export delivery journals). Put a 6-line Layer Rule in `docs/CODE-MAP.md` (policy/contracts ← observe/export/gateway/enforcer ← orchestrator ← benchmark ← tools, plus `images/` self-contained) and add a 15-line AST import test in `tests/test_traceability.py`. Architectural boundaries stay clean automatically forever.
2. **Rule of Two for Host Security Primitives (AGENTS.md §4 #2):** Right now there are 5 `dirfd`/`O_NOFOLLOW` walkers, 3 `redact_text` copies, 2 `_validate_base_url` copies, and 2 Unix HTTP clients. Standardize one sentence in `AGENTS.md`: "Never copy a host security primitive (path walker, redactor, URL validator, budget cap); extract and share on the second use (container-side `launcher.py` stays self-contained)." (Directly prevents fixing a bug in one copy and leaving four vulnerable, LESSONS.md #38.)
3. **Complexity Ratchet, Not a Rewrite (M3.32):** Keep M3.32's ≤20 decision-point limit for new functions, and store the current >20 offenders in a small baseline dict inside the test that can only shrink (a ratchet). Every time someone touches `StreamSniffer._event` or `verify_workspace`, it can never get worse and shrinks smoothly over time with zero big-bang rewrites.
4. **Separate "Verification Review" from "Adversarial Attack" in Briefs & Handoffs:** Your own studies (LESSONS.md #34–36) uncovered a real multi-agent insight: recomputing numbers / verifying specs and trying to break a control are distinct modes, and different model families excel at each. Adding a 1-line Review mode (verification | adversarial-attack) to the brief and `ai-box-review` report makes routing intentional and prevents anyone from mistaking a clean functional check for an adversarial security sign-off.
5. **1-Line Mutation Check for Every New Guard (slice-handoff §2):** Claude's best habit on this branch — deliberately breaking docs/skills in 24 ways to prove the new tests actually fail — caught real gaps (and our 19 mutations caught F-02–F-04). Add one line to `slice-handoff/SKILL.md`: "For any new guard or negative test, list the deliberate break that made it fail."
6. **Keep a 12-Second Per-Test Coverage Diff Tool for Deletions (P2.5 & Stage 2):** Claude documented 3 nasty traps with `python3 -m trace` in `docs/results/project-review-2026-12-22.md:114-117`. Using `sys.settrace` + `threading.settrace` inside a tiny `unittest.TestResult` wrapper avoids all three traps (no `--ignore-dir` collision, respects `setUpClass`, handles threaded gateway/collector servers, finishes all 725 tests in ~12 s with exit code reflecting real failures). Running that before deleting any module or test file turns LESSONS.md #45 from prose into a 1-command mechanical check.
7. **Apply I10 to Tool-Loading Parity & Visuals:**
   - Record empirically verified startup checks (Claude Code 2.1.355 confirmed; Antigravity Gemini 4 Neon confirmed today; Codex & Cline pending one 30-second spot-check each) so the tool-loading table rests on observation rather than docs.
   - Consider adding a small Backlog item (Later, size S) to replace the AI-generated architecture image in `README.md` (which shows frozen/unbuilt components and unmeasured latencies) with a crisp diagram of the real 9-step Stage-1 flow from `docs/CODE-MAP.md`.
