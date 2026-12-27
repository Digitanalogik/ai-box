# ADR-0015 — Pi may use its whole window for one reply, and a task gets six hours

- **Date** 2026-12-27
- **Status** Requested by Tatu: the whole window and 60 minutes per reply for Pi, and six hours for the whole task. Points marked † are Claude's additions. Accepted with the merge on 2026-12-27. For new series it replaces the reply limits of Pi in point 4 and the limits in point 6 of [ADR-0012](0012-lb2-hard-tasks-and-cache-per-client.md), and the 64,000 tokens in point 6 of [ADR-0013](0013-sampling-per-model.md).

## Why

LB3 measures how much each model writes with Pi before it is done. A limit on the output would hide exactly that. Until now a reply ended after 64,000 tokens or ten minutes, and a task after one hour.

## Decision

1. **Pi may write up to 262,144 tokens in one reply**, as many as its window holds. The limit differs from call to call: Pi asks for what the conversation leaves free, less a reserve of 4,096 tokens or, if that is more, 15 % of the conversation.
2. **One reply of Pi may take 60 minutes.** To fill the whole window in that time, a model has to write 73 tokens per second. Pi 1.10.0 has no limit of its own for a whole reply. It gives up after five minutes without a single token.
3. **A task may take six hours**, with every client. That is room for almost six replies of maximum length.
4. **S1 to S5 get 30,000,000 tokens like the hard tasks**†, because the budget counts the whole conversation again with every call. With the 2,000,000 they had, a model that writes 5,000 tokens in every reply would have been stopped after 20 calls. The limits of 100 and 400 calls stay.
5. **All other clients stay at 64,000 tokens and ten minutes per reply**†, Cline at 32,000, and the host relay refuses more. None of them was tried with longer replies, and Claude Code gives up by itself after 15 minutes. A series that compares Pi with other clients needs the same limits for all of them first.
6. **What carries it has grown with it**†. The relay takes 128 MiB for one reply (16 before): Radiance sends an event of 250 to 300 bytes for every one to four tokens, so up to 73 MiB for a whole window. The gateway and the profile `dev-strict` allow 262,144 tokens per reply. The other profiles stay at 64,000.
7. **After the client's time is up, the VM has three minutes for the rest**† (one before). If the agent's program hangs, the verifier waits for it too. With one minute, such an attempt was invalid and would have been repeated.
8. **Every request is checked**†. An attempt counts only if Pi asked for as much as point 1 says, so an old image shows at the first call, and only if the model service had the whole window and no cap below it. `probe` checks the service before a series.

## Consequences

- A model that repeats itself without end stops when the window is full, after about half an hour at 140 tokens per second. The attempt counts, with the reason `context window full`.
- A program that never ends can hold a run for six hours, because Pi sets no time limit for shell commands.
- A reply that is cut after its own hour ends the attempt as `response limit`, and one that is cut at the end of the task's time as `time limit`. In both cases the host ends the session, so the agent's work is not kept ([ADR-0014](0014-keep-what-the-agent-wrote.md)).
- Pi reserves the whole rest of its window with every call. Single runs therefore get 2,000,000 tokens by default (200,000 before). A run of Pi without the relay needs a larger `--budget-tokens`.
- In LB1 and LB2 no reply of Pi came near the old limits: the longest had 29,711 tokens. Series up to LB2 keep their verdicts.
