# ADR-0013 — Give Grok Build limits of its own

- **Date** 2026-12-23
- **Status** Tatu allowed settings of its own for this client on 2026-12-23. Built on the branch `feat/adapter-cursor`, not merged. Replaces points 2 and 3 of [ADR-0011](0011-grok-build-and-shared-limits.md). Point 2 leaves the gateway's code alone. [ADR-0014](0014-grok-build-over-responses.md) changed it later, for another reason.

## Context

ADR-0011 raised two limits for every client. Since then [ADR-0012](0012-lb2-hard-tasks-and-cache-per-client.md) fixed the conditions of LB2, among them 64 processes, one call in flight and 512 MiB. One client that is measured apart must not change them for the other twelve subjects.

## Decision

| Limit | Everybody | Grok Build | Why |
|---|---|---|---|
| Processes and threads | 64 | 96 | It runs 62 to 66 of them before a test starts. At 64 a helper of its shell tool fails and the task stalls. |
| Calls in flight | 1 | 2 | It asks for a name for the session while it sends the first real call. No documented setting stops that. |
| Memory | 512 MiB | the same | Point 3 |

1. The first two are in `HARNESS_LIMITS` of the [registry](../../images/harnesses/registry.py). The driver refuses more than 96 processes or two calls. The plan of a series records them as `own_limits`.
2. The gateway's code stays as it is. The relay still sends the model one call at a time. The second call waits, so the gateway waits for two replies, 1,230 s instead of 630. The adapter drops a waiting call that the gateway has closed, so a stop also ends calls that were cleared before it.
3. The image sets one worker thread for Tokio and small pools for the two allocators, glibc and jemalloc. That saves about 100 MiB. Without it the kernel ends the client at 512 MiB. Point 4 of [ADR-0009](0009-configurable-memory-limit.md) is in force again.
4. Eight of the 18 tools are off, with the documented `--disallowed-tools`. They need a user who answers or an MCP server, and the sandbox has neither. Every request gets a fifth smaller.

## Consequences

The conditions of LB2 stay as tagged. Results of Grok Build can be read next to them if these differences are named.

The client gives up a reply after 300 s of silence, and no documented setting changes that. In the box a long reply is never silent, because the gateway passes every piece on at once.

The next client that needs more than 96 processes needs another decision, not a higher number: at 128 a burst of forks ends the sandbox.
