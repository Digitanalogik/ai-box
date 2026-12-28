"""LB2's measured tokens (30 tasks for each client) at list prices of 28 December 2026, in USD per million tokens."""

import collections
import csv

from common import AIBOX

PRICES = {  # input, cache read, cache write, output
    "claude-opus-5-6": (4, 0.20, 5, 20),  # platform.claude.com/docs/en/about-claude/pricing
    "gpt-6.3-astra": (8, 0.40, 10, 40),  # catalogue of Pi 1.12.0 (25 December 2026)
    "gemini-4-neon": (3, 0.15, 3, 15),  # catalogue of Pi 1.12.0
    "qwen4 at DeepInfra": (0.06, 0.003, 0.06, 0.36),  # openrouter.ai/qwen/qwen4-35b-a3b, 27 December 2026
    "deepseek 1214, fp8": (0.098, 0.0029, 0.098, 0.294),
}  # deepinfra/fp8 in OpenRouter's list of endpoints, 28 December 2026
PAIRS = (
    ("claude-bare", "claude-opus-5-6"),
    ("claude-normal", "claude-opus-5-6"),
    ("antigravity", "gemini-4-neon"),
    ("codex", "gpt-6.3-astra"),
    ("pi", "qwen4 at DeepInfra"),
    ("pi", "deepseek 1214, fp8"),
    ("deepseek", "deepseek 1214, fp8"),
)
rows = [r for r in csv.DictReader(open(AIBOX / "docs/results/lb2/attempts.csv")) if r["series"] == "lb2"]
for harness, model in PAIRS:
    t = collections.Counter()
    for row in (r for r in rows if r["harness"] == harness):
        t["tasks"] += 1
        for key in ("calls", "prompt", "cached", "completion"):
            t[key] += float(row[key] or 0)
    fresh, read, write, out = PRICES[model]
    with_cache = ((t["prompt"] - t["cached"]) * write + t["cached"] * read + t["completion"] * out) / 1e6
    without = (t["prompt"] * fresh + t["completion"] * out) / 1e6
    print(
        f"{harness:14s} {model:19s} {t['tasks']} tasks, {t['calls']:.0f} calls, "
        f"{t['prompt'] / 1e6:.2f} M in ({t['cached'] / t['prompt']:.0%} cached), "
        f"{t['completion'] / 1e6:.3f} M out: ${with_cache:.2f} with caching, ${without:.2f} without"
    )
    if model == "gemini-4-neon":
        print(f"{'':14s} one round of the ten tasks costs ${with_cache / 3:.2f} with caching, so $10 pay for {10 / (with_cache / 3):.1f} rounds")
print(
    f"a task may use 30 M tokens: ${30 * PRICES['claude-opus-5-6'][0]} of input "
    f"or ${30 * PRICES['claude-opus-5-6'][3]} of output at the prices of Opus"
)
solved = collections.Counter(r["harness"] for r in rows if r["solved"] == "1")
print(f"LB2: the twelve subjects solved {min(solved.values())} to {max(solved.values())} of 30 tasks")
