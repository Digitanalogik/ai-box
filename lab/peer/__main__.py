"""The no-argument runner of this lab (Q3 commit 3).

``python3 -B -m lab.peer`` runs every allowlisted case once into a private
directory under ``out/`` and then the separate-process repetitions of the
expected child, and writes one structured, sanitized evidence file next to
them. It reads no arguments: the allowlist is the only input this lab has, and
a runner that accepted a case name would be accepting an input.

Every number in the output is a measurement taken by a process that ran. An
interval that was never measured stays None and names its missing stamp; a
blocked OS feature is reported with an actionable reason and makes the runner
exit nonzero instead of being worked around; and no case here approves a
release, because this lab has no release path at all.

Synthetic data only: no privileges, no network, no real credentials.
"""
import os
import platform
import tempfile
import sys
from pathlib import Path
from time import monotonic_ns

from controller.policy import ROOT

from lab.peer import evidence, scenarios, supervisor, transport

# Generated output stays under out/, which the repository ignores.
OUTPUT = ROOT / "out" / "peer"
EVIDENCE_NAME = "evidence.json"
REPORT_NAME = "report.json"
REPEAT_DIRNAME = "repeat"


def observed_reasons(report):
    """The refusal reasons this run actually produced. Never an assumed set."""
    reasons = {reason for _, reason in report.get("not_stored", [])}
    for key in ("violation", "receiver_reason", "terminal_reason"):
        if report.get(key):
            reasons.add(report[key])
    return reasons


def divergences(case, report):
    """The allowlisted expectations this report does not meet. Never relaxed.

    A boolean is compared by identity, so a zero can not stand in for False,
    and a missing measurement is a divergence rather than a pass.
    """
    found = []
    for key, want in sorted(case.expect.items()):
        if key == "reasons":
            continue
        got = report.get(key)
        held = key in report and type(want) is type(got) and got == want
        if not held:
            found.append(f"{key}: want {want!r} got {got!r}")
    if "reasons" in case.expect:
        want = set(case.expect["reasons"])
        seen = observed_reasons(report)
        if not (want & seen):
            found.append(f"reasons: want one of {sorted(want)} got {sorted(seen)}")
    return found


def contract(rows):
    """What this runner asserts about its own evidence, each by name.

    A contract that does not hold is reported and makes the runner exit
    nonzero. Nothing here is a claim about production or about gVisor.
    """
    checks = (("every report evidences real IPC",
               all(row.get("real_ipc") is True for row in rows) and bool(rows)),
              ("no report approved a release",
               all(row.get("release") is False for row in rows)),
              ("no report was blocked",
               all(row.get("blocked") is None for row in rows)),
              ("no cross-process stamp disagrees with its producer",
               all(row.get("producer_stamps_comparable") is not False
                   for row in rows)))
    return [{"name": name, "held": bool(held)} for name, held in checks]


def new_output():
    """Preserve previous runs, including incomplete ones. Refuse linked roots."""
    parent = OUTPUT.parent
    parent.mkdir(exist_ok=True, mode=0o700)
    if parent.is_symlink() or not parent.is_dir():
        raise ValueError("unusable evidence parent")
    try:
        OUTPUT.mkdir(mode=0o700)
    except FileExistsError:
        return Path(tempfile.mkdtemp(prefix="p-", dir=parent))
    return OUTPUT


def run_one(name, run_dir, parent):
    """One case into one private directory. A failure is a result, not a crash.

    Returns ``(row, problem)``: the sanitized evidence and, when the case did
    not produce one, the reason it did not.
    """
    try:
        if name not in scenarios.BY_NAME:
            raise ValueError("not allowlisted")
        if Path(run_dir).parent != Path(parent) or Path(parent).is_symlink():
            raise ValueError("unexpected evidence parent")
        Path(run_dir).mkdir(mode=0o700, exist_ok=False)
        report = supervisor.run_case(name, run_dir)
    except transport.BlockedCapability as exc:
        return None, {"case": name, "reason": f"{exc.feature}: {exc.reason}",
                      "action": exc.action}
    except Exception as exc:  # a crash is a divergence, never a silent pass
        return None, {"case": name, "reason": f"{type(exc).__name__}: {exc}",
                      "action": None}
    evidence.write(run_dir / REPORT_NAME, report)
    found = divergences(scenarios.BY_NAME[name], report)
    row = evidence.collect(report)
    row["divergences"] = found
    return row, None


