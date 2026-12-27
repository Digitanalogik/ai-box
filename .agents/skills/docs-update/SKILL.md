---
name: docs-update
description: >-
  Owner command "DOC!": bring README.md, docs/ROADMAP.md and the Finnish guides
  in docs/fi/ in line with what the project is today, together with every page
  that contradicts them. Takes each number from its study, runs make check and
  commits. Gives no right to merge, push or tag.
---

# Bring the documents up to date (`DOC!`)

Use this skill when Tatu says **`DOC!`**. It asks for the README, the roadmap and the Finnish guides, which you leave alone otherwise. It gives no right to merge, push or tag. That takes `GO!` or Tatu's own words.

## 1. Find what is out of date

```bash
for f in README.md docs/ROADMAP.md docs/fi/*.md; do git log -1 --format="%as %h $f" -- "$f"; done
```

Read the [changelog](../../../CHANGELOG.md) from the oldest of these dates on, and the studies that it links.

## 2. Update

| Page | What has to be right |
|---|---|
| [README](../../../README.md) | Results, the next series, known gaps, commands |
| [Roadmap](../../../docs/ROADMAP.md) | Where we are, the largest gaps, open questions, finished rows |
| [Finnish index](../../../docs/fi/README.md) | One line for each page |
| [ESITTELY](../../../docs/fi/ESITTELY.md) | What happens to a task, what was measured, what is missing |
| [TIETOTURVA-YHTEENVETO](../../../docs/fi/TIETOTURVA-YHTEENVETO.md) | The same limits and gaps as in [SECURITY.md](../../../SECURITY.md) |
| [HARNESS-BENCHMARK](../../../docs/fi/HARNESS-BENCHMARK.md) | Tasks, limits and results of the series |
| [KAAVIOT](../../../docs/fi/KAAVIOT.md), [QUICKSTART-LIVE](../../../docs/fi/QUICKSTART-LIVE.md), [AI-JOHTAMINEN](../../../docs/fi/AI-JOHTAMINEN.md) | Diagrams, commands and rules as they are today |

- A guide describes today. Replace the old sentence instead of adding a dated one.
- Never rewrite a page with a date in its name, a study or an ADR. They record what was true then.
- Take every number from its study, and link the study.
- Write for somebody who has not followed the project. The Finnish pages say the same as the English ones, in plain Finnish.
- If another page contradicts what you write, correct it too.
- Write about a security gap only what Tatu has agreed to publish.

## 3. Check and commit

```bash
make check                       # also finds broken links and an overfull start-up reading
git add -- <the pages you changed>
git diff --cached --check
git commit -m "[Docs] <what is new in them>"
```

Report what changed on each page, and what is still out of date and why.
