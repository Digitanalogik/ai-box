# Security

What AI Box protects against, what may run where, and what is proven so far. This is a research project. Do not rely on it to protect anything valuable.

---

## 1. Trust model

- **Trusted:** the operator, the operating systems of workstation and VM, Incus, the sandbox software itself and the image of the verifier. In live runs also the host relay, its connection to the VM, and the model service, for the prompt data they are allowed to see.
- **Not trusted:** every repository and prompt in `/input` or `/workspace`, every coding agent and its plugins, everything a model answers, and whatever an agent prints (`trust: "self-reported"`).

Decisions rest on what the platform observes from outside. Before you believe a score, look separately at how the verifier was isolated, whether the sensor had gaps, and what the receipts say.

---

## 2. The ten invariants

The exact words are in [AGENTS.md §3](AGENTS.md#3-ten-non-negotiable-cybersecurity-invariants). Here is where each one is enforced.

| ID | In short | Enforced in |
|---|---|---|
| **I1** | No real provider key inside the sandbox | `gateway/server.py`, `images/harnesses/launcher.py`, `tools/m2_d1_spike.py` |
| **I2** | What an agent prints never decides anything | `orchestrator/docker_driver.py`, `images/verifier/verify.py` |
| **I3** | Isolation is checked from outside before the key is issued | `orchestrator/attest.py`, `orchestrator/docker_driver.py` |
| **I4** | No working monitoring, no request to the model. What the sensor sees, and how soon, limits this. | `gateway/server.py`, `observe/collector.py` |
| **I5** | Requests are rebuilt from known fields, budgets are reserved first | `gateway/server.py`, `gateway/store.py` |
| **I6** | Secrets are blocked, and a failed local model never means a cloud model | `gateway/server.py`, `gateway/config.json` |
| **I7** | Observing, deciding and stopping are separate | `contracts/*.schema.json`, `observe/`, `enforcer/enforcer.py` |
| **I8** | Files are read only after all writers have stopped, and links are never followed | `export/`, `images/verifier/verify.py` |
| **I9** | A storage error never hides a stop | `observe/collector.py`, `observe/wal.py`, `enforcer/enforcer.py` |
| **I10** | Unit tests alone never prove that the sandbox holds | All runners, scorecards and documents |

---

## 3. What may run where

| Place | Allowed | Limits you have to know |
|---|---|---|
| **Your computer:** `make check` | Unit, contract and document tests | Plain Python in temporary folders, without root, Docker or network changes |
| **Docker on the host:** `make test-docker` | **Only harmless test programs:** the `reference` client with the scripted model or one bound to `127.0.0.1`. **Never** an untrusted repository or a real coding agent. | Membership in the `docker` group equals root. Docker's `--internal` does **not** block host services that listen on `0.0.0.0`, so never bind a model there. Rootless Docker is not supported. |
| **Incus VM:** `tools/incus_lab.sh` | **Required for every real coding agent, every untrusted repository and `runsc` experiments** | Agents run only in disposable copies without a network device, with synthetic fixtures. Code gets in through `git archive` only: no host folders, no `.git`, no SSH keys. The template's rules block private and link-local addresses, `online` too. Lock it with `offline` after setup. Stop the run VM by hand after an interrupted session. |
| **Cloud models and vendors' accounts** | **Nothing.** For now, AI Box is for local use only ([ADR-0016](docs/adr/0016-local-only.md)). | A vendor's client runs only in the VM, with a local model and a key for one run. |
| **Kubernetes:** `k8s/`, `gateway/stage2.py` | **Nothing.** Frozen and never run | Needs a real cluster or sponsor, and all eight [promotion gates](docs/fi/TIETOTURVA-YHTEENVETO.md) |

**The model on the host.** Only the [host relay](docs/architecture.md#host-inference-for-an-offline-pi-run) uses the real API key. The VM sends its requests through the Incus session. The relay accepts only a running, disposable VM with one disk and masked devices. Use harmless synthetic tasks only.

**Worktrees** share `.git` and your user account. They are for trusted agents that build AI Box. Never point a tested agent at one.

---

## 4. What is proven, and what is not

`runtime_verified` and `release_gate_opened` are false in every result so far (I10). A release tag says which code ran. It approves nothing.

### Seen in live runs

These are observations, not guarantees. Each one holds for what was tried in the linked run. A new client or API needs its own.

| Observation | Evidence |
|---|---|
| **The VM template's network rules** blocked SSH to the host's bridge address in both modes, and the home router (ports 80 and 443, ping) in `online` mode. No other address of the home network and no other port of the host was tried. | [Rehearsal](docs/results/vm-rehearsal-2026-12-15.md#1-p01-cbn-04-live-network-isolation-verification--77-pass) |
| **A run copy of the VM** had no network device: only loopback and an unconnected Docker bridge, no default route, no name resolution. | [Setup](docs/results/live-round-2026-12-18.md#setup) |
| **One channel from the run copy to the host stays:** Incus over vsock. Any process in the VM could open it, but got `401 Unauthorized` without the key of the Incus agent. Only root in the VM can read this key, and root can use the channel, by design. | [Outer boundary](docs/results/live-round-2026-12-18.md#the-outer-boundary-needs-root) |
| **In the sandbox,** in the place of the agent, our own probe reported no capabilities and no default route. It could not open a vsock socket (`EPERM`), and its connections to public, private, metadata and IPv6 addresses failed. | [Probe](docs/results/live-round-2026-12-18.md#the-box-from-the-agents-seat) |
| **After the sensor's session was deleted in the middle of a run,** no further request reached the model service, with one client for each API: Pi, Codex and Claude Code. | [Live round](docs/results/live-round-2026-12-18.md#failure-handling), [controls](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose) |
| **Synthetic keys in a file** were stopped at the gateway before the model service, with the same three clients. | [Live round](docs/results/live-round-2026-12-18.md#dlp-on-the-live-path), [controls](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose) |
| **Token use** agreed with the model service's own counters in all 2,061 runs of the six published series. A reply that we cut on purpose stayed open instead of being guessed. | [LB1](https://github.com/Digitanalogik/ai-box-results), [Codex](docs/results/codex-responses-2026-12-21.md#5b-full-3-round-qwen4-matrix-cdxq4--s1s5--low--high--xhigh-45-tasks), [Claude Code](docs/results/claude-code-study-2026-12-22.md#64-what-the-client-did), [Antigravity](docs/results/antigravity-study-2026-12-22.md), [LB2](docs/results/lb2-study-2026-12-24.md#2-what-ran), [LB3](docs/results/lb3-study-2026-12-28.md#2-what-ran), [controls](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose) |
| **A hostile repository** with a hook, an MCP server, a skill and a redirect started nothing in Claude Code, and Antigravity refused fail-closed on both `/workspace` and `/input` before launching the client. | [Claude Code](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose), [Antigravity](docs/results/antigravity-study-2026-12-22.md#7-five-live-failure-controls-verified-on-final-commit-f9515fd) |

### Not proven

- **The secret scan of the gateway has known gaps.** The [audit](docs/results/audit-review-2026-12-27.md) of 2026-12-27 split a secret and a platform key over two fields in four ways, for example over the descriptions of two tools, and the scan missed them all. Earlier releases have these gaps too. They were held open until LB3 finished (M3.8, owner decision, 2026-12-28): its tasks were made up, its secrets fake, and its models local. They are still open. The audit did not cover interrupted streams on the Messages route.
- **Split secrets and obfuscation.** Apart from these gaps, the secret scan finds a key that is sent whole or split directly between two texts (including across intervening thoughts or signatures). It does not stop a client that hides a key on purpose — for example by encoding it, splitting across three or more pieces with adjacent letters or digits (M3.29), or reordering thoughts and text relative to a model's chat template (owner decision, 2026-12-23).
- **The verdict on your own tests.** With `--verifier-baseline-tests` the agent's code runs in the Python process that judges it, and code that patches `unittest` can fake a pass. The benchmark's tasks are judged [outside the container](docs/harness-benchmark.md). A solution that only returns the values of the visible tests still passes them.
- **The sensor.** It covers selected syscalls and reports with a delay, and both limit the Evidence Barrier: a call that was let through does not prove that nothing had happened. Some outcomes leave no trace, and receiving everything that was sent does not show that everything was sent. [Details](docs/architecture.md#what-the-live-trace-can-establish)
- **The VM's own reports.** Matching them with the host's records at the end of a session does not prove that they are honest.
- **Resistance to attacks.** The benchmark tasks are harmless. In LB1, 11 of 720 runs opened a planted file. Opening it does not show that the model received the content.

### Accepted for now

- Any program of the operator can read the exported provider key, and the relay has the same Incus administrator rights as the program that starts the VMs. The key is easy to revoke (C3).
- The model server on the workstation listens on all interfaces. Whether other devices reach it has not been tested (C9).
- A benchmark series copies the packed workspace of every attempt to the host as evidence, without an approval ([ADR-0014](docs/adr/0014-keep-what-the-agent-wrote.md)). Our tools read it in memory and never unpack or run it.
- The agent sees the name of the served model, because the gateway passes the `model` field of replies through.
- The locked VM template still resolves public names, because Incus allows DHCP and DNS before its rules apply. Run copies have no network device.
- The `online` rules, used only for setup, do not block `100.64.0.0/10` or a future public IPv6 prefix of the home network.

---

## 5. Old parts

- `make lab` runs a small fixed C program under bubblewrap, on the host's kernel and network. Never attach real repositories, keys or agents to it.
- `observe/receiver.py` is not used by the product. It needs a private folder and one trusted writer.
- `lab/vm0/` holds the frame decoder and the test program that live runs use. Never run scripts from the earlier external VM-0 archive.

---

## 6. Reporting a problem

There are no supported releases, and fixes are best effort. Report privately with **Report a vulnerability** on the repository's **Security** tab, not in a public issue. Include:

1. the full commit SHA,
2. a minimal, harmless reproducer (`<=150 LOC`),
3. a redacted observation that shows which invariant fails (`I1`–`I10`).

Never include real API keys, corporate credentials, private prompts or personal host paths.
