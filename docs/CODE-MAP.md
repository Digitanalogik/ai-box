# One run through the code

Which function does what, in the order in which it happens. A test checks that every name on this page exists.

## On the host: a live run

| Step | Function | What happens |
|---|---|---|
| 1 | `tools/bench_series.py::run_series` | Takes the next task of the plan and empties the prompt cache with `cold_load`, or keeps it within one client's turn with `keep_load` |
| 2 | `tools/bench_series.py::run_vm` | Copies the VM template, starts the copy and installs the committed files |
| 3 | `tools/m2_d1_spike.py::run_pi` | The relay, for every client. Checks the VM with `_admit_run_vm`, then carries each request from the VM to the model service, with the real key and the level and sampling of the model (`gateway/models.py`). For Gemini clients, `tools/gemini_bridge.py::gemini_request_to_chat` and `tools/gemini_bridge.py::ChatToGeminiStream` bridge to Chat Completions. |
| 4 | `tools/m2_d1_spike.py::_usage_check` | Compares the used tokens with the model service's own counters |
| 5 | `tools/bench_series.py::run_cell` | Runs around steps 3 and 4. Samples the client's memory meanwhile, and then fetches the scorecard, the facts and the packed workspace from the VM. |
| 6 | `tools/bench_series.py::judge` | Decides whether the attempt counts. `report` decides again from the stored evidence, and `show` prints what the agent wrote. |

In the VM, `tools/m2_d1_spike.py::_pi_guest` starts `benchmark/runner.py::run_benchmark`. It prepares the task (`stage_scenario`, the hard ones from `benchmark/hard/s6.py` to `benchmark/hard/s9.py`), picks the client (`resolve_harness`), starts the sandbox and builds the scorecard (`benchmark/scorecard.py::build`).

## In the VM: one sandbox

`orchestrator/docker_driver.py::DockerOrchestrator.run` tells the whole story in a few lines. The steps are methods of `_SandboxRun`:

| Step | What happens | Continue in |
|---|---|---|
| `start_services` | Private network, event collector and gateway start | `observe/collector.py::Collector`, `gateway/server.py::GatewayService` |
| `launch_held` | The container starts and waits. The agent does not run yet. | `orchestrator/docker_driver.py::DockerCLI.run_held_container` |
| `attest_frozen` | The paused container is checked from outside | `orchestrator/attest.py::attest_pid`, `orchestrator/attest.py::attest_runsc` |
| `register_sources` | Sensor, gateway and exporter are registered as sources of events | `sensor/gvisor/seccheck_receiver.py::SeccheckReceiver` |
| `issue_key` | Only now a key exists, for this run and this address | `gateway/store.py::SQLiteStore.issue_key` |
| `execute` | The agent runs. `_monitor` watches time, disk and stops. | `images/harnesses/launcher.py::main` |
| `wait_for_enforcement` | A stop that has begun is finished | `enforcer/enforcer.py::Enforcer` |
| `revoke_and_freeze` | Key revoked, network detached, container paused, sensor drained | |
| `inspect_and_record` | Compare, pack, test, decide, store | `export/diff_gate.py::scan`, `export/packager.py::pack`, `images/verifier/verify.py::verify_workspace`, `orchestrator/judge.py::judge`, `export/approval.py::evaluate` |

While the agent runs, `bridge_evidence` passes gateway events to the collector (`_GatewayAudit`) and tells it how far the sensor has read. If that stops, the gateway lets nothing through.

## In the gateway: one request

`gateway/server.py::_DataPlane.do_POST` calls:

| Step | What happens |
|---|---|
| `_read_request` | Which API, whose key, valid JSON |
| `_resolve_model` | Alias and data class give one approved model service, without a fallback |
| `_prepare_body` | Rebuilds the request (`rebuild_openai`, `rebuild_responses`, `rebuild_anthropic`, `gateway/gemini.py::rebuild_gemini`), sets the sampling (`benchmark_sampling`), looks for secrets (`scan_and_redact_body`) and estimates the tokens |
| `reserve` | Reserves them, or refuses |
| `_forward` | Asks the collector (`_enforce_barrier_and_revocation`), and only then connects and sends |
| `_relay_stream` or `_buffer_json` | Reads the answer. `StreamSniffer` counts tokens and collects tool calls. |
| `_audit_reply`, `_settle`, `_commit_reply` | Writes the audit record, books the real usage, finishes the answer |

A refusal anywhere raises `Refused` and ends in `_refuse_call`.

## After the run

`orchestrator/cli.py` approves or rejects. `orchestrator/docker_driver.py::ApprovalRegistryHelper.approve` checks the copy and delivers it, `export/approval.py::ApprovalRegistry.approve` accepts exactly one digest, once.

## Which folder may import which

`tools` → `benchmark` → `orchestrator` → `enforcer`, `policy` → `observe`, `sensor` → `controller`, `egress`, `export`, `gateway`, `images`, `lab`, `mockllm`

A folder imports only from folders further right, and the last group imports nothing of ours. A test compares this line with every import. Six older files break the rule, and `tests/test_traceability.py` names them. Five go with P2.5 and M3.26. The sixth, `policy/profiles/compiler.py`, takes one type from `orchestrator/attest.py`.

## Names that mislead

| Name | What it is |
|---|---|
| `tools/m2_d1_spike.py`, `run_pi`, `_pi_guest`, `pi_socket` | The relay for all clients, not a spike and not only for Pi |
| `openai`, `anthropic` in the gateway | The Chat Completions API and the Messages API, whoever serves them |
| `observe/receiver.py` | Unused. The receiver of the sensor is `sensor/gvisor/seccheck_receiver.py`. |
| `lab/vm0/wire.py` | Not a lab. It decodes the sensor's frames in every live run. |
| `reviews/live-benchmark/`, `reviews/claude-code/` | Not only reviews. The first builds the images and rehearses every series, the second qualifies a client. |
| `gateway/contract.py`, `contracts/harness.md` | A first draft with other limits than the real gateway |
| `mock_llm`, `reference` harness | Scripted model and test program. No real model or agent is involved. |
| `coder` | The model name that every client asks for. The gateway maps it to the real one, which the agent can still read in the replies. |
