# Scripts behind the studies

Two folders are tools that we still use. They will move to `tools/` ([M3.24](../docs/ROADMAP.md#open-work)). The others belong to one study each and stay as they were when it was made. Their names contain the commit in [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev) that was tested.

| Folder | What it is for |
|---|---|
| `live-benchmark/` | **In use.** Builds the images for a series (`build_images.sh`) and rehearses it without a model (`rehearse.py`) |
| `claude-code/` | **In use for new clients.** Records what a client sends, breaks a run on purpose, measures memory and compares two APIs |
| `antigravity/` | **In use for Antigravity (`agy`).** Records the Gemini wire contract (`record_requests.py`) and runs live failure controls including fail-closed workspace/input guards (`live_controls.py`) |
| `lb3/` | Simulates what the [planned comparisons of LB3](../docs/results/lb3-study-plan-2026-12-27.md#8-analysis) can find |
| [`cloud-models/`](cloud-models/README.md) | Repeats the tests of the [study of cloud models](../docs/results/cloud-models-study-2026-12-28.md) at `8016cb9`, and simulates our rule for a "clear" difference with harder tasks |
| `0fc7bc0-live/`, `88e5744-live/` | [Supervised live round](../docs/results/live-round-2026-12-18.md) and its follow-up |
| `05ecb43-live/` | [Live confirmation of sampling and usage](../docs/results/l4-live-2026-12-18.md) |
| `27d9844-live/` | [Pi against Hermes](../docs/results/harness-compare-2026-12-18.md) |
| `ctx-e16a196/` | [Large-context check](../docs/results/ctx-131072-2026-12-19.md) |
| `m34-99d0335/` | [First run of DeepSeek Harness](../docs/results/ds-s1-02.md) and the origin of its package |
