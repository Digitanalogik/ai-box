"""What can the 28 planned comparisons of LB3 find? Simulates series with made-up differences and applies our own rule.

  python3 -B reviews/lb3/planned_pairs.py        # about ten seconds. The random numbers are fixed.

The solve rates per task are those of LB2, rounded. Results: section 8 of docs/results/lb3-study-plan-2026-12-27.md
"""
import itertools, random, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gateway.models import MODELS  # noqa: E402
from tools import bench_series as series  # noqa: E402

RATES = dict(S1=1, S2=1, S3=.99, S4=1, S5=1, S6a=.94, S6b=.5, S7=.86, S8=.81, S9=.93)
HARD, FILES = ("S6a", "S6b", "S7", "S8", "S9"), ("qwen4", "qwen4-df2-1215")
PAIRS = [[model, level] for model, known in MODELS.items() for level in known.levels]
ENDS = {model: (series.label(model, known.levels[0]), series.label(model, known.levels[-1])) for model, known in MODELS.items()}
LEVELS = [ends for ends in ENDS.values() if ends[0] != ends[1]]
TOPS = [frozenset(pair) for pair in itertools.combinations([top for _, top in ENDS.values()], 2)]
CASES = {
    "all equally good": lambda task, model, level: 0,
    "every lowest level 20 points worse on hard tasks": lambda task, model, level: .2 * (level == MODELS[model].levels[0]),
    "every lowest level 40 points worse on hard tasks": lambda task, model, level: .4 * (level == MODELS[model].levels[0]),
    "the newer file 10 points worse on hard tasks": lambda task, model, level: .1 * (model == FILES[1]),
    "the newer file 30 points worse on hard tasks": lambda task, model, level: .3 * (model == FILES[1]),
}


def simulate(worse, rng):
    """One series: (clear level pairs, clear pair of files, its interval, clear pairs of top levels, clear pairs of all 231)"""
    solved = {(task, model, level, number): rng.random() < RATES[task] - (worse(task, model, level) if task in HARD else 0)
              for model, level in PAIRS for task in RATES for number in (1, 2, 3)}
    found = series._by_model(solved, PAIRS)
    clear = {frozenset(name.split(" - ")) for name, pair in found["levels"].items() if pair["clear"]}
    files = found["models"][" - ".join(FILES)]
    return sum(frozenset(pair) in clear for pair in LEVELS), files["clear"], files["interval"], sum(pair in clear for pair in TOPS), len(clear)


def describe(name, count=2_000):
    rng = random.Random(20261227)
    runs = [simulate(CASES[name], rng) for _ in range(count)]
    return (f"{name}\n  level pairs clear {sum(r[0] for r in runs) / count / len(LEVELS):4.0%}   files clear {sum(r[1] for r in runs) / count:4.0%}, within 10 points "
            f"{sum(max(map(abs, r[2])) <= .1 for r in runs) / count:4.0%}   any planned pair {sum(r[0] + r[1] + r[3] > 0 for r in runs) / count:4.0%}   any of all pairs {sum(r[4] > 0 for r in runs) / count:4.0%}")


if __name__ == "__main__":
    print(f"{len(PAIRS)} combinations, {len(LEVELS)} + 1 + {len(TOPS)} planned pairs")
    with ProcessPoolExecutor() as pool:
        print(*pool.map(describe, CASES), sep="\n")