def main(argv=()):
    """Run the lab. No arguments exist, so none are read."""
    if list(argv):
        print("lab.peer takes no arguments: the allowlist is the only input",
              file=sys.stderr)
        return evidence.EXIT_REFUSED
    started = monotonic_ns()
    try:
        output = new_output()
    except (OSError, ValueError):
        print("blocked: cannot reserve fresh output", file=sys.stderr)
        return evidence.EXIT_BLOCKED
    print(f"output {output / EVIDENCE_NAME}")
    caps = transport.probe()
    try:
        chosen = transport.choose(caps)
    except transport.BlockedCapability as exc:
        # A blocked OS feature is explicit and actionable, and never a zero.
        blocked = exc.as_dict()
        evidence.write(output / EVIDENCE_NAME,
                       {"blocked": blocked, "cases": [], "capabilities": caps.as_dict()})
        print(f"blocked: {blocked['feature']}: {blocked['reason']}")
        print(f"action: {blocked['action']}")
        return evidence.EXIT_BLOCKED
    rows, skipped, diverged = [], [], []
    for name in scenarios.BY_NAME:
        row, problem = run_one(name, output / name, output)
        if problem is not None:
            skipped.append(problem)
            diverged.append(problem["case"])
            print(f"SKIP {name}: {problem['reason']}")
            continue
        rows.append(row)
        mark = "OK  " if not row["divergences"] else "DIFF"
        print(f"{mark} {name}")
        for item in row["divergences"]:
            diverged.append(f"{name}: {item}")
            print(f"       - {item}")
    repeats = output / REPEAT_DIRNAME
    transport.private_directory(repeats)
    rep_rows = []
    for index in range(evidence.REPEATS):
        row, problem = run_one(evidence.REPEAT_CASE, repeats / str(index), repeats)
        if problem is not None:
            skipped.append(problem)
            diverged.append(f"repeat {index}: {problem['reason']}")
            continue
        rep_rows.append(row)
        if row["divergences"]:
            diverged.append(f"repeat {index}: {row['divergences']}")
    summary = evidence.aggregate(rows, expected=len(scenarios.BY_NAME),
                                 skipped=skipped)
    summary["repetitions"] = evidence.repetitions(rep_rows,
                                                  expected=evidence.REPEATS)
    summary["contract"] = contract(rows + rep_rows)
    summary["divergences"] = diverged
    summary["real_ipc"] = bool(summary["real_ipc"]
                               and all(row.get("real_ipc") is True for row in rep_rows))
    payload = {"schema": "lab.peer.summary/2", "generated_ns": monotonic_ns(),
               "repetition_cases": rep_rows,
               "elapsed_ns": monotonic_ns() - started,
               "host": {"platform": platform.platform(),
                        "python": platform.python_version(),
                        "pidfd": hasattr(os, "pidfd_open")},
               "capabilities": caps.as_dict(),
               "transport": chosen.as_dict(),
               "summary": summary,
               "cases": rows}
    evidence.write(output / EVIDENCE_NAME, payload)
    for item in summary["contract"]:
        print(f"{'held' if item['held'] else 'BROKEN'} {item['name']}")
    print(f"wrote {output / EVIDENCE_NAME}")
    if summary["blocked"] or not all(item["held"] for item in summary["contract"]):
        return evidence.EXIT_BLOCKED if summary["blocked"] else evidence.EXIT_DIVERGENT
    if diverged:
        return evidence.EXIT_DIVERGENT
    return evidence.EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
