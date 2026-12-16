# Pre-Key Attestation Latency Measurement (2026-12-16)

**Claim under test:** `docs/architecture.md` invariant `I3` — pre-key `/proc/<pid>` isolation attestation checks mounts, `CapEff=0`, `NoNewPrivs=1`, `Seccomp=2`, UID/GID and IPv4/IPv6 routes "in `<1 ms`". The claim was never measured before this log: `orchestrator/attest.py` contains no timing code and the benchmark records only the boolean `attestation_ok`.

## Scope

| Scope | In claim? | What it measures |
|---|---|---|
| S-A `attest.attest_snapshot` | yes | verdict computation over in-memory evidence (mount/status/network regex checks + SHA-256) |
| S-B `attest.attest_pid` | yes (the documented path) | full external evidence path: dirfd-pinned `/proc/<pid>` reads (`stat`, `mountinfo`, `status`, `net/{route,ipv6_route,dev}`), `/proc/<pid>/root` mode resolution, PID-stability re-check + verdict |
| `_ensure_frozen` (`docker pause`+`inspect`), `proc_plus_docker_inspect` fallback, container start, key issuance | **no** | subprocess/runtime orchestration — explicitly excluded from the claim |

Assertion policy: median (p50) < 1 ms. Not a p99/service-level claim — single-sample outliers (GC/scheduler) up to ~3 ms are observed and tolerated by design.

## Environment

- Tatu's workstation (**Tier 1**, not the dark VM): Python 3.14.4, Linux 7.0.0-48-generic, 32 cores.
- S-B runs against the measuring process's own PID; the verdict is legitimately `False` (a host process does not satisfy the isolation spec), but the full mechanism executes — all three checks, SHA-256, every procfs read and the PID re-verification.

## Commands & results (unmocked, real output)

```
$ python3 -B -m tools.attest_latency
host: python 3.14.4 / 7.0.0-48-generic / 32 cores
scope                                 repeats    p50_us    p95_us    max_us
S-A attest_snapshot (check)              3000      23.6      36.1     108.9
S-B attest_pid (full /proc path)         1000     216.8     309.6    2243.1
live verdicts: snapshot=True pid=False (False on a host PID is expected)
claim p50 < 1000 us: PASS
exit=0
```

Repeat confirmation (`--repeats 2000`): S-A p50 23.6 µs (6000 repeats), S-B p50 211.1 µs / p95 231.8 µs (2000 repeats), `PASS`, `exit=0`.

## Interpretation

- The documented `<1 ms` check holds at p50 with **~4.6× margin** for the full evidence path (S-B 216.8 µs) and **~42× margin** for the pure verdict computation (S-A 23.6 µs).
- The 2243.1 µs / 3100.6 µs single-sample outliers are exactly why assertions and this log use p50, never per-sample or p99.
- Tier-1 regression guard: `tests/test_attest_latency.py` (2 tests, +0.052 s in `make check`) encodes p50 < 1 ms for both scopes.

## Honest claims (I10)

- `runtime_verified=false`. Workstation measurement; no Tier-3 VM re-run yet (optional follow-up).
- No p99/service-level claim ("Ei p99- tai palvelutasoväitettä").
- The S-B host-PID verdict is `False` by design; timing measures the mechanism. Success-path timing on a real held container remains covered by Tier-2/3 runs.

## Follow-ups

- `docs/fi/ESITTELY.md:25`, `docs/fi/KAAVIOT.md:29`, `docs/images/04-ylatason-arkkitehtuuri-fi.svg:40`, `docs/images/05-kerroseristys-ja-eteneminen-fi.svg:24` still carry the bare `<1 ms` claim (owner deferred fi/SVG sync out of this slice).
- Optional: re-run inside the Tier-3 dark VM; optional per-run `attestation_latency_ms` instrumentation in `RunResult`/scorecard (owner deferred: Option A).