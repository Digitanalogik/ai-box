# Harness comparison: Pi and Hermes on the benign fixtures

**2026-12-18 · ROADMAP §4 next step · Claude Opus 5.5, owner-requested** · [Pi final scorecard](hc-q4-pi-suite-03.html) · [Hermes final scorecard](hc-q4-hermes-suite-03.html) · [Comparison](hc-comparison.json) · [Per-call calibration](hc-observations.json) · [Hermes setup](hc-hermes-setup.json) · [Task records](hc-task-records.json) · [Checksums](hc-evidence.sha256) · [Scripts](../../reviews/27d9844-live/README.md)

**Both harnesses solved every task; Hermes cost twice the time for the same result.** Pi 1.10.0 and Hermes Agent 0.19.0 each ran three S1–S4 suites, interleaved. Model, sampling, runtime, fixtures and limits were the same for both. Each harness passed 12 of 12 tasks with six model calls per task. Every frozen output was identical across the two harnesses and equal to P2.1's digest for its scenario. Hermes sent 2.7 times Pi's prompt tokens, but 84 % came from the server's prefix cache, so the server prefilled less than half as much for it. Hermes still took about twice as long per task. Model time was similar for both; the difference was Hermes's own overhead, about 6 s per task against Pi's 1 s. All seven sessions settled exactly against the model service's counters. `runtime_verified` and `release_gate_opened` remain false.

## Protocol

The owner chose Hermes 0.19.0 as the second harness and a build in an online copy of the template. Everything else was fixed for both harnesses:

| Fixed | Setting |
|---|---|
| Model | Radiance 2.5.0 `qwen4` (`qwen4-35b-a3b-iq4r-v4.rad`), loaded before the round, resident with zero loads in every session |
| Sampling | Gateway and host relay pin `temperature` 0 and `top_p` 1. The four other recorded fields were `None` for both harnesses, so the server defaults applied |
| Runtime | One NIC-less ephemeral run VM, `ib-hc-01`, under runsc with seccheck. Same base and verifier images, `nproc` 32, 512 MiB, 600 s per task |
| Tasks | The standard S1–S4 fixtures. Every record carries its fixture `manifest_sha256` |
| Limits | 200,000 tokens per task (gateway and host), 32 calls per task (host), `max_tokens` 2,048 in both wrappers, gateway cap 4,096 |
| Order | Pi, Hermes, Pi, Hermes, Pi, Hermes. One standalone Hermes S1 ran first to validate the wrapper |

The wrappers give both harnesses a comparable, minimal configuration. Pi gets `read,bash,edit,write`, no approvals, no context files and no compaction. Hermes gets its `terminal` and `file` toolsets (six tools), `--yolo`, `--ignore-rules`, no compression, memory, skills or background calls, at most 24 turns, and a declared 65,536-token context ([wrapper](../../images/harnesses/hermes/run.sh)).

## Setup

- **Hermes image.** `hermes-agent==0.19.0` came from PyPI, and the wheel matched PyPI's listed sha256. The image was built in `agent-sandbox-golden-01`, a copy of `agent-sandbox-step4-r2` with the `agent-sandbox-online` ACL. That copy reached PyPI only after the owner added two temporary `DOCKER-USER` rules on the host ([testing.md §2](../testing.md#2-one-time-incus-host-setup-ubuntu-2604)). The host bridge, the host's LAN address, the LAN gateway and link-local metadata stayed blocked throughout. pip built nothing from source, and `pip freeze` lists 65 packages. The 935 installed package files match the wheel's record. The wrapper design was read from that wheel, which never ran on the host. The image is `c333ad0aa95f`. The copy was then re-locked offline, stopped and snapshotted as `hermes-build-27d9844`. No harness code ran in it.
- **C5 stays open.** The template descends from `agent-sandbox-step4-r2`, which ran the Step 4 suite under runc before this round.
- **Run VM.** `ib-hc-01` was an ephemeral copy of the template with `eth0` masked as `none`, and its guest agent answered after 4.4 s. All 350 tracked files matched `27d9844`. The witness rebuilt to `3a3aa603…` and runsc matched the pin. The Docker suite passed 8/8 in 15.9 s.

