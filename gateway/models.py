"""The models we measure: the thinking levels each one runs at, and the sampling recommended for it (ADR-0013).

To compare another model, add it at the end. The gateway, the host relay and the series tool read this table. When a series runs a
model twice in a row, it loads the first other one here in between, to empty the cache.
"""
from __future__ import annotations

from typing import NamedTuple


class Model(NamedTuple):
    levels: tuple  # from the lowest to the highest. Runs without thinking are left out (ADR-0007).
    sampling: dict  # every value that the relay sends, by its name in the API of the model service


# Draws from what the model predicts, unchanged. top_k 0 and min_p 0 cut nothing off.
NEUTRAL = dict(temperature=1.0, top_p=1.0, top_k=0, min_p=0.0, presence_penalty=0.0, frequency_penalty=0.0, repetition_penalty=1.0)
_QWEN = dict(NEUTRAL, top_p=0.95, top_k=20)

MODELS = {
    "qwen4": Model(("low", "high", "xhigh"), _QWEN),
    "qwen38": Model(("low", "medium", "xhigh"), _QWEN),
    "swift-qwen4-df2": Model(("xhigh",), _QWEN),  # made for this level. Tatu leaves the others out.
    "inkling": Model(("minimal", "low", "medium", "high", "xhigh"), NEUTRAL),  # "max" gives the same prompt as "xhigh"
    "muse15": Model(("low", "medium", "high", "xhigh"), dict(NEUTRAL, top_p=0.95, top_k=64)),
    "mistral-5-nano": Model(("low", "high", "max"), dict(NEUTRAL, min_p=0.005)),
    "qwen4-df2-1215": Model(("low", "high", "xhigh"), _QWEN),  # a later release. Its file has the same prompt template and sampling.
}
