# ADR-0013 — Every model runs with its own levels and its own sampling

- **Date** 2026-12-27
- **Status** The models, their levels and their sampling are requested by Tatu. Points marked † are Claude's additions. Accepted with the merge on 2026-12-27. It replaces the model list of [ADR-0007](0007-models-and-reasoning-levels.md) and the sampling in point 2 of [ADR-0012](0012-lb2-hard-tasks-and-cache-per-client.md).

## Why

The next series compares several models with one client, Pi. Until now one sampling applied to every model, the one that Qwen4 is published with. Other models are published with other values. The defaults of the model service cannot replace them: for Mistral 5 Nano it has a `min_p` of 0, not the recommended 0.005.

## Decision

1. **One table holds the levels and the sampling of each model:** [`gateway/models.py`](../../gateway/models.py). A new model is one line at its end.

   | Name at Radiance | Model | Levels | temperature | top_p | top_k | min_p |
   |---|---|---|---|---|---|---|
   | `qwen4` | [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) | low, high, xhigh | 1.0 | 0.95 | 20 | 0 |
   | `qwen38` | [Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) | low, medium, xhigh | 1.0 | 0.95 | 20 | 0 |
   | `swift-qwen4-df2` | [Swift Qwen4](https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B) | xhigh | 1.0 | 0.95 | 20 | 0 |
   | `inkling` | [Inkling 2 Mini](https://huggingface.co/thinkingmachines/Inkling-2-Mini) | minimal, low, medium, high, xhigh | 1.0 | 1.0 | 0 | 0 |
   | `muse15` | [Muse Glimmer 1.5](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B) | low, medium, high, xhigh | 1.0 | 0.95 | 64 | 0 |
   | `mistral-5-nano` | [Mistral 5 Nano "NemoChonk"](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview) | low, high, max | 1.0 | 1.0 | 0 | 0.005 |
   | `qwen4-df2-1215` | Qwen4-35B-A3B again, in a [newer file](https://huggingface.co/StillDeadcode/qwen4-35b-a3b-iqr-v4) (4-bit L) | low, high, xhigh | 1.0 | 0.95 | 20 | 0 |

   No model gets a penalty: presence and frequency 0, repetition 1.0. The card of Inkling names no sampling, so those values are Tatu's. The two files of Qwen4 hold the same model. The newer one keeps more bits in part of the weights and drafts with DFlash2 instead of the model's own head. Tatu runs both to see whether that makes a difference.
2. **Levels that switch thinking off are left out**, and so are second names for the same level. On our Radiance these are `max` for Inkling and Muse, and `xhigh` for Mistral. Swift Qwen4 runs only at `xhigh`, the level it is made for.
3. **The host relay sends all seven values with every request**†, over what the client asked for, and records them. An attempt counts only if every request carried the sampling of its model and no seed. LB2 sent two of them and checked the service's defaults for the others. What applies to Qwen4 stays the same.
4. **The gateway in the VM sets the model's temperature and top_p**†, the two values that all four APIs have.
5. **A model's name alone stands for all its levels**†: `--models inkling qwen4:high`. Without `--models`, a series runs LB1's two models.
6. **`probe` comes before a series**† and takes the same `--models`. It fails if the service refuses a level or a value, has a smaller window than 262,144 tokens, or cuts replies below 64,000. Radiance does the last without a word.

## Consequences

- Models are compared at the sampling recommended for each, not at equal sampling. A difference between two models includes that.
- The sampling is part of the setup of every attempt and plan. Another value needs a new series.
- All series up to LB2 keep their verdicts.
- With `top_k` 0, Radiance draws from the 1,024 most likely tokens. That is as wide as it gets for Inkling and Mistral.
