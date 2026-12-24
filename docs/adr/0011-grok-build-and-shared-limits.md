# ADR-0011 — Add Grok Build, formerly Cursor CLI, and raise two limits for every client

- **Date** 2026-12-23
- **Status** Accepted by Tatu on 2026-12-23 for the branch `feat/adapter-grok` ([study and plan](../results/grok-build-design-2026-12-23.md)). Built and measured there, not merged. Whether AI Box supports the client is open ([results](../results/grok-build-study-2026-12-23.md)), and so is the question of the vendor's terms in point 7. Tatu allowed the push of the branch on 2026-12-24. [ADR-0013](0013-own-limits-for-grok-build.md) replaces points 2 and 3, and [ADR-0014](0014-grok-build-over-responses.md) the API and the unchanged gateway in point 1.

## Context

Cursor's command-line agent continues as Grok Build. Version 2.0.25 solved S1–S5 over the Chat route that eight clients already use, with scripted replies. It runs 66 processes and threads (80 without a setting of our image), sends two calls at its start, and needs more than 512 MiB. The common limits are 64, 1 and 512 MiB.

## Decision

1. Add the harness ID `grok-build`: Grok Build CLI `2.0.25`, unmodified, over Chat. The gateway's code stays as it is. The client runs only when it is named, and its results stay apart from LB1, like those of Codex, Claude Code and Antigravity.
2. Raise two limits **for every client**: processes from 64 to 96, and calls in flight on the relay route from 1 to 2. The limit of 256 host tasks stays. The relay still sends the model one call at a time, so the second one waits there for up to 300 s. The gateway therefore waits 630 s for a reply instead of 330. A waiting call is dropped if the gateway closes it, so a stop also ends calls that were cleared before it.
3. The memory default stays at 512 MiB. A series with Grok Build gives **every** client 1024 MiB through `--memory-mib`. This replaces point 4 of [ADR-0009](0009-configurable-memory-limit.md), which would raise the default for a client that most series do not contain.
4. The client unpacks 385 MB at its first start. The image does that at build time, checks every file against the vendor's list, and sets whole seconds as file times, also in the client's own list of times. The program itself is not changed. The alternative was a large `/tmp` that can run programs, which would weaken the box.
5. Pins owned by root turn off hosted models, updates, uploads, telemetry, web access, subagents and the settings of other clients. The wrapper never passes `--trust`.
6. Work only from public documentation, the shipped guide and requests to our own endpoint. Never reverse engineer the program.
7. Publish results only with everything others need to repeat the tests, as Cursor's terms ask, and only after Tatu has decided. xAI's consumer terms of 2026-10-27 say nothing about benchmarks. They send developers and businesses to the Enterprise Terms, which we have not read yet.

## Consequences

Results from before this change are not directly comparable with later ones, as after the change of the process limit for Codex. Every client can now have a second call in flight. The budget is still reserved for each call before it leaves, and each call still needs its own clearance.

At 96, a burst of small programs reaches 224 of the 256 host tasks, gets an ordinary error, and the sandbox lives on. The next client that needs more processes needs another decision, not a higher number. A burst of Python copies takes about 7 MiB for each, so at 512 MiB the memory limit ends the sandbox first. With 100 MiB in use that already happened at 64.

Grok Build gives up its title call 25 s after sending it, even while the reply arrives. For every other reply it waits at least 290 s. The relay cannot leave out one reply and go on, so a call that the client gives up ends the session, and a series repeats it. Both local models answer the title call in 0.3 to 1.3 s at every thinking level, and in every recorded session it went out before the long first call.

When a session is aborted, a second call can still be on its way to the host. The host now reads it to its end, because Incus does not stop before that. Without this, the whole series stopped and the session's usage record was lost.
