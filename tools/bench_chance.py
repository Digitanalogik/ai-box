"""What would chance do? Deals the results of every task out to the clients at random, as if all were equally good.
In a series with several models or levels, "client" means a client with one of them, such as "pi qwen4 high".

  python3 -B tools/bench_chance.py ATTEMPTS.csv SERIES [TASK TO LEAVE OUT ...]

The table comes from tools/bench_export.py. Run this on a pilot too, before the tag: it shows how often our rule finds a
"clear" difference where there is none. The random numbers are fixed, so everybody gets the same figures.
"""
from __future__ import annotations

import csv, math, random, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import bench_series as series  # noqa: E402

COSTS = ("harness_s", "gpu_wh", "completion", "prompt", "calls", "memory_mib")


def load(path, name, without=()):
    """{(client, task, round): row} of one series."""
    with open(path, encoding="utf-8", newline="") as stream:
        return {(" ".join(filter(None, (r["harness"], r.get("model"), r.get("level")))), r["task"], r["round"]): r
                for r in csv.DictReader(stream) if r["series"] == name and r["task"] not in without}


def deal(values, rng):
    """Every task keeps its results, but the clients get them at random."""
    tasks, out = {}, {}
    for key in values:
        tasks.setdefault(key[1], []).append(key)
    for keys in tasks.values():
        drawn = [values[key] for key in keys]
        rng.shuffle(drawn)
        out.update(zip(keys, drawn))
    return out


def totals(values):
    out = {}
    for (client, *_), value in values.items():
        out[client] = out.get(client, 0) + value
    return out


def skill(cells, shuffles, rng):
    """How often equal clients give a "clear" pair, as wide a spread, or a best client as good as the real one."""
    values = {key: int(row["solved"]) for key, row in cells.items()}

    def look(these):
        solved = totals(these)
        return sum(pair["clear"] for pair in series._pairwise(these, sorted(solved)).values()), statistics.pvariance(solved.values()), max(solved.values())
    real, dealt = look(values), [look(deal(values, rng)) for _ in range(shuffles)]
    return dict(clear_pairs=real[0], best=real[2], clear_by_chance=sum(d[0] > 0 for d in dealt) / shuffles,
                spread_by_chance=sum(d[1] >= real[1] for d in dealt) / shuffles, best_by_chance=sum(d[2] >= real[2] for d in dealt) / shuffles)


def cost(cells, key, shuffles, rng):
    """How often equal clients differ as much in time, tokens or memory. Ratios count, so every task has the same weight."""
    values = {cell: math.log(float(row[key])) for cell, row in cells.items()}
    real = statistics.pvariance(totals(values).values())
    return sum(statistics.pvariance(totals(deal(values, rng)).values()) >= real for _ in range(shuffles)) / shuffles


def times(cells):
    """[(client, seconds, ratio to the fastest client, low, high)]: the average ratio per task, with its 95 % interval over the tasks."""
    seconds, tasks = {key: float(row["harness_s"]) for key, row in cells.items()}, sorted({key[1] for key in cells})
    whole, by_task = totals(seconds), {task: totals({key: s for key, s in seconds.items() if key[1] == task}) for task in tasks}
    fastest, out = min(whole, key=whole.get), []
    for client in sorted(whole, key=whole.get):
        logs, rng = [math.log(by_task[task][client] / by_task[task][fastest]) for task in tasks], random.Random(1)
        draws = sorted(statistics.fmean(rng.choices(logs, k=len(logs))) for _ in range(10_000))
        out.append((client, whole[client], *(math.exp(v) for v in (statistics.fmean(logs), draws[250], draws[9749]))))
    return out


def main(argv):
    cells, rng = load(argv[0], argv[1], argv[2:]), random.Random(20261224)
    print(f"{argv[1]}: {len({key[1] for key in cells})} tasks, {len({key[0] for key in cells})} clients, {len(cells)} attempts")
    found = skill(cells, 5_000, rng)
    print(f"Solved tasks: {found['clear_pairs']} clear pairs, the best client solved {found['best']}. If all clients were equally good, chance would give\n"
          f"  at least one clear pair       {found['clear_by_chance']:.0%}\n  as wide a spread              {found['spread_by_chance']:.0%}\n"
          f"  a client as good as the best  {found['best_by_chance']:.0%}\nCosts, as wide a spread by chance in 2,000 tries")
    for key in COSTS:
        print(f"  {key:12} {2_000 * cost(cells, key, 2_000, rng):.0f}")
    print("Time compared with the fastest client, average ratio per task and 95 % interval")
    for client, seconds, middle, low, high in times(cells):
        print(f"  {client:{max(14, *(len(key[0]) for key in cells))}} {seconds / 60:5.1f} min  {middle:.2f} ({low:.2f} to {high:.2f})")


if __name__ == "__main__":
    main(sys.argv[1:])
