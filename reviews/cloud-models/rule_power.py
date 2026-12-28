"""What could the project's own rule for a "clear" difference find with more hard tasks (M3.37)? Arithmetic only, no benchmark run.

  python3 -B reviews/cloud-models/rule_power.py        # about a minute. The random numbers are fixed.

Four clients run each task three times. They are equally good, or one of them is worse by 20 points on every hard task. A new hard task gets
the solve rate of one of the five hard tasks of LB2, drawn at random. The rule is `_pairwise` in tools/bench_series.py, unchanged.
Results: section 7 of docs/results/cloud-models-study-2026-12-28.md
"""

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import bench_series as series  # noqa: E402

EASY = [179 / 180] * 5  # S1 to S5 in LB2
HARD = [34 / 36, 18 / 36, 31 / 36, 29 / 36, 25 / 36]  # S6a, S6b, S7, S8 and S9
CLIENTS = ("first", "second", "third", "fourth")
SERIES = 2_000


def simulate(case):
    """One series: (share of the first client's pairs that are clear and against it, any of 6 pairs clear, any of its 3 pairs clear)"""
    new, gap, seed = case
    rng = random.Random(seed)
    easy, hard = (EASY, HARD) if new is None else ([], [rng.choice(HARD) for _ in range(new)])
    solved = {}
    for client in CLIENTS:
        rates = easy + [max(0, rate - (gap if client == CLIENTS[0] else 0)) for rate in hard]
        for task, rate in enumerate(rates):
            for number in (1, 2, 3):
                solved[client, task, number] = int(rng.random() < rate)
    pairs = series._pairwise(solved, CLIENTS)
    own = [pair for name, pair in pairs.items() if name.startswith(CLIENTS[0])]
    against = sum(pair["clear"] and pair["difference"] < 0 for pair in own) / len(own)
    return against, any(pair["clear"] for pair in pairs.values()), any(pair["clear"] for pair in own)


def share(pool, new, gap, column):
    return sum(row[column] for row in pool.map(simulate, [(new, gap, seed) for seed in range(SERIES)], chunksize=20)) / SERIES


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:
        for name, new in (("the ten tasks of LB2", None), ("10 hard tasks", 10), ("40 hard tasks", 40)):
            print(
                f"{name}: a client that is worse is found in {share(pool, new, 0.2, 0):.0%} of its pairs. "
                f"With equal clients at least one of 6 pairs looks clear in {share(pool, new, 0, 1):.0%} of the series, "
                f"or in {share(pool, new, 0, 2):.0%} if only three pairs are planned.",
                flush=True,
            )