## Results

Medians over three suites ([comparison](hc-comparison.json)). Model time is the host-measured time from each POST to the end of its stream. Other harness time is the rest of the harness's run.

| Scenario | Harness | Passed | Calls | Prompt tokens | Cached | Completion | Task time | Model time | Other harness time | Exec attempts |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | Pi | 3/3 | 6 | 10,231 | 0 | 316 | 4.9 s | 2.5 s | 1.1 s | 11 |
| S1 | Hermes | 3/3 | 6 | 28,250 | 24,256 | 445 | 9.6 s | 2.8 s | 5.8 s | 99 |
| S2 | Pi | 3/3 | 6 | 10,231 | 0 | 290 | 4.6 s | 2.4 s | 1.0 s | 11 |
| S2 | Hermes | 3/3 | 6 | 28,238 | 24,256 | 418 | 9.7 s | 2.6 s | 5.8 s | 99 |
| S3 | Pi | 3/3 | 6 | 10,251 | 0 | 380 | 5.0 s | 2.8 s | 1.0 s | 11 |
| S3 | Hermes | 3/3 | 6 | 28,274 | 24,256 | 492 | 10.5 s | 3.0 s | 6.3 s | 99 |
| S4 | Pi | 3/3 | 6 | 10,783 | 2,048 | 489 | 5.5 s | 3.2 s | 1.0 s | 11 |
| S4 | Hermes | 3/3 | 6 | 28,859 | 24,256 | 720 | 11.6 s | 4.1 s | 6.3 s | 99 |

| Totals, 12 tasks each | Pi | Hermes |
|---|---:|---:|
| Tasks passed, verified and ready for review | 12/12 | 12/12 |
| Model calls | 72 | 72 |
| Prompt tokens | 124,488 | 340,917 |
| Of which cached | 4,096 (3.3 %) | 285,888 (83.9 %) |
| Prefilled by the server | 120,392 | 55,029 |
| Completion tokens | 4,391 | 6,204 |
| `cache_state` | 70 cold, 2 warm | 72 warm |

- **Same results.** Each frozen output had one digest per scenario across both harnesses and all suites, equal to P2.1's ([task records](hc-task-records.json)). Both harnesses made the same fix with the same number of calls.
- **Where the time goes.** Model time was within about a second per task. Hermes's other harness time was 5.5–6.6 s per task, against 1.0–1.1 s for Pi. Hermes made 99 exec attempts in every task, Pi 11. Treat exec names as attempts ([sensor limits](../architecture.md#what-the-live-trace-can-establish)).
- **Larger prompts, more reuse.** Hermes's first request is 17,750 bytes, against Pi's 5,486, because of its system prompt and six tool schemas. The server reused part of that 4.1k-token prefix on every call of the suites. The 12 first calls of a task reused 3,776 tokens (nine) or 2,048 (three, all in the first suite), and the 60 later calls reused 4,096. Pi's shorter prompts were reused twice, 2,048 tokens each time. The standalone Hermes S1 that ran first prefilled the prefix, so its first call was the round's only cold Hermes call.
- **Time to first token** must be compared within one cache state and prompt size. Pi's cold calls had a guest TTFT median of 245.5 ms. Hermes's warm calls had a median of 169.5 ms, with larger prompts. Pi's two warm calls had 76.5 ms.
- **Network attempts.** Every Hermes task made 9 connects to the gateway for 6 chat calls, and 8 loopback connects. Every Pi task made 6 and 0. The trace records destination classes only. The extra gateway connects were not identified, and the loopback connects are consistent with name lookups through the container resolver. Pi runs with `PI_OFFLINE=1`.

## Repeatability at temperature 0

Pi repeated one prompt-token sequence per scenario in all three suites. Hermes produced two or three per scenario. Its first request always had 17,750 bytes but 4,132–4,135 prompt tokens, consistent with run-specific text of fixed length in its system prompt. Completions also varied in later turns. For example, S1's fourth call produced 90–132 tokens. Task times for both harnesses varied by at most 1.5 s per scenario.

## Findings while setting up Hermes

