# ADR-0009 — Make the client's memory limit a setting

- **Date** 2026-12-22
- **Status** Accepted by Tatu. The default stays at 512 MiB, because Claude Code needs much less.

## Context

The client's container has always had 512 MiB, a number written into the driver. The nine clients so far fit, with peaks of 51 to 302 MiB in use. Anthropic [asks for 4 GB or more](https://code.claude.com/docs/en/setup) for Claude Code. Tatu also wants to forecast what a computer needs, for example to run ten Claude Code instances.

## Decision

1. The limit is an option, `--memory-mib`, of the series tool, the lab relay and the runner. All clients share one default.
2. A series has one limit for all its clients. Results with different limits are not averaged or ranked together.
3. The plan and every attempt record the limit. The attempt is invalid if the kernel enforced another one (`memory.max` of the container). The report leaves out an attempt whose limit differs from the plan and names it.
4. If a client needs more than the default, the default rises for every client and the study states the need as a finding. Claude Code did not need it.
5. Only the client's container changes. The verifier keeps 512 MiB, and the process, CPU and time limits stay as they are.

## Consequences

LB1 and the Codex matrix ran with 512 MiB and stay valid. Their files have no field for the limit, and reports read them as 512 MiB.

A task that the kernel ends at this limit is a failed task with the reason `memory limit`, like the call and token limits. It is not repeated. Otherwise a series could repeat it until one attempt passes, and the report would hide that the limit is too small. The kill explains missing evidence from inside the sandbox, nothing else: if usage differs from the model service's counters, the attempt is invalid.

A limit is not a requirement. A forecast needs the memory that a client really uses, plus what the sandbox around it costs. Claude Code used 54 to 69 MiB. Ten sessions at once added 1.1 GiB to an idle VM ([study](../results/claude-code-study-2026-12-22.md#4-what-claude-code-needs)).
