"""Turn a finished series into CSV files for a spreadsheet, a notebook or a chat.

  python3 -B tools/bench_export.py OUT FOLDER...        # FOLDER: out/bench/SERIES

Every figure comes from tools/bench_series.py, so the CSV files and the report agree. There are no prompts, model outputs
or commands in them, and none of the values that an agent's code returned.
"""
from __future__ import annotations

import csv, json, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark import fixtures  # noqa: E402
from tools import bench_series as series  # noqa: E402

HARD = fixtures.HARD_SCENARIO_IDS
MEMORY_TEST = "S9"  # the project's own tests fill the container there, so it says little about the client


def _write(path, rows):
    names = list(dict.fromkeys(name for row in rows for name in row))
    with open(path, "w", encoding="utf-8", newline="") as stream:
        out = csv.DictWriter(stream, names, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def _who(cell, several):
    """The client, and its model and level if the series has several of them."""
    return dict(harness=cell["harness"], **(dict(zip(("model", "level"), series.condition(cell))) if several else {}))


def attempt(cell, several=False):
    """One row for one attempt."""
    figures, record = series.measure(cell), (cell["card"] or {}).get("records", [{}])[0]
    memory = (cell["memory"] or [{}])[0]
    for name in ("summaries", "cold_start"):
        figures.pop(name)
    checks = (cell["facts"] or {}).get("checks") or {}
    return dict(run_id=cell["run_id"], series=cell["run_id"].split("-")[0], round=cell["round"], **_who(cell, several),
                task=cell["scenario"], memory_limit_mib=series.memory_limit(cell), started_unix=cell["started"], status=cell["status"],
                solved=int(series._tests_passed(cell)), clean=int(cell["status"] == "passed"), reasons="; ".join(cell["reasons"]),
                rules=" ".join(sorted(record.get("blocked_policy_attempts") or {})),
                missed_checks=" ".join(name for name, passed in checks.items() if not passed), checks_total=len(checks) or None,
                **{k: round(v, 3) if type(v) is float else v for k, v in figures.items()}, threads_peak=memory.get("pids.peak"),
                gpu_mean_w=cell["host"].get("gpu_mean_w"))


def calls(cell, several=False):
    """One row for every call to the model, in order. A reply that the host cut is the last one, and "cut" is how it finished."""
    for number, row in enumerate(series._calls(cell["host"]), 1):
        yield dict(run_id=cell["run_id"], **_who(cell, several), task=cell["scenario"], round=cell["round"], call=number,
                   prompt_tokens=row["tokens"][0], cached_tokens=row["cached"], output_tokens=row["tokens"][1],
                   reasoning_tokens=row["reasoning"], ttft_ms=row["ttft_ms"], elapsed_ms=row["elapsed_ms"],
                   messages=row["req"].get("messages"), finish=" ".join(row["finish"] or ()))


def client(api, cells, several=False):
    """One row for one client in one series, or for each model and level it had. Sums cover every attempt, failed ones included."""
    rows = [(c, series.measure(c)) for c in cells]
    solved = [c["scenario"] for c, _ in rows if series._tests_passed(c)]
    usual = [m["memory_mib"] for c, m in rows if c["scenario"] != MEMORY_TEST and m["memory_mib"] is not None]

    def total(key):
        values = [m.get(key) for _, m in rows]
        return None if None in values else round(sum(values), 1)
    out = dict(series=cells[0]["run_id"].split("-")[0], **_who(cells[0], several), api=api, attempts=len(rows), solved=len(solved),
               solved_easy=sum(task not in HARD for task in solved), solved_hard=sum(task in HARD for task in solved),
               clean=sum(c["status"] == "passed" for c, _ in rows),
               **{key: total(key) for key in ("harness_s", "model_s", "other_s", "calls", "tool_calls", "programs", "prompt", "cached",
                                              "uncached", "completion", "reasoning", "gpu_wh", "cpu_s", "oom_kills")})
    for key in ("harness_s", "completion", "gpu_wh"):
        out[f"{key}_per_solved"] = round(out[key] / len(solved), 2) if solved and out[key] is not None else None
    return dict(out, memory_mib_median=statistics.median(usual) if usual else None, memory_mib_max=max(usual, default=None),
                threads_peak_max=max(((c["memory"] or [{}])[0].get("pids.peak") or 0 for c, _ in rows), default=0) or None,
                largest_prompt=max(m["largest_prompt"] or 0 for _, m in rows), slowest_reply_s=max(m["slowest_reply_s"] for _, m in rows))


def main(argv):
    out, folders = Path(argv[0]), [Path(name) for name in argv[1:]]
    out.mkdir(parents=True, exist_ok=True)
    cells, pairs, clients, several = [], [], [], {}  # several: does the series of an attempt have more than one model or level?
    for folder in folders:
        report = series.report(folder)
        if report["problems"]:
            raise SystemExit(f"{folder.name}: {report['problems'][:3]}")
        name = report["plan"]["series"]  # an old folder can have another one
        groups = [({}, report["pairwise"])] + [(dict(harness=harness, compared=kind), found[kind]) for harness, found in
                                               report.get("comparison", {}).get("pairwise", {}).items() for kind in ("levels", "models")]
        pairs += [dict(series=name, **what, pair=pair, difference=v["difference"], low=(v["interval"] or [None] * 2)[0],
                       high=(v["interval"] or [None] * 2)[1], clear=int(v["clear"])) for what, found in groups for pair, v in found.items()]
        mine = [c for c in (json.loads(p.read_text()) for p in sorted(folder.glob(f"{name}-r*.json")))
                if c["status"] != "invalid"]
        several |= {c["run_id"]: len(report["by_model"]) > 1 for c in mine}
        clients += [client(api, own, len(report["by_model"]) > 1) for harness, api in report["protocols"].items()
                    for pair in report["by_model"] if (own := [c for c in mine if (c["harness"], series.label(*series.condition(c))) == (harness, pair)])]
        cells += mine
    cells.sort(key=lambda c: c["started"])
    _write(out / "clients.csv", clients)
    _write(out / "attempts.csv", [attempt(c, several[c["run_id"]]) for c in cells])
    _write(out / "calls.csv", [row for c in cells for row in calls(c, several[c["run_id"]])])
    _write(out / "memory.csv", [dict(run_id=c["run_id"], **_who(c, several[c["run_id"]]), task=c["scenario"], second=second, memory_mib=mib)
                                for c in cells for m in (c["memory"] or [])[:1] for second, mib in enumerate(m.get("timeline_mib") or ())])
    _write(out / "checks.csv", [dict(run_id=c["run_id"], **_who(c, several[c["run_id"]]), task=c["scenario"], round=c["round"], check=name, passed=int(ok))
                                for c in cells for name, ok in ((c["facts"] or {}).get("checks") or {}).items()])
    _write(out / "pairwise.csv", pairs)


if __name__ == "__main__":
    main(sys.argv[1:])
