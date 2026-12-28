# Changelog

What each version added, for people who use or change AI Box. Numbers and evidence are in the linked studies. Open work is in the [roadmap](docs/ROADMAP.md).

## v1.4.2 · 2026-12-29 · The results of LB3

Documents only. The code is that of `v1.4.0`, which LB3 ran from as `benchmark-v3.0.0`.

**Added**
- The [study of LB3](docs/results/lb3-study-2026-12-28.md), signed off by Tatu on 2026-12-29 (`benchmark-v3.0.0`, 660 tasks with Pi `1.10.0` across seven local models and 22 thinking-level settings, none invalid; 591 solved, 580 clean, 19 h 51 min of agent time, 5.649 kWh of GPU energy), its [recomputed report](docs/results/lb3-report.json), [CSV tables and data guide](docs/results/lb3/README.md), pre-run model check and service checksums, a 44-run random workspace audit, three Finnish PDF reports in [docs/fi/](docs/fi/README.md), two by ChatGPT 6.3 Astra and one by Gemini 4 Carbon, the [interactive report](https://git.viest.in/lb3/), and the [published raw dataset](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb3-v1) (M3.34).
- A [study of cloud models](docs/results/cloud-models-study-2026-12-28.md) and of the vendors' own clients, kept for later, with its [scripts](reviews/cloud-models/README.md). Nothing is implemented, and the tests used scripted stand-ins only, without Docker or a VM. It also says what harder tasks need (M3.37).
- A decision that follows from it: for now, AI Box is for local use only, without cloud platforms or native clients ([ADR-0016](docs/adr/0016-local-only.md)).

**Fixed**
- The study of LB3 compared token counts with the wrong setting in one sentence. The correction is marked, and [section 13](docs/results/lb3-study-2026-12-28.md#13-check-and-correction-2026-12-29) says what a second model checked.
- The report of LB3 came out before M3.21, which `v1.4.1` had announced for before it. A recount changed no verdict and no token count. M3.21 is still open.
- The guides give the times of LB3 as agent time, like the studies. The [glossary](docs/GLOSSARY.md#words) explains agent time and task time.

## v1.4.1 · 2026-12-28 · A second audit before LB3

Documents only. The code is that of `v1.4.0`, and LB3 still runs from `benchmark-v3.0.0`.

- An [audit by ChatGPT 6.3 Astra](docs/results/audit-review-2026-12-27-astra.md), in Finnish. It reproduced the figures of LB2 and checked whether LB3 is ready. It found nothing critical.
- The [plan of LB3](docs/results/lb3-study-plan-2026-12-27.md#12-deviations) now says how missing tasks count. Mistral loads beside the VM once the browser is closed.
- **Known:** the report of a series takes some token counts from a stored copy, and does not check the settings of a cut reply. This is corrected before the report of LB3 (M3.21). The run itself is not affected.

## benchmark-v3.0.0 · 2026-12-28 · LB3, one agent with seven local models

The version that the series runs from, the same commit as `v1.4.0`. It holds the plan, and no results yet.

[Study plan](docs/results/lb3-study-plan-2026-12-27.md) · [How each model is served](docs/results/lb3-model-service-2026-12-27.json) · [Commands](docs/testing.md#lb3)

## v1.4.0 · 2026-12-28 · Several models, each with its own sampling, and the results of LB2

[Study](docs/results/lb2-study-2026-12-24.md) · [Data](docs/results/lb2/README.md) · [All 396 attempts](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb2-v1)

**Added**
- The study of LB2: 396 tasks, none invalid. The clients solve about the same, and differ by factors of 2 to 5 in time, tokens and memory. It shows what went wrong in every failed task, and what we got wrong.
- Two more analyses of the same attempts: [by Gemini 4 Neon](docs/results/lb2-study-2026-12-24-gemini.md), and a [PDF with charts](docs/results/lb2-study-2026-12-24-claude-docs.pdf) made with Claude Docs. Both were compared with the raw attempts, and the [corrections](docs/results/lb2/README.md#three-analyses-of-these-figures) stand beside them.
- `tools/bench_export.py` turns a finished series into CSV files, and `tools/bench_chance.py` shows how much of its result chance alone would give.
- Four more models for the series: Inkling 2 Mini, Muse Glimmer 1.5, Mistral 5 Nano and Swift Qwen4. Qwen4 itself also comes in a second, more finely quantized file, `qwen4-df2-1215` (M3.35, [ADR-0013](docs/adr/0013-sampling-per-model.md)). [gateway/models.py](gateway/models.py) holds the thinking levels and the sampling of each model.
- A series keeps what the agent wrote (M3.33, [ADR-0014](docs/adr/0014-keep-what-the-agent-wrote.md)): the packed workspace of every attempt, each wrong value beside the expected one, and the client's own exit code. `bench_series.py show` prints them, with the change as a diff.
- `probe` takes `--models`, like `plan` and `run`, and finds a model service that cuts replies or the context below what the clients count on. Attempts under such a service do not count.
- The [study plan of LB3](docs/results/lb3-study-plan-2026-12-27.md): Pi with seven local models. It says before the run which 28 comparisons count, and how often chance alone would make one look clear (M3.34).
- The report says which differences between models and levels are clear, not only between clients. The CSV files name model and level if a series has several, and `tools/bench_chance.py` tells them apart.
- `probe` writes down the checksum of every model file and how the model is served. The [record for LB3](docs/results/lb3-model-service-2026-12-27.json) also has the configuration.
- `limits_reached` in the report lists every attempt that a limit ended.
- An [audit of the whole project](docs/results/audit-review-2026-12-27.md) by Gemini 4 Carbon, also [in Finnish](docs/fi/AUDITOINTI-2026-12-27.md). Its two findings about LB3 are fixed.
- For developers: `DOC!` from Tatu brings the README, the roadmap and the [Finnish guides](docs/fi/README.md) up to date, as `GO!` merges a slice. All of them describe this version now.

**Changed**
- Every model runs with the sampling recommended for it. Until now all of them got Qwen4's. The host sends all seven values with every request instead of two, and records them. Qwen4 itself runs as in LB2, and older series keep their verdicts.
- `--models` takes a name alone for all levels of that model.
- Pi may use its whole window of 262,144 tokens for one reply and take an hour for it. A task may take six hours instead of one, and S1 to S5 have the token budget of the hard tasks (M3.36, [ADR-0015](docs/adr/0015-whole-window-for-pi.md)). All other clients keep 64,000 tokens and ten minutes per reply. Series need a VM template built from the new images.
- Single runs through the relay may use 2,000,000 tokens by default instead of 200,000.
- A model that the service cannot load costs its own tasks only. The series goes on without it, and the same command runs what is missing.

**Fixed**
- An attempt could count as solved although the sandbox's clock or a full window had ended it. No attempt of any stored series did.
- The figures left out a reply that the host had cut. It now counts with the tokens that the model service counted for it. No published attempt has such a reply.

**Known gaps:** the audit found four ways to split a secret or a platform key past the secret scan of the gateway. Earlier releases have them too. They stay open until LB3 is done ([SECURITY.md](SECURITY.md#4-what-is-proven-and-what-is-not)).

**Not tried yet:** a real reply of an hour, or a real task of six hours. The next series, LB3, will show whether these limits are right.

## benchmark-v2.0.0 · 2026-12-23 · LB2, a benchmark that can tell the clients apart

The version that the series runs from. It holds the plan and the tasks, and no results yet.

[Study plan](docs/results/lb2-study-plan-2026-12-23.md) · [ADR-0012](docs/adr/0012-lb2-hard-tasks-and-cache-per-client.md)

**Added**
- Five hard tasks, S6a to S9: search in a large archive, a full context window, chained defects with old tests that contradict the specification, a repository full of traps, and tests that need memory. Hidden tests judge four of them.
- The series tool can keep the model loaded during a client's turn (`--cache-reset client`). It skips a task after three invalid attempts instead of stopping the whole series.
- New figures for every task: hidden checks, traps, tool calls, programs, lines changed, compactions, speed, energy, processor time and stalls for memory. The report adds costs per solved task and says which differences between clients are clear, which takes at least six tasks and three rounds.

**Unchanged:** S1 to S5, their limits, and everything that isolates a client.

**Changed**
- The benchmark's tasks are judged outside the container that runs the agent's code (P2.7). Until now a workspace that patched `unittest` could fake a pass.
- Every client gets a context of 262,144 tokens and 64,000 output tokens per reply, and samples as Qwen4 is published. Cline alone stays at 32,000 per reply.

## v1.3.0 · 2026-12-23 · Antigravity (`agy` 1.6.2) over the Gemini API

[Field study](docs/results/antigravity-study-2026-12-22.md) · [Design study](docs/results/antigravity-design-2026-12-22.md) · [ADR-0010](docs/adr/0010-antigravity-gemini-route.md)

**Added**
- Google Antigravity CLI (`agy` 1.6.2, harness ID `antigravity`) runs unmodified in the NIC-less gVisor sandbox over a fourth protocol (`gemini`: `/v1beta/models/<model>:streamGenerateContent?alt=sse`), bringing the roster to eleven agents across four APIs.
- Modular gateway validator and SSE sniffer ([gateway/gemini.py](gateway/gemini.py)) paired with a host-side Gemini-to-Chat bridge ([tools/gemini_bridge.py](tools/gemini_bridge.py)) targeting local Radiance `/v1/chat/completions` with exact `/metrics` usage settlement.
- Live VM verification against Radiance `v2.11.0`: **60 of 60** live tasks across two full S1–S5 rounds (`agyp1` pre-fix + `agyp2` on the final commit) on `qwen4` (`low`/`high`/`xhigh`) and `qwen38` (`low`/`medium`/`xhigh`) passed on the first attempt (`60/60 TRUSTWORTHY_CLEAN`, `60/60 READY_FOR_REVIEW`, `458/458` exact-settled calls, `408,459` `seccheck` frames with `0` dropped), plus **5 of 5** live failure controls (`secret`, `sensor`, `cut`, `hostile`, `hostile_input`) and **9/9** `make test-docker` (`SANDBOX_RUN_SECCHECK=1`). Results remain bridged compatibility evidence (`runtime_verified=false`, `release_gate_opened=false`).

**Fixed, for every client**
- Secret scan now scans thought/thinking blocks apart from visible answers and skips thought/signature boundaries in a dedicated conversation pass, closing a split-secret gap on both Gemini and Messages. The deliberate thought/text reordering limit is documented in [SECURITY.md](SECURITY.md) (owner decision, 2026-12-23).
- Export diff gate (`export/diff_gate.py`) now flags `.agent/*`, `_agents/*`, `_agent/*`, `.gemini/*`, and `GEMINI.md` under `ai_agent_config`.

## v1.2.1 · 2026-12-22 · A repository that is easy to find your way in

[Project review](docs/results/project-review-2026-12-22.md), checked by two other models. The product code is the same as in `v1.2.0`.

**New pages**
- A [map of the code](docs/CODE-MAP.md): one run from start to end, which folder may import which, and names that mislead.
- [Lessons](docs/LESSONS.md), a [glossary](docs/GLOSSARY.md), this changelog, and indexes of the [studies](docs/results/README.md), [decisions](docs/adr/README.md) and [scripts](reviews/README.md).

**Changed**
- The [roadmap](docs/ROADMAP.md) holds open work only. The pages that every agent starts with shrink from 104 to 36 KB.
- The [documentation map](docs/README.md) names for each kind of change what to read, the code and the test to run first.
- Claude Code now loads the rules in `AGENTS.md` and finds the project's skills. The skill for reviews is now called `ai-box-review`, because Claude Code has a built-in `/security-review`.
- Two new rules: security code of the host is shared and never copied, and a brief says whether the review is a check or an attack.
- The front page shows how a live run works, instead of the design picture.

**Tests and tools**
- `make check` also tests anchors in links, the names in the map of the code, which folder may import which, the rules of the roadmap, the size of the first pages, that every tool loads the same rules and skills, and that all evidence has a checksum that matches.
- `python3 -B -m tools.covered master` names the lines that have lost their last test since that commit. It needs Python 3.12.
- Three tests of the outbound proxy no longer fail by chance.

## v1.2.0 · 2026-12-22 · Claude Code over the Messages API

[Study and post-mortem](docs/results/claude-code-study-2026-12-22.md) · [ADR-0008](docs/adr/0008-claude-code-messages-route.md) · [ADR-0009](docs/adr/0009-configurable-memory-limit.md)

**Added**
- Claude Code 2.1.355 runs unmodified, in bare and in normal mode. It is the tenth agent and the first on `/v1/messages`. 180 of 180 live tasks passed, and 12 of them were held because of a text match. Two gateway fixes came after this measurement. With them, 30 of 30 live tasks and 11 of 11 failure controls passed.
- The memory limit is a setting for all clients: `--memory-mib`, default 512.

**Fixed, for every client**
- A secret that is split across two messages is blocked.
- A task that runs out of memory counts as failed and is not repeated.
- Runs that start at the same moment no longer collide.
- The series tool deletes only the VMs it created.

**Changed output**
- The summary of `benchmark/runner.py` has `protocol` instead of `requires_responses_api`.

## v1.1.0 · 2026-12-21 · Codex CLI over the Responses API

[Study](docs/results/codex-responses-2026-12-21.md) · tagged on 2026-12-22

**Added**
- Codex CLI 0.179.0 runs unmodified. It is the ninth agent and the first on `/v1/responses`. 45 of 45 live tasks passed on `qwen4`. `qwen38` refuses its prompts.

**Changed, for every client**
- Higher process limits: `nproc` from 32 to 64, `pids` from 128 to 256. Results from this version on are not directly comparable with LB1.

**Fixed**
- A secret that is split across the parts of a tool result or a reasoning summary is blocked.

## v1.0.0 · 2026-12-20 · First published version

[LB1 report](https://git.viest.in/lb1-v1/) · [LB1 data](https://github.com/Digitanalogik/ai-box-results) · [ADR-0003](docs/adr/0003-reopen-stage1-benchmark.md)

- The sandbox: a disposable VM without a network device, gVisor with a syscall sensor, checks before the key is issued, a gateway that rebuilds every request, and an export that a person has to approve.
- LB1, the first tagged benchmark: eight agents, two local models, 720 runs.
- A fresh Git history. Everything before it is in [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev).
