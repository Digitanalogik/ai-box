# Pre-Key Attestation Latency Measurement (2026-12-17)

**Claim under test:** "`<1 ms` `/proc` attestation". `docs/architecture.md` made this claim until P2.1, and it still appeared in the Finnish SVGs and marketing copy. It had never been measured: `orchestrator/attest.py` has no timing code and runs record only the boolean `attestation_ok`.

**Result:** on the `runc` path, a successful attestation of a real container takes **~0.92 ms at the median and 1.0–1.2 ms at p95**. The accurate statement is "about 1 ms", not "`<1 ms`". The gVisor (`runsc`) path, which is the D1 production runtime, was **not measured** in this log.

**Update 2026-12-18.** The [live round](live-round-2026-12-18.md) measured the runsc path on 33 real held containers in a NIC-less run VM. From container start to attested takes 44.9 ms at p50 and 55.1 ms at p95. Of that, the witness `runsc exec` takes 13.4 ms, `docker pause` plus inspect 28.6 ms, and the check 2.4 ms. The key follows 84 ms after container start. Quote "about 45 ms under gVisor" and "about 1 ms under runc" separately.

## Scope

| Runtime path | Attestation call | Measured? |
|---|---|---|
| `runc` (`seccheck=False`) | `DockerOrchestrator._attest_container`: a direct `attest_pid` attempt, then on rootful Docker the in-process `proc_plus_docker_inspect` resolver (`os.lstat` of bind sources over already-fetched inspect data) and a second pinned `attest_pid` with full per-mount checks | **yes** |
| `runsc` (`seccheck=True`, D1 production) | `runsc exec --exec-fd` of the static `ib-attest` probe, plus `runsc state`, plus `attest.attest_runsc` | **not in this log** (offline runsc VM only). Measured 2026-12-18, see the update above. |

Both paths exclude container start, `_ensure_frozen` (`docker pause` + `docker inspect` subprocesses) and key issuance.

On this host (rootful Docker, operator UID 1000), every `runc` attestation took `proc_plus_docker_inspect`. The direct attempt fails with `EACCES` on `/proc/<pid>/root` (~0.24 ms) before the fallback runs. `proc_pid_direct` (rootless Docker or a root orchestrator) was not measured.

## Method & environment

- Code: `master@65b7016`. Host: Tatu's workstation (Tier 2), Python 3.14.4, Linux 7.0.0-48-generic, 32 cores, Docker 29.10.2 (rootful, runc).
- `tools/attest_latency.py` runs `tests.test_e2e_docker` unchanged. Each time the suite attests a real paused container, the tool re-times `_attest_container` 300× on that container. The suite still gets the result of the first call.
- The repeats run on a warm, already-paused container, so they are a **lower bound** for a first cold call.

## Command & output (unmocked, real)

```
$ python3 -B -W error::ResourceWarning -m tools.attest_latency
Ran 7 tests in 10.561s
OK (skipped=1)
host: python 3.14.4 / 7.0.0-48-generic / 32 cores / repeats per container 300
mode                       ok    mounts    p50_us    p95_us    max_us
proc_plus_docker_inspect   True      28     920.1    1194.9    1595.1
proc_plus_docker_inspect   False     29     501.3     554.7    1017.2
proc_plus_docker_inspect   False     29     538.7     564.7     920.7
proc_plus_docker_inspect   False     29     545.0     565.1     595.5
proc_plus_docker_inspect   False     29     539.5     576.9     877.0
proc_plus_docker_inspect   True      28     922.2     987.9    1282.1
proc_plus_docker_inspect   True      28     926.8    1003.6    1428.7
proc_plus_docker_inspect   True      28     925.5     986.4    1458.9
proc_plus_docker_inspect   True      28     924.5    1052.4    1489.1
proc_plus_docker_inspect   True      28     922.0     998.7    1571.9
proc_plus_docker_inspect   True      28     919.0     981.5    1285.0
verified (ok=True): 7 containers, p50 range 919.0-926.8 us, p95 range 981.5-1194.9 us
rejected (ok=False): 4 containers, p50 range 501.3-545.0 us, p95 range 554.7-576.9 us
tier2 suite: OK (7 tests)
exit=0
```

The skipped test is `test_runsc_read_only_control_and_outage` (offline runsc VM only). Two earlier runs on the pre-P2.1 code (`addd3f5`) gave the same verified-path figures: p50 915–946 µs, p95 965–1189 µs.

## Interpretation & honest limits (I10)

- On `runc`, a verified container costs ~0.92 ms at p50 and up to ~1.2 ms at p95. A rejected one (the misconfigured-mount tests) costs ~0.5–0.55 ms, because the checks stop at the first violation.
- About a quarter of the verified-path cost (~0.24 ms) is the direct attempt, which always fails on rootful Docker. Skipping it there is a possible optimisation, but it is not made here.
- **Pitfall to avoid:** timing `attest_pid` on a host PID (or on the 2-mount `GOOD` test fixture) gives ~0.2 ms. That figure is wrong for this claim: on a host PID, `_mounts()` rejects the mount table, the per-mount `/proc/<pid>/root` resolution is skipped, and only an early-exit path gets timed.
- This is not a release gate. No timing assertion is in `make check` (Tier 1 has no container, and timing is load-sensitive). Re-run the tool when attestation code changes or before quoting a number.
- `runtime_verified=false` for the Tier-3 VM and gVisor. No p99 or service-level claim is made.

## Changes made with this log

- The number was removed from `docs/images/04-ylatason-arkkitehtuuri-fi.svg` and `docs/images/05-kerroseristys-ja-eteneminen-fi.svg`, because it does not hold for the production runtime.
- Follow-up (owner): marketing copy should say "about 1 ms on `runc`" or drop the number. The gVisor figure (about 45 ms) is in the 2026-12-18 update.
