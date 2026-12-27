# How we work together

Tatu leads, and four AI developers build and review. The rules are in [AGENTS.md](../AGENTS.md). This page shows the way of a slice from start to merge.

## Who does what best

| Developer | Give them | Keep in mind |
|---|---|---|
| **Gemini 4 Neon** (Antigravity) | Changes across several parts, integration, documents, pictures | Its security-critical work needs review like any other |
| **Claude Opus 5.6** (Claude Code) | Gateway, isolation, sensor, hard debugging, deep review | Save its credits for this. Claude Code is also a benchmark subject, so another family reviews that adapter. |
| **ChatGPT 6.3 Astra** (Codex) | Threat-model review, contracts, short reproducers | It checks well whether the code does what it says. In the last two reviews it could not search for ways around the protection, and said so. |
| **Qwen4-35B-A3B** (Cline) | One well-described module with exact paths | Needs concrete tests in the brief, and a review |

**Every tool has to load the same rules.** All four get `AGENTS.md`: Claude Code through the import in `CLAUDE.md`, the others directly. The skills are in `.agents/skills/`, where Codex, Antigravity and Cline find them. Claude Code looks only in `.claude/skills/`, where small files point to the same source.

## A slice in five steps

### 1. Brief

Three lines are enough: the roadmap row with the paths, the run that the slice makes possible, and the kind of review it needs. Tatu assigns it.

```text
M3.21 · tools/bench_series.py, tests/test_bench_series.py
Run: the report of lb-dry4 gives one verdict for each attempt.
Review: check
```

- **Check:** does it do what it says? The reviewer runs it, recomputes the numbers and compares the documents.
- **Attack:** can something get around it? The reviewer tries, and writes down every way they tried. Changes to the gateway, the isolation, the sensor, the export or the verifier need this one. A clean check does not replace it.

### 2. Build

```bash
python3 -B tools/wt.py create <slice>   # ../ai-box-<slice> on feat/<slice>
```

Edit only the paths in the brief. Run `make check`, the tests of the part, and one short unmocked test, `make test-docker` or a live command. Commit, and write the [handoff](../.agents/skills/slice-handoff/SKILL.md).

### 3. Review

One other model reads the worktree without changing it and follows the [rubric](../.agents/skills/ai-box-review/SKILL.md). It says whether it was a check or an attack, what it covered and what it did not, and shows its own unmocked proof. Only `CRITICAL` and `HIGH` findings block.

### 4. Fix once

One commit answers the findings. What is still disputed goes to Tatu.

### 5. `GO!`

After an `APPROVE` or a decision by Tatu, and only when Tatu says `GO!`, the [integration skill](../.agents/skills/slice-integrate/SKILL.md) merges with `--no-ff`, removes the worktree, updates the roadmap and the changelog, and pushes. The slice is finished when CI is green for that commit on `master`.

## `DOC!`

When Tatu says `DOC!`, the [documentation skill](../.agents/skills/docs-update/SKILL.md) brings the README, the roadmap and the Finnish guides in line with what the project is today. It gives no right to merge, push or tag.

## A release

1. The changelog has a heading for the version, and the roadmap names it under "Where we are".
2. `make check` and CI are green for the commit, and the Docker tests ran if runtime code changed.
3. Tatu creates the tag. A tag is never moved.
4. A measured series runs from the published tag, in its own checkout.
