# ADR-0001: Empirical `D1` Runtime & Sensor Decision (`gVisor runsc + seccheck`)

- **Date:** 2026-12-16 · **Status:** Accepted · **Refs:** `D1`, `D4`, `D37`, `M2.1`–`M2.3`
- **Evidence:** [d1-gvisor-spike-2026-12-16.md](../results/d1-gvisor-spike-2026-12-16.md) (live offline Incus KVM VM `agent-sandbox-lab`)

## Context

`D1` required an empirical, timeboxed (`48 h`) live decision between adopting upstream **gVisor (`runsc`) + `seccheck` remote sink** inside the disposable LAN-isolated Incus KVM VM versus pivoting to plain `runc` + KVM VM + RO mounts + frozen Export Gate. The pre-committed acceptance gate ([ROADMAP.md](../ROADMAP.md) §5.5) was: **GO `gVisor`** if `ignore_setup_error: false` refuses outage startup, natural `EROFS` is externally observed, `dropped == 0`, developer tools work cleanly, and wall-clock overhead is `< 2–3×`.

## Decision

**Adopt `gVisor (runsc release-20261207.4, systrap)` + `seccheck` `SOCK_SEQPACKET` remote sink** as the `D1` target container runtime & external syscall sensor inside the LAN-isolated Incus KVM VM (`agent-sandbox-lab`).

## Empirical Basis (All Gates Passed)

- **M2.1 Preflight:** Pinned upstream `runsc release-20261207.4` (SHA-512 verified `gvisor.tar.zstd`, SHA-256 `22d81b72...06d9a8c4`) passed live `tools.runsc_preflight` with `"status": "metadata_verified"`, `0` missing trace points, `0` reasons.
- **M2.2 Canary & Fail-Closed Outage:** Missing receiver socket refused container boot (`exit 128`, `ignore_setup_error: false`). Live `idle` (`9/9` frames → `IDLE_PATTERN_ONLY`) and `erofs` (`11/11` frames → `EROFS_OBSERVED`, `pathname="/ro/canary"`, `errorno=30`, `result=0`) decoded with `0` wire errors and `dropped: 0` in both headers and `runsc trace list`.
- **M2.3 Real `git` + `pytest` Workload (5 repeats, fixed order, `agent-sandbox/base:dev`):**
  - `runc`: p50 `291.7 ms`, p95 `301.9 ms` (`p95 = max` of 5 samples)
  - `runsc` plain: p50 `486.2 ms` (`1.67×`)
  - `runsc + seccheck` (full Python protobuf decode): p50 `510.4 ms` (**`1.75×`**), p95 `520.3 ms` (**`1.72×`**) — `seccheck` adds **`+5.0%`** over plain `runsc`.
  - **22,578 observed frames, `0` observed drops, `0` decode errors:** `0` wire-header drops across all 5 timed runs (`5 × 3,759 = 18,795` frames) and `0` sink drops in `runsc trace list` (plus `0` header drops) on the dedicated paused audit run (`3,783` frames, ~7.4k frames/s); `docker --runtime=runsc` (`git 2.39.5`, `pytest 8.3.5`, `python3`) **PASS**.

## Consequences & Honest `I10` Boundaries

1. Keep the disposable Incus KVM VM (`P0.1` ACLs + `runsc-ready` snapshot) as the outer host/LAN containment boundary; `runsc + seccheck` provides defense-in-depth and real external syscall telemetry inside the VM.
2. `runsc --network=none` bind-mounts `<root>/null-netns`, so orchestration must share a persistent `--root` directory rather than per-container temp dirs.
3. Consumers of gVisor `SYSCALL_OPEN` exit frames must check `exit.errorno` (gVisor emits `result=0, errorno=30` on VFS `EROFS`, not `result=-1`).
4. **Honest scope (`I10`):** This closes `D1`/`M2` on unarmed Python+`git` (~7.4k frames/s). Very heavy I/O bursts (>50k syscalls/s) were not benchmarked. P1, P2.1 and the [2026-12-18 live round](../results/live-round-2026-12-18.md) have since run Pi with real local models. Stage-1 `runtime_verified` stays `False` by design.
5. **Observed 2026-12-18 (runsc, systrap):** Docker's `--pids-limit` counts the Sentry's host tasks. At 128, about 50 sandboxed processes end the sandbox instead of returning EAGAIN. gVisor enforces `RLIMIT_NPROC`.
