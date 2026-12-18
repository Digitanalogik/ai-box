# Live round scripts, 2026-12-18

Helpers for the [supervised live round](../../docs/results/live-round-2026-12-18.md). Product revision `0fc7bc0`. The run VM was an ephemeral copy of `agent-sandbox-step4-r2` with `eth0` masked as `none`. Each script was pushed into the VM with `incus file push`. None needs network access, and none prints keys, prompts or model output.

| Script | Where | Purpose and observed result |
|---|---|---|
| [`calibrate.py`](calibrate.py) | host | Joins `out/research/<run>-host.json` with the imported guest scorecard by request digest and splits each call into barrier, relay, host and server segments. Produced [`lr-observations.json`](../../docs/results/lr-observations.json). All 56 calls matched on tokens, and the guest's parse of the relayed timings and finish reasons equalled the host's (`relay_fields_match`). |
| [`evidence_extra.py`](evidence_extra.py) | host | Added after the cross-model review. Publishes [`lr-attest-runsc.json`](../../docs/results/lr-attest-runsc.json), all 33 runsc records behind the attestation table, and [`lr-task-records.json`](../../docs/results/lr-task-records.json), the 9 task records whose output digests equal P2.1's. |
| [`exec_frames.py`](exec_frames.py) | VM root | Attaches a typed `execve`/`connect`/`socket` trace to one runsc container and prints decoded exit frames. Failed `execve` (ENOENT, both direct and from a subprocess) exits with `result 0, errorno 0`. `socket(AF_VSOCK)` gets EPERM and emits no frame. A blocking `connect` exits with `errorno 101` and the decoded `inet 10.0.0.1:9`. |
| [`exec_frames_raw.py`](exec_frames_raw.py) | VM root | The same with raw `syscall/sysno/59` and `42` points: failed `execve` also exits with `errorno 0`, so switching to typed points loses nothing. |
| [`outage_watch.py`](outage_watch.py) | VM root | Deletes the live seccheck session after N allowed model calls in the newest run. With N=2 during `lr-q4-outage-01`, the host made exactly 2 POSTs and the 4 later requests were refused before dispatch. |
| [`snap.sh`](snap.sh), [`orphan.sh`](orphan.sh), [`orphan_ps.sh`](orphan_ps.sh) | VM root | Guest state after an operator Ctrl+C on the host client: the relay process is gone, while one sandbox remains with only PID 1, the trace sink dropping events and no scorecard. |
| [`vsock.sh`](vsock.sh) | VM root | Opens and closes a vsock connection to the host listener at CID 2, port 45447, as `root` and as `nobody`. Both connected and nothing was sent. The agent's TLS key in `/run/incus_agent` is root-only. The [follow-up](../88e5744-live/README.md) showed that incusd answers 401 without that certificate. |

The fork-burst bisection used `docker run --runtime=runsc` with the hardening flags of `run_held_container` and the commands quoted in the study. Under `--pids-limit 128`, 48 children survived and 52 ended the sandbox with exit 2. `--ulimit nproc=32` stopped at 31 with EAGAIN under both runsc and runc.
