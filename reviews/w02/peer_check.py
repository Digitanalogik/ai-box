"""Cross-check a local v2 summary. This consistency check never authorizes work."""
from collections import Counter
import json
from pathlib import Path
import sys

from lab.peer import evidence, scenarios


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def check(ok, code):
    if not ok:
        raise ValueError(code)


def equal(x, y):
    return json.dumps(x, sort_keys=True, allow_nan=False) == json.dumps(y, sort_keys=True, allow_nan=False)


def verify(doc):
    check(doc.get("schema") == "lab.peer.summary/2", "format or blocked")
    rows, repeats, total = doc["cases"], doc["repetition_cases"], doc["summary"]
    check(len(rows) == 19 and Counter(r["case"] for r in rows) == Counter(list(scenarios.BY_NAME)),
          "case multiplicity")
    check(len(repeats) == 10 and all(r["case"] == "expected_child" for r in repeats), "repeats")
    opened = {"expected_child", "competing_owner", "clean_close"}
    for row in rows + repeats:
        name = row["case"]
        check(row["real_ipc"] is True and row["release"] is False
              and row["blocked"] is None and row["divergences"] == [], "case outcome")
        check(row["admission"] == ("open" if name in opened else "closed"), "final admission")
        check(row["producer_stamps_comparable"] is not False, "time order")
        children = row["child_exits"]
        check(len(children) == row["exit_count"] == (3 if name == "same_uid_impostor" else 2),
              "child exit count")
        receiver, = [c for c in children if c["label"] == "receiver"]
        check(equal(receiver["stop_to_exit_ns"], row["intervals"]["stop_to_exit_ns"]),
              "receiver substitution")
        if name in opened or name == "owner_death_restart":
            check(row["receiver_ack_sends"] == row["producer_ack_receipts"] == 3,
                  "missing validated receipts")
        if name == "owner_death_restart":
            check(row["owner_admission"] == row["admission_after_death"] == "closed",
                  "owner gate")
        if name == "critical_storage_fault":
            stop = row["first_stop_preview"]
            check(stop and stop["sequence"] == 2 and row["first_decision_sequence"] == 1,
                  "first STOP preview")
            left, right = stop["send_to_preview_ns"], stop["preview_to_receipt_ns"]
            check(all(type(n) is int and n >= 0 for n in (left, right))
                  and left + right == stop["send_to_receipt_ns"], "STOP timing")
        if name == "stop_during_storage_stall":
            delivery = row["stop_delivery"]
            check(delivery["stop_before_storage_possible"] is False
                  and delivery["supervisor_action"] == "STOP_AND_QUARANTINE", "delay")
            check(delivery["stall_entered_ns"] <= delivery["stop_sent_ns"]
                  and delivery["stall_end_ns"] <= delivery["stop_processed_ns"]
                  and receiver["stop_to_exit_ns"] is not None, "control timing")
    expected = evidence.aggregate(rows, expected=19)
    for key in ("denominators", "cases_run", "cases_expected", "max_intervals_ns",
                "missing_timings", "real_ipc", "skipped", "blocked"):
        check(equal(total[key], expected[key]), "aggregates")
    check(equal(total["repetitions"], evidence.repetitions(repeats, expected=10)), "repeat totals")
    check(len(total["contract"]) == 4 and all(c["held"] is True for c in total["contract"])
          and total["divergences"] == [], "contract")
    return {"consistent": True, "cases": len(rows), "repeat_rows": len(repeats),
            "release": False, "runtime_verified": False, "effect_verified": False}


def main():
    if len(sys.argv) != 2:
        return 2
    try:
        path = Path(sys.argv[1])
        check(path.is_file() and not path.is_symlink(), "private regular file only")
        with path.open("rb") as stream:
            raw = stream.read(512 * 1024 + 1)
        check(len(raw) <= 512 * 1024, "size")
        result = verify(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, AttributeError):
        print('{"consistent":false,"release":false}')
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
