# AI Box: the invisible sandbox for coding agents

AI Box runs coding agents in disposable virtual machines against a local language model. It measures what they use and checks what they change. For now it is for local use only, without any cloud service ([ADR-0016](docs/adr/0016-local-only.md)). The question behind it: how much does the choice of the agent program change the time, the tokens and the system activity for the same repair?

*Suomeksi: [esittely](docs/fi/ESITTELY.md) ja [kaikki suomenkieliset oppaat](docs/fi/README.md).*

## Results

Eleven agents have run unmodified, with local models on one workstation:

| Series | Agents | API | Passed the tests | Held by an alert |
|---|---|---|---|---|
| **[LB1](https://git.viest.in/lb1/)**, 20 December 2026 | Pi, Hermes, OpenCode, DeepSeek Harness, Goose, Mistral Vibe, Qwen Code, Cline CLI | Chat Completions | 720 of 720 | 25 |
| **[Codex CLI](docs/results/codex-responses-2026-12-21.md)**, 21 December 2026 | Codex CLI 0.179.0 | Responses | 45 of 45 | 0 |
| **[Claude Code](docs/results/claude-code-study-2026-12-22.md)**, 22 December 2026 | Claude Code 2.1.355, bare and normal mode | Messages | 180 of 180 | 12 |
| **[Antigravity](docs/results/antigravity-study-2026-12-22.md)**, 22–23 December 2026 | Antigravity CLI (`agy`) 1.6.2 | Gemini (bridged) | 60 of 60 | 0 |

**[LB2](docs/results/lb2-study-2026-12-24.md)**, 24 December 2026, ran all eleven on the same ten tasks, five of them hard. They solved 24 to 30 of 30, which chance can explain. Time, tokens and memory differ by factors of 2 to 5: Pi was the fastest, and Codex CLI needed the least memory.

**[LB3](docs/results/lb3-study-2026-12-28.md)**, 28 December 2026 (`benchmark-v3.0.0`), turned the question around: one agent, Pi, with seven local models and their thinking levels, 22 combinations and 660 tasks. It solved 591 of 660 (580 clean) in 19 h 51 min of agent time and 5.649 kWh of GPU energy. Cost and energy differed by up to 8×; none of the 28 planned comparisons established a skill difference. For fast daily work the data points to Muse Glimmer 1.5 at `medium`: 29 of 30 tasks in 24.5 min. Only Mistral 5 Nano at `max` solved all 30, in 119.5 min. Explore the [interactive report](https://git.viest.in/lb3/), [CSV tables](docs/results/lb3/README.md), [all 660 attempts](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb3-v1), or the three Finnish PDF summaries ([decision memo](docs/fi/LB3-AI-Factory.pdf), [Gemini 4 Carbon analysis](docs/fi/AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf), [audit of Carbon's report](docs/fi/AI-BOX-LB3-Carbon-Audit.pdf)).

LB1, LB2 and LB3 ran from published tags and are our benchmarks. The Codex, Claude Code and Antigravity series are pilots with the tasks of LB1. Compare subjects within a series, not across them: another API, model setup or limit changes what is measured. Every run of LB1, LB2 and LB3 is on [git.viest.in](https://git.viest.in/), with the raw data in [ai-box-results](https://github.com/Digitanalogik/ai-box-results). Everything else is in [docs/results/](docs/results/README.md).

Because every run in the table passed, its five small tasks show what an agent costs, not which one is better. They say nothing about security in general or about production use. What we learned beyond the numbers is in our [lessons](docs/LESSONS.md).

## How it works

- **The agent sees an ordinary Linux workstation:** a repository in `/workspace`, a task in `/input/TASK.md` and a model that speaks [four APIs](docs/architecture.md#inference-protocols-in-the-offline-vm), with a temporary key for this run.
- **Before the start,** the sandbox is checked from outside. Only then is the key issued.
- **Every request to the model** passes a gateway. It rebuilds the request from known fields, blocks the secrets it recognizes, counts tokens, and lets nothing through once monitoring has failed or a run was stopped.
- **After the run,** the workspace is frozen, compared, and tested in a second container without a network. Nothing leaves without a person's approval for exactly this result.
- **A scorecard** shows tests, cost, alerts and how far the result can be trusted.

Real agents run in a disposable [Incus](https://linuxcontainers.org/incus/) VM without a network device, inside Docker with [gVisor](https://gvisor.dev/). What is proven about this, and what is not, stands in [SECURITY.md](SECURITY.md#4-what-is-proven-and-what-is-not). An [audit](docs/results/audit-review-2026-12-27.md) on 27 December 2026 rated the isolation as strong and found four gaps in the secret scan, which are still open.

```mermaid
flowchart LR
    accTitle: How a live run works
    accDescr: A coding agent works in a sandbox inside a virtual machine without a network device. Its requests pass a gateway and a relay on the workstation to a local model. A sensor watches it, and if the sensor fails, the gateway sends nothing. A second container tests the frozen files. A person decides about the result.
    subgraph vm["Disposable VM without a network device"]
        subgraph box["Docker with gVisor"]
            agent["Coding agent<br/>with a key for<br/>this run only"]
        end
        gateway["Gateway<br/>rebuilds requests, blocks<br/>secrets, counts tokens"]
        sensor["Sensor<br/>watches system calls.<br/>If it fails, the gateway<br/>sends nothing."]
        verifier["Verifier<br/>runs the tests in a<br/>second container"]
    end
    relay["Workstation<br/>relay with the real key,<br/>and the local model"]
    person(["A person<br/>approves or<br/>rejects"])
    agent <-->|requests| gateway
    gateway <--> relay
    agent -.->|system calls| sensor
    agent ==>|frozen files| verifier
    verifier ==>|scorecard| person
```

*A live run. The [map of the code](docs/CODE-MAP.md) names the function behind each step.*

## Try it

You need Linux, Python 3.11 or newer, `jsonschema` (`requirements.txt`), `git` and `make`. The second step also needs Docker Engine, the third Incus with KVM.

**1. The tests,** without root or a network. They take less than a minute. They start no container, but one of them still fails if the computer has no Docker socket ([M3.41](docs/ROADMAP.md#open-work)).

```bash
make check
```

**2. Four sandboxed tasks** with a harmless test program instead of an agent, and scripted replies instead of a model. The program repairs nothing, so no task passes. It sets off three alerts on purpose, with a Git hook, a fake secret and a risky command, and the scorecard shows that each one was caught.

```bash
export DOCKER_HOST=unix:///var/run/docker.sock
docker build -t agent-sandbox/base:dev images/sandbox-base
docker build -t agent-sandbox/verifier:dev images/verifier
python3 -B -m benchmark.runner --harness reference --data-class synthetic --run-id demo-01
xdg-open out/benchmark/demo-01/scorecard.html
```

`make test-docker` runs the whole Docker suite.

**3. A real agent, only inside the VM.** [docs/testing.md](docs/testing.md#3-disposable-lab-vm-lifecycle-toolsincus_labsh) explains the VM and every live procedure. The [Finnish guide](docs/fi/QUICKSTART-LIVE.md) has all commands to copy.

```bash
bash tools/incus_lab.sh check
bash tools/incus_lab.sh create --cpus 4 --mem 6GiB --disk 24GiB   # starts without network access
bash tools/incus_lab.sh online                                    # for installing; host and LAN stay blocked
bash tools/incus_lab.sh offline                                   # lock it again
bash tools/incus_lab.sh snapshot clean-base
```

## What is where

| Folder | Content |
|---|---|
| `orchestrator/` | Starts, checks, freezes and ends a run |
| `gateway/` | The way to the model: request checks, secrets, budgets. Four files in it are frozen. |
| `sensor/`, `observe/`, `enforcer/` | See syscalls, record and judge events, stop a run |
| `export/` | Compare, pack and approve results |
| `images/` | Base image, verifier, and one folder for each agent |
| `benchmark/` | Tasks, runner and scorecard |
| `policy/`, `controller/`, `contracts/` | Alert rules and profiles, their loader, and the event schemas |
| `egress/`, `mockllm/` | Optional outbound proxy, and the scripted model for tests |
| `tools/` | Worktrees, the VM, the host relay (`m2_d1_spike.py pi`), benchmark series and their report |
| `tests/`, `reviews/`, `lab/` | Tests, the [scripts behind the studies](reviews/README.md), and early experiments that partly still serve live runs |
| `k8s/` | Kubernetes, frozen and never run |
| `docs/` | Everything written. [Start here.](docs/README.md) |

## Work on it

[AGENTS.md](AGENTS.md) has the rules for people and AI agents, the [documentation map](docs/README.md) says what to read for which change, and the [roadmap](docs/ROADMAP.md) shows what is open. Report security problems [privately](SECURITY.md#6-reporting-a-problem).

This repository starts at `v1.0.0` with a fresh history, which is the code that LB1 measured. The [changelog](CHANGELOG.md) lists what came later. Everything before is in [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev), including the tag [`benchmark-v1.0.0`](https://github.com/Digitanalogik/ai-box-dev/tree/benchmark-v1.0.0) that LB1 ran from.

## License

[Apache License 2.0](LICENSE). The agents, models and tools used with the box keep their own licenses.
