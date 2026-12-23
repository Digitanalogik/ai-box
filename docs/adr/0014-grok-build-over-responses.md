# ADR-0014 — Grok Build speaks Responses, so that the model keeps its thinking

- **Date** 2026-12-24
- **Status** Built and measured on the branch `feat/adapter-cursor` ([study](../results/grok-build-lb2-study-2026-12-24.md)), not merged. It changes the gateway, so another model family has to review it first. Replaces the API and the unchanged gateway in point 1 of [ADR-0011](0011-grok-build-and-shared-limits.md).

## Context

Over Chat, Grok Build never sends the model's thinking back. After each tool call the model sees its calls, their results and its short texts, but no longer what it had worked out. Eight of the other clients always send it back.

The vendor documents a setting for services that return the thinking as plain text, `supports_reasoning_text_replay`. It works over Responses only.

Over three rounds of LB2's ten tasks, the client solved 23 of 30 over Responses and 19 of 30 over Chat. It was better in S6a, S7 and S8 and worse in none, with a quarter fewer calls. By the strict rule of the [LB2 plan](../results/lb2-study-plan-2026-12-23.md#8-analysis) this is not a clear difference yet: the 95 % interval goes from 0 to 27 points.

## Decision

1. The client speaks Responses, with that setting.
2. The gateway accepts two more things on this route:
   - **A message without `type`.** This is OpenAI's short form, and its content may be one text instead of a list. The gateway first writes it out in full. Every check and the secret scan then see an ordinary message.
   - **A tool description of up to 16,384 characters** instead of 8,192. The one of Grok's shell tool has 11,898. Chat and Messages have no such limit, and the limits for the whole request stay.
3. Web search is off by a pin in the image. Over Responses the client offers it as an eleventh tool.
4. A command that still runs 60 s after the last answer is stopped, with the documented `--background-shell-timeout`. By itself the client waits for ten minutes and then reports a failure. That turned one solved S9 into a failed one.

## Consequences

Results over Responses are kept apart from those over Chat, as with Codex. The series over Chat stays as evidence.

The thinking also stays in the prompt, so prompts grow faster. If a background command ends after the last answer and starts a new turn, the client leaves out the thinking of the turns before.

A new version has to pass the check `plain` of the [recorder](../../reviews/grok-build/record_requests.py), which fails if a thought does not come back.
