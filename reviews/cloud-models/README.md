# Scripts behind the study of cloud models

They repeat the tests of the [study](../../docs/results/cloud-models-study-2026-12-28.md): the real clients and the code of this repository at `8016cb9`, against scripted stand-ins for the model services. No vendor is contacted, and every key, token and login is made up. The study is kept for later, and so are these scripts. No live run needs them.

| Script | Finding | What it does |
|---|---|---|
| `run_all.sh` | all | Runs everything below except `rule_power.py` |
| `check_facts.py` | all | Says for 42 statements of the study whether they hold |
| `results-2026-12-28.txt` | all | The outcomes of 28 December |
| `state.py` | section 2, F1 | Counts the code and the results of LB2 |
| `native_run.py` | F2, F4, F13 to F15 | Claude Code and Codex without the box: tokens, logins, permissions. `check` judges all ten tasks. |
| `data_columns.py` | F3 | Which columns of `attempts.csv` a native run could fill. A reading of the code |
| `client_signin.py` | F5 | What the clients do with a made-up subscription token |
| `box_host.py`, `box_guest.py`, `box_service.py` | F6, section 4 | Our relay, gateway and Pi against a stand-in for Radiance or OpenRouter: 19 runs with different faults and settings |
| `sketch-not-for-merging.patch` | F6 | The throwaway sketch, with the mistakes that the study names. Do not build on it. |
| `box_judge.py` | F7, F16 | What our judge says about these runs |
| `client_requests.py`, `codex_script_tool.py`, `gateway_gaps.py` | F8, section 5 | What the clients send as their vendor's model, and what the gateway refuses |
| `box_secret_gaps.py` | F9 | The five examples of the [audit](../../docs/results/audit-review-2026-12-27.md) |
| `costs.py` | F10, sections 4 and 5 | The tokens of LB2 at list prices |
| `gateway_limits.py`, `claude_chain.py` | F12, section 5 | The fixed sampling, the limit on thinking signatures, and Claude Code as Opus 5.6 through the gateway |
| `native_hook.py` | section 6 | When the trap of S8 fires in a native run |
| `box_config_only.py` | section 3 | Why the `cloud` entry of the gateway's configuration does not help |
| `rule_power.py` | section 7 | How often our rule for a "clear" difference is right with harder tasks. Runs anywhere, in about a minute |
| `common.py`, `lo_up.py` | | Paths, and a network without a way out, for the others |

## Run

To check the 42 statements against the stored outcomes, anywhere and in a second:

```bash
python3 -B reviews/cloud-models/check_facts.py reviews/cloud-models/results-2026-12-28.txt
```

To run the tests again: all but `rule_power.py` need a throwaway container with root on Linux x86-64, and `git`, `openssl`, `setpriv`, `unshare`, `bubblewrap` and `socat`. Each test gets its own empty `/workspace` and `/input` and a network without a way out. The results of 2026-12-28 come from Python 3.13 and Node 22. Everything lands in `reviews/cloud-models/out/`, which Git ignores.

```bash
mkdir -p ~/clients && cd ~/clients && npm init -y
npm install --ignore-scripts @earendil-works/pi-coding-agent@1.10.0 @anthropic-ai/claude-code-linux-x64@2.1.355 codex@npm:@openai/codex@0.179.0-linux-x64
export THROWAWAY=yes
export PI_CLI=$PWD/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js
export CLAUDE_BIN=$PWD/node_modules/@anthropic-ai/claude-code-linux-x64/claude
export CODEX_BIN=$PWD/node_modules/codex/vendor/x86_64-unknown-linux-musl/bin/codex
cd - && reviews/cloud-models/run_all.sh; echo "exit $?"        # about four minutes. 0: all 42 statements hold
```

## What they do not show

- A stand-in follows the documentation of a service. A rule that nobody built into it is not tested.
- `box_guest.py` replaces the VM. Incus, Docker, gVisor, the sensor and the verifier's container are left out, and the check for working monitoring always says yes. `box_judge.py` fills in the evidence of the VM by hand.
- The stand-in for OpenRouter bills $0.02 and $0.15 per million tokens. These are test rates.
- Hiding a login was tried with one harmless command and one file tool. Nobody has attacked it.