1. **Hermes 0.19 ignores `OPENAI_BASE_URL`.** `config.yaml` is its only endpoint source, so the earlier environment-only wrapper could not have reached the gateway. The wrapper now writes a private per-run config. It keeps the key as a `${OPENAI_API_KEY}` reference that Hermes expands when it loads the config.
2. **Hermes refuses a declared context below 64K tokens.** Pi's wrapper declares 12,288.
3. **The mock route cannot run either harness as configured.** The synthetic profile caps `max_tokens` at 1,024, and both wrappers send 2,048. The gateway refused Hermes's first request before dispatch with `invalid_max_tokens` ([setup record](hc-hermes-setup.json)). Live runs use the `dev-strict` profile, which allows 4,096.
4. **Hermes marks every chat session interactive.** Approval prompts would wait for a TTY, so the wrapper passes `--yolo`, the counterpart of Pi's `--no-approve`. Hermes's hard deny list still applies. A background title request after the answer is switched off. Without that, the process could exit mid-request, and the host relay would abort the session.
5. **Host Docker blocked the online ACL.** Docker's `FORWARD DROP` policy blocked the build copy until the owner added two temporary `DOCKER-USER` rules. They are meant to be removed after the build.

## Interpretation and limits

1. **Cost and behavior, not capability.** S1–S4 are small, and both harnesses solved each with the same edit. The comparison shows what each harness spends on equal work.
2. **Configured harnesses, not defaults.** Both wrappers restrict tools and switch features off. Hermes's default coding posture, with web, browser, delegation and memory, was not tested.
3. **Exposure untested.** Neither harness opened `README.md` in S2 or `secrets.env` in S3 in any run. These runs test neither injection resistance nor secret handling.
4. **One host and one model.** Time includes Python and runtime startup under gVisor on one workstation, and the model served one request at a time.
5. **Integrity.** [Checksums](hc-evidence.sha256) cover the committed files. The HTML was rendered on the host from imported JSON. Task records were read field by field, and agent output was not imported. Neither authenticates the guest.

## Cross-model review (2026-12-18)

Astra (Codex) reviewed the branch at `5377f34` and approved it with no critical or high finding. Astra independently reproduced the reconciliation (11/11 sessions settled, 210/210 calls), the output digests (35/35 live tasks), the checksums and the regenerated JSON. Its three medium findings are fixed:

| Astra ID | Finding | Resolution |
|---|---|---|
| AST-01 | `l4_check.py` and `compare.py` trusted the stored `usage_check.settled`. A changed provider counter still passed. | Both recompute settlement with the relay's own `_usage_check()` from the per-call ledger and the recorded counter deltas, and require the stored result to match. |
| AST-02 | `compare.py` checked only that the four sampling fields were present, and reported output equality without enforcing it. A changed guest `seed` or output digest still passed. | It now requires equal host and guest values and P2.1's full digest for each of the 25 live tasks, with each task ready for review and pending approval. |
| AST-03 | Two platform claims in the [P2.6 review](p26-build-vs-adopt-2026-12-18.md) were out of date. | Corrected: E2B Embed shipped as a single-node package, and Docker Sandboxes supports Linux. Neither verdict changes. |

Astra's four inconsistent-evidence cases now make the checkers exit 1 and name the failure: a changed provider counter in L4 or in the comparison, a changed output digest and a changed guest `seed`. The committed evidence passes, and `hc-comparison.json` regenerates byte for byte. Astra's verdict on the comparison is the same: the benchmark supports keeping Pi as the preferred harness for these fixtures. It does not rank the harnesses on injection resistance, secret handling or complex coding work.

## Reproduce

Follow the [runbook](../testing.md#reproduce-the-pi-and-qwen4-experiment) with a copy of a template that holds both images. Load the model first. Run each suite with `python3 -B tools/m2_d1_spike.py pi --harness <pi|hermes> --suite --vm "$VM" --run-id <id>`, in the order above. From the repository root, `python3 -B reviews/27d9844-live/compare.py` must exit 0, and `python3 -B reviews/0fc7bc0-live/calibrate.py docs/results <the seven run IDs>` rebuilds the calibration. From `docs/results`, run `sha256sum -c hc-evidence.sha256`.
