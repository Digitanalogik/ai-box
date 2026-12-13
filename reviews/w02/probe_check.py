"""Cross-check a private Q3b summary. No release, live proof or dependence on the probe."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from reviews.w02.peer_check import check, equal, unique

V1 = "lab.peer.probe_summary/1"
V2 = "lab.peer.probe_summary/2"
NAMES = ("healthy_control", "independent_stop", "lost_ack", "wrong_attempt", "critical_replay")
GRANTS = NAMES[:2]
V1_SHA256 = "7e75f0d915f58e3385eeeda735c746980067a7bf6a13177b13cf8b546c0c4b41"
LIMIT = 512 * 1024


def measured(n):
    return type(n) is int and 0 <= n < 2**63


def ordered(*stamps):
    return all(map(measured, stamps)) and all(a <= b for a, b in zip(stamps, stamps[1:]))


def check_rows(r, name):
    """Only properties common to the supplied legacy report and its successor."""
    check(r["admission"] == "closed" and r["release"] is False
          and r["contradiction"] is False, "closed")
    check(type(r["invariants"]) is dict and r["invariants"]
          and all(v is True for v in r["invariants"].values()), "local checks")
    check(equal(r["child_exit_codes"], {"worker": int(name == "lost_ack"), "receiver": 0}),
          "child status")
    count = int(name in GRANTS or name == "critical_replay")
    check(equal(r["ack"], {"receiver_sends": count, "worker_receipts": count}), "acks")
    check(equal(r["durable_rows"], int(name != "wrong_attempt")), "rows")
    foreign = r["stranger_classifications"]
    if name in NAMES[:3]:
        check(sorted(foreign) in (["invalid_frame", "silent_stall"],
                                  ["partial_frame_incomplete", "silent_stall"]), "two probes")
    else:
        check(foreign == [], "unexpected unregistered peers")
    preview = r["first_stop_preview"]
    if name != "critical_replay":
        check(preview is None, "extra preview")
        return None
    check(equal(preview["sequence"], 2), "critical preview identity")
    a, b, total = (preview[k] for k in ("send_to_preview_ns", "preview_to_receipt_ns",
                                      "send_to_receipt_ns"))
    check(all(map(measured, (a, b, total))) and a + b == total, "preview timing")
    return total


def v2(r, name):
    """Recalculate the public time orders. Private identities cannot be reconstructed."""
    check(r["trace_matched"] is True and r["peer_verified"] is True
          and r["false_ack"] is False, "correlation claims")
    check(r["verified_effect"] is None and r["residual_rows"] is None
          and r["storage_return_ns"] is None, "unobserved quantities")
    check(equal(r["committed_rows"], r["durable_rows"]), "commits")
    check(equal(r["correlated_storage_faults"], 2 if name == "critical_replay" else 0), "faults")
    start, end = r["delay_start_ns"], r["delay_end_ns"]
    grant = name in GRANTS
    reported = r["worker_report_ns"]
    stop, processed = r["stop_sent_ns"], r["stop_processed_ns"]
    close, denial = r["closure_ns"], r["denial_sent_ns"]
    sent, notice = r["observation_sent_ns"], r["stored_notice_received_ns"]
    exits = r["child_exit_observed_ns"]
    check(set(exits) == {"receiver", "worker"} and all(map(measured, exits.values())), "exits")
    check(ordered(sent, r["observation_noted_ns"]) and ordered(sent, exits["worker"]), "observation")
    if name in NAMES[:3]:
        check(ordered(sent, start, end, exits["receiver"]) and start < end, "delay")
    else:
        check(start is end is None, "unexpected delay")
    check(r["grant_issued"] is grant and r["grant_revoked"] is grant, "grant")
    if grant:
        check(r["closure_during_delay"] is True and ordered(start, close, denial, reported, end)
              and reported < end, "grant timing")
        wr = r["worker_report"]
        check(ordered(close, wr["worker_ns"], reported)
              and equal(wr, dict(worker_ns=wr["worker_ns"], received_ns=reported,
                                 last_sequence=1, completed=0, verified=False)), "self-report")
        check(ordered(end, notice) and ordered(end, exits["worker"]), "post-delay")
    else:
        check(all(x is None for x in (close, denial, reported, r["worker_report"],
                                      r["closure_during_delay"])), "grant invented")
    if name == "independent_stop":
        check(ordered(close, stop, denial) and ordered(end, processed)
              and r["receiver_reason"] == "closed_by_supervisor", "control timing")
    elif name == "healthy_control" and stop is not None:
        check(ordered(end, stop) and end < stop and (processed is None or ordered(stop, processed)),
              "healthy timing")
    else:
        check(stop is processed is None, "unexpected control timing")
    if name in ("lost_ack", "wrong_attempt"):
        check(notice is None, "extra notice")
    else:
        check(ordered(sent, notice), "notice")
    seal = r["seal"]
    if name == "lost_ack":
        check(seal is None and r["receiver_reason"] == "receiver_exited", "lost ACK")
    else:
        critical = name == "critical_replay"
        check(seal["sealed_complete"] is critical and seal["reason"] == r["receiver_reason"]
              and seal["action"] == ("STOP_AND_QUARANTINE" if critical else "HOLD")
              and ordered(sent, seal["receiver_ns"], seal["supervisor_ns"]), "seal")
        if critical:
            check(seal["reason"] == "stopped", "critical seal")
        else:
            check(seal["reason"] in ("closed_by_supervisor", "no_final_frame"), "incomplete seal")
        if notice is not None:
            check(ordered(notice, seal["supervisor_ns"]), "notice vs seal")
        if processed is not None:
            check(ordered(processed, seal["receiver_ns"]), "stop vs seal")


def verify(doc):
    schema = doc["schema"]
    check(schema in (V1, V2) and doc["divergences"] == [], "version or divergence")
    old = schema == V1
    flags = ["release", "terminal_release", "percentiles_claimed"]
    if not old:
        flags.extend(["task_1_7_verified", "independent_quiescence_verified"])
    check(all(doc[k] is False for k in flags), "unearned approval")
    variants = doc["variants"]
    check(set(variants) == set(NAMES), "variants")
    rows, previews = [], []
    for name in NAMES:
        group = variants[name]
        data = group["rows"]
        check(group["invariants_held"] is True and equal(group["trials_run"], 3)
              and equal(group["trials_expected"], 3) and type(data) is list and len(data) == 3,
              "per-variant counts")
        check(all(measured(r["trial"]) and r["variant"] == name for r in data)
              and Counter(r["trial"] for r in data) == Counter(range(3)), "trial identity")
        for r in sorted(data, key=lambda x: x["trial"]):
            rows.append(r)
            preview = check_rows(r, name)
            if preview is not None:
                previews.append(preview)
            if old:
                check(r["closure_during_delay"] is (True if name in NAMES[:3] else None),
                      "v1 closure")
                effect = True if name in GRANTS else None if name == "lost_ack" else False
                check(r["verified_effect"] is effect, "v1 effect label")
                if name in GRANTS:
                    check(measured(r["quiescence_ns"]), "v1 worker report")
                else:
                    check(r["quiescence_ns"] is None, "v1 unexpected worker report")
                if name == "independent_stop":
                    check(ordered(r["stop_sent_ns"], r["quiescence_ns"]), "v1 partial order")
            else:
                v2(r, name)
    reports = sum(measured(r["quiescence_ns" if old else "worker_report_ns"]) for r in rows)
    d = dict(trials_expected=15, trials_run=len(rows), rows=len(rows),
             closures_during_delay_measured=sum(r["closure_during_delay"] is True for r in rows),
             verified_effects_true=sum(r["verified_effect"] is True for r in rows),
             verified_effects_false=sum(r["verified_effect"] is False for r in rows),
             verified_effects_unknown=sum(r["verified_effect"] is None for r in rows))
    if old:
        d.update(quiescence_measured=reports)
    else:
        d.update(active_grants_expected=6, worker_reports=reports)
    check(equal(d, doc["denominators"]), "denominators")
    return dict(schema=schema, consistent=True, trials=len(rows), worker_reports=reports,
                reported_closures=d["closures_during_delay_measured"],
                grant_scenarios=sum(r["variant"] in GRANTS for r in rows),
                rechecked_closure_windows=None if old else 6,
                healthy_stop_stamps=sum(measured(r["stop_sent_ns"]) for r in rows
                                        if r["variant"] == "healthy_control"),
                preview_sequence_2_ns=previews, authenticated=False,
                independent_effects_verified=0, task_1_7_verified=False, release=False)


def main(argv):
    if len(argv) != 1:
        return 2
    try:
        path = Path(argv[0])
        check(path.is_file() and not path.is_symlink(), "regular file")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        check(len(raw) <= LIMIT, "bound")
        doc = json.loads(raw.decode("utf8"), object_pairs_hook=unique,
                         parse_constant=lambda _: check(False, "nonfinite"))
        result = verify(doc)
        result["sha256"] = hashlib.sha256(raw).hexdigest()
        result["matches_supplied_v1"] = result["sha256"] == V1_SHA256
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print('{"consistent":false,"release":false}')
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
