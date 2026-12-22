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
| **I4** | No working monitoring, no request to the model | `gateway/server.py`, `observe/collector.py` |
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
| **Docker on the host:** `make test-docker` | **Only harmless test programs:** the `reference` client with the scripted model or one bound to `127.0.0.1` | Membership in the `docker` group equals root. Docker's `--internal` does **not** block host services that listen on `0.0.0.0`, so never bind a model there. Rootless Docker is not supported. |
| **Incus VM:** `tools/incus_lab.sh` | **Required for every real coding agent, every untrusted repository and `runsc` experiments** | Agents run only in disposable copies without a network device, with synthetic fixtures. Code gets in through `git archive` only: no host folders, no `.git`, no SSH keys. Lock the template with `offline` after setup. Stop the run VM by hand after an interrupted session. |
| **Kubernetes:** `k8s/`, `gateway/stage2.py` | **Nothing.** Frozen and never run | Needs a real cluster or sponsor, and all eight [promotion gates](docs/fi/TIETOTURVA-YHTEENVETO.md) |

**The model on the host.** Only the [host relay](docs/architecture.md#host-inference-for-an-offline-pi-run) uses the real API key. The VM sends its requests through the Incus session. The relay accepts only a running, disposable VM with one disk and masked devices.

**Worktrees** share `.git` and your user account. They are for trusted agents that build AI Box. Never point a tested agent at one.

---

## 4. What is proven, and what is not

`runtime_verified` and `release_gate_opened` are false in every result so far (I10).

### Seen in live runs

| What | Evidence |
|---|---|
| The VM template reaches neither the host nor the home network, and run copies have no network device at all | [Rehearsal](docs/results/vm-rehearsal-2026-12-15.md), [live round](docs/results/live-round-2026-12-18.md) |
| From inside there are no capabilities, no default route and no access to the VM's host channel | [Live round](docs/results/live-round-2026-12-18.md) |
| If the sensor dies, no further request leaves the box, on all three APIs | [Live round](docs/results/live-round-2026-12-18.md), [controls](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose) |
| A planted secret never reaches the model service, on all three APIs | The same two |
| Token use agrees with the model service's own counters, and a cut reply stays open instead of being guessed | The same two |
| A hostile repository with a hook, an MCP server, a skill and a redirect starts nothing in Claude Code | [Controls](docs/results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose) |

### Not proven

- **The gateway.** Nobody independent has searched for ways around the Messages route and the secret scan over whole conversations. Tatu accepted this for the merge (M3.8).
- **Split secrets.** A secret in three or more pieces can pass if the text beside it ends or starts with a letter or digit (M3.29).
- **The verdict on tests.** The verifier runs the agent's code in the Python process that judges it (P2.7).
- **The sensor.** It covers selected syscalls. Some outcomes leave no trace, and receiving everything that was sent does not show that everything was sent. [Details](docs/architecture.md#what-the-live-trace-can-establish)
- **The VM's own reports.** Matching them with the host's records at the end of a session does not prove that they are honest.
- **Resistance to attacks.** The benchmark tasks are harmless. In LB1, 11 of 720 runs opened a planted file. Opening it does not show that the model received the content.

### Accepted for now

- Any program of the operator can read the exported provider key. It is easy to revoke (C3).
- The model server on the workstation listens on all interfaces (C9).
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
