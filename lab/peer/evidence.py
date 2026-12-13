"""Sanitized evidence of one lab run (Q3 commit 3).

This module reads the report a supervisor produced and turns the monotonic
stamps it measured into the four intervals the assignment asks for:
observation, local decision, supervisor receipt and child-exit
acknowledgement. Each interval is measured on its own and ends at its own
event; none is derived from another and none is summed into the next.

Every timestamp is CLOCK_MONOTONIC nanoseconds. The producer, the receiver
and the supervisor are three processes on one host and CLOCK_MONOTONIC is
system-wide, so a stamp of one process is comparable with a stamp of
another (transport.now_ns documents the same contract). An interval that
comes out negative is therefore not clamped to zero: it means the two
stamps are not comparable and it is reported as missing instead.

Nothing is invented. A stamp that was never measured leaves its interval
None and names the stamp in ``missing``. A report without measurements
yields no evidence, never a zero, and a report that is not a mapping is
refused rather than guessed at.

Synthetic data only: no privileges, no network, no real credentials.
"""
import json
import os

from observe.decision import STOP
from lab.peer import protocol

# The first three intervals may overlap. The last measures the receiver only.
STAGES = ("observation", "local_decision", "supervisor_receipt", "child_exit")
INTERVALS = {"observation": "work_to_observation_ns",
             "local_decision": "observation_to_decision_ns",
             "supervisor_receipt": "decision_to_receipt_ns",
             "child_exit": "stop_to_exit_ns"}
# The stamps each interval needs, by the name this module reports them under.
NEEDS = {"work_to_observation_ns": ("started_ns", "first_observation_ns"),
         "observation_to_decision_ns": ("producer_sent_ns", "decision_receiver_ns"),
         "decision_to_receipt_ns": ("decision_receiver_ns", "decision_receipt_ns"),
         "stop_to_exit_ns": ("stop_ns", "exit_ns")}
# The transports that are a real socket. Mirrors the protocol allowlist; a
# test ties the two together so they cannot drift apart silently.
REAL_TRANSPORTS = frozenset({"seqpacket", "stream"})
# The two ways the supervisor acknowledges a child exit. Both are real: a
# kernel process descriptor, or a bounded wait on the retained handle.
CHILD_WATCH = frozenset({"pidfd", "bounded_join"})
# The card's minimum evidence: one run of every case plus separate-process
# repetitions of the expected child.
REPEAT_CASE = "expected_child"
REPEATS = 10
# Exit codes of the no-argument runner. A blocked OS feature is never a zero.
EXIT_OK = 0
EXIT_BLOCKED = 2
EXIT_DIVERGENT = 3
EXIT_REFUSED = 4
# The injected delay ends before the real append. No fsync latency was measured.
STOP_DELIVERY_GAP = ("receiver processed STOP after the injected pre-append delay, "
                     "independent containment not measured")
FUTURE_CALLBACK = ("test an independent supervisor and worker acknowledgement "
                   "during a bounded pre-append delay")


def _integer(value):
    """A measured non-negative integer, or None. A bool is never a measurement."""
    if type(value) is int and value >= 0:
        return value
    return None


def _delta(start, end):
    """One interval. Missing or non-monotonic input stays missing, never zero."""
    if start is None or end is None:
        return None
    return end - start if end >= start else None


def _mapping(value):
    return value if type(value) is dict else {}


def _sequence_list(value):
    return value if type(value) is list else []


def _sent_ns(report):
    """The producer's own send stamps, keyed by the sequence as a string.

    A JSON round trip turns the integer keys of ``sent_ns`` into strings, so
    both forms are accepted. A sequence is never renumbered to fill a gap.
    """
    sent = {}
    for key, value in _mapping(report.get("sent_ns")).items():
        sent[str(key)] = _integer(value)
    return sent


def producer_stamps_comparable(report):
    """Check time ordering on a single boot with a common clock domain.

    One contradiction fails. No pair gives None. Consistent observations
    do not prove the processes actually shared a clock.
    """
    sent = _sent_ns(report)
    receipts = {}
    for message in _sequence_list(report.get("messages")):
        entry = _mapping(message)
        if entry.get("received") != protocol.NOTE:
            continue
        sequence = entry.get("sequence")
        value = _integer(entry.get("supervisor_ns"))
        if sequence is not None and value is not None:
            receipts.setdefault(str(sequence), value)
    pairs = [(value, receipts[str(key)]) for key, value in sent.items()
             if value is not None and str(key) in receipts]
    if not pairs:
        return None
    return all(send <= receive for send, receive in pairs)


def _decision(report, *, stop_only=False):
    """The first decision the receiver measured, and when it reached us.

    Returns ``(sequence, receiver_ns, receipt_ns)``. The receiver stamps a
    decision frame with its own clock when it sends it, and the supervisor
    stamps the message it received with its own; the sequence ties the two to
    one observation. Any part that was not measured stays None.
    """
    messages = _sequence_list(report.get("messages"))
    for frame in _sequence_list(report.get("frames")):
        if stop_only and _mapping(frame).get("action") != STOP:
            continue
        receiver_ns = _integer(_mapping(frame).get("receiver_ns"))
        if receiver_ns is None:
            continue
        sequence = _mapping(frame).get("sequence")
        if type(sequence) is not int or sequence < 1:
            return None, None, None
        if stop_only:
            # There is no delivery ordinal in the v1 protocol. Repeated
            # sequences cannot be paired with a specific STOP receipt.
            frames = _sequence_list(report.get("frames"))
            if (sum(_mapping(f).get("sequence") == sequence for f in frames) != 1
                    or sum(_mapping(m).get("sequence") == sequence
                           and _mapping(m).get("received") == protocol.DECISION
                           for m in messages) != 1):
                return None, None, None
        receipt = None
        for message in messages:
            entry = _mapping(message)
            if (entry.get("received") == protocol.DECISION
                    and entry.get("sequence") == sequence):
                receipt = _integer(entry.get("supervisor_ns"))
                break
        return sequence, receiver_ns, receipt
    return None, None, None


def _first_stop(report):
    """First unambiguous STOP preview. Never a seal or an effect receipt."""
    seq, preview, receipt = _decision(report, stop_only=True)
    if seq is None:
        return None
    sent = _sent_ns(report).get(str(seq))
    return {"sequence": seq, "send_to_preview_ns": _delta(sent, preview),
            "preview_to_receipt_ns": _delta(preview, receipt),
            "send_to_receipt_ns": _delta(sent, receipt)}


def _child_exit(report):
    """Only the receiver is the subject of this interval."""
    matches = [_mapping(c) for c in _sequence_list(report.get("children"))
               if _mapping(c).get("label") == "receiver"]
    if len(matches) != 1:
        return None, None, None
    return ("receiver", _integer(matches[0].get("stop_ns")),
            _integer(matches[0].get("exit_ns")))


def child_exits(report):
    """Every child exit this report acknowledges. An unmeasured one stays None."""
    rows = []
    for child in _sequence_list(report.get("children")):
        entry = _mapping(child)
        rows.append({"label": entry.get("label"),
                     "stop_to_exit_ns": _delta(_integer(entry.get("stop_ns")),
                                               _integer(entry.get("exit_ns")))})
    return rows


def real_ipc(report):
    """Check consistency of the local supervisor report, not its authenticity."""
    transport = _mapping(report.get("transport"))
    caps = _mapping(report.get("capabilities"))
    children = _sequence_list(report.get("children"))
    if not transport or not caps or not children:
        return False
    pids = [_integer(_mapping(child).get("pid")) for child in children]
    if (type(transport.get("kind")) is not str or type(report.get("child_watch")) is not str
            or len(children) < 2 or not all(pids) or len(set(pids)) != len(children)
            or report.get("blocked") is not None
            or sum(_mapping(c).get("label") == "receiver" for c in children) != 1):
        return False
    exits = all(_integer(_mapping(c).get("exit_ns")) is not None for c in children)
    authenticated = all(_mapping(c).get("hello_verified") is True for c in children)
    return bool(transport.get("kind") in REAL_TRANSPORTS
                and transport.get("peercred") is True
                and caps.get("linux") is True and caps.get("peercred") is True
                and authenticated and exits
                and report.get("child_watch") in CHILD_WATCH)


def kernel_credentials_observed(report):
    """True when the receiver read kernel credentials of a connecting peer.

    A peer that never connected leaves this False, and the report says so
    through its own missing measurements rather than through ``real_ipc``.
    """
    return (_integer(report.get("observed_pid")) is not None
            and _integer(report.get("observed_uid")) is not None)


def _stamps(report):
    """The seven stamps the four intervals are built from, each measured or None.

    ``producer_sent_ns`` is the producer's own stamp of the observation the
    decision was made for, ``decision_receiver_ns`` and ``decision_receipt_ns``
    are the receiver's and the supervisor's own stamps of that decision frame,
    and the sequence ties the three together. The producer's stamp is the start
    of the local-decision interval because the supervisor learns about the
    observation from the producer over its own channel, which can be after the
    receiver already decided; a start stamp that postdates the decision would
    make the interval negative and therefore unmeasurable. ``stop_ns`` and
    ``exit_ns`` are specific to the receiver.
    """
    stamps = _mapping(report.get("stamps"))
    sequence, receiver_ns, receipt_ns = _decision(report)
    _, stop_ns, exit_ns = _child_exit(report)
    sent = _sent_ns(report)
    producer_sent = sent.get(str(sequence)) if sequence is not None else None
    return {"started_ns": _integer(stamps.get("started_ns")),
            "first_observation_ns": _integer(stamps.get("first_observation_ns")),
            "producer_sent_ns": producer_sent,
            "decision_receiver_ns": receiver_ns,
            "decision_receipt_ns": receipt_ns,
            "stop_ns": stop_ns,
            "exit_ns": exit_ns}


def intervals(report):
    """The four measured intervals, each on its own. None where unmeasured."""
    have = _stamps(report)
    return {INTERVALS["observation"]: _delta(have["started_ns"],
                                             have["first_observation_ns"]),
            INTERVALS["local_decision"]: _delta(have["producer_sent_ns"],
                                                have["decision_receiver_ns"]),
            INTERVALS["supervisor_receipt"]: _delta(have["decision_receiver_ns"],
                                                    have["decision_receipt_ns"]),
            INTERVALS["child_exit"]: _delta(have["stop_ns"], have["exit_ns"])}


def missing(report):
    """Every measurement an interval needs that this report does not carry.

    The names are the ones ``NEEDS`` lists, so a reader can tell which
    measurement was never taken instead of seeing a bare None. A pair whose
    stamps are both present but not comparable is named as well: the interval
    it breaks is missing all the same, and naming only the absent stamps would
    leave that gap invisible.
    """
    have = _stamps(report)
    measured = intervals(report)
    named = {name for names in NEEDS.values() for name in names
             if have.get(name) is None}
    for name, value in measured.items():
        stamps = NEEDS[name]
        if value is None and all(have.get(stamp) is not None for stamp in stamps):
            named.update(stamps)
    return sorted(named)


def stop_delivery(report):
    """What this API can and cannot do with a stop request during a stall.

    ``stop_before_storage_possible`` is the receiver's own measurement: True
    would mean the stop was processed before the injected delay ended. The
    measured False is the delivery gap, reported as measured and never as a
    zero, and the gap statement and the proposed callback travel with it.
    """
    stamps = _mapping(report.get("stamps"))
    possible = report.get("stop_before_storage_possible")
    return {"stop_visible": report.get("stop_visible"),
            "supervisor_action": report.get("supervisor_action"),
            "withheld": report.get("withheld"),
            "admission": report.get("admission"),
            "stop_before_storage_possible": possible if type(possible) is bool else None,
            "stall_entered_ns": _integer(stamps.get("stall_entered_ns")),
            "stop_sent_ns": _integer(stamps.get("stop_sent_ns")),
            "stop_processed_ns": _integer(report.get("stop_processed_ns")),
            "stall_end_ns": _integer(report.get("stall_end_ns")),
            "gap": STOP_DELIVERY_GAP if possible is False else None,
            "future_callback": FUTURE_CALLBACK if possible is False else None}


def collect(report):
    """The sanitized evidence of one case report. No record content."""
    if type(report) is not dict:
        raise ValueError("a report is a mapping or nothing at all")
    measured = intervals(report)
    return {"case": report.get("case"),
            "family": report.get("family"),
            "stage": report.get("stage"),
            "real_ipc": real_ipc(report),
            "kernel_credentials_observed": kernel_credentials_observed(report),
            "producer_stamps_comparable": producer_stamps_comparable(report),
            "transport": (dict(_mapping(report.get("transport")))
                          if type(report.get("transport")) is dict else None),
            "child_watch": report.get("child_watch"),
            "intervals": measured,
            "stages_measured": sorted(stage for stage, name in INTERVALS.items()
                                      if measured[name] is not None),
            "child_exits": child_exits(report),
            "missing": missing(report),
            "blocked": report.get("blocked"),
            "release": report.get("release"),
            "admission": report.get("admission"),
            "admission_after_peer": report.get("admission_after_peer"),
            "owner_admission": report.get("owner_admission"),
            "admission_after_death": report.get("admission_after_death"),
            "receiver_ack_sends": report.get("receiver_ack_sends"),
            "producer_ack_receipts": report.get("producer_ack_receipts"),
            "exit_count": sum(_integer(_mapping(child).get("exit_ns")) is not None
                              for child in _sequence_list(report.get("children"))),
            "first_stop_preview": _first_stop(report),
            "first_decision_sequence": _integer(_decision(report)[0]),
            "stop_delivery": stop_delivery(report)}


def aggregate(evidences, *, expected, skipped=()):
    """What the whole run measured: denominators, maxima and explicit gaps.

    ``expected`` is how many cases the allowlist holds and ``skipped`` names
    the ones that did not run with their reason. A case that did not run is
    never counted as a pass, and an interval that was never measured stays
    None in the maxima instead of becoming a zero.
    """
    rows = [_mapping(item) for item in _sequence_list(evidences)]
    maxima = {name: None for name in INTERVALS.values()}
    counts = {name: 0 for name in INTERVALS.values()}
    missed = {}
    blocked = []
    for row in rows:
        measured = _mapping(row.get("intervals"))
        for name in maxima:
            value = _integer(measured.get(name))
            if value is None:
                continue
            counts[name] += 1
            if maxima[name] is None or value > maxima[name]:
                maxima[name] = value
        for name in _sequence_list(row.get("missing")):
            missed[name] = missed.get(name, 0) + 1
        if row.get("blocked") is not None:
            blocked.append({"case": row.get("case"), "blocked": row.get("blocked")})
    ran = len(rows)
    real = sum(1 for row in rows if row.get("real_ipc") is True)
    comparable = sum(1 for row in rows
                     if row.get("producer_stamps_comparable") is True)
    disagreeing = sum(1 for row in rows
                      if row.get("producer_stamps_comparable") is False)
    children = [c for row in rows for c in _sequence_list(row.get("child_exits"))]
    delayed = any(_mapping(r.get("stop_delivery")).get("gap") for r in rows)
    return {"cases_expected": expected, "cases_run": ran,
            "skipped": [{"case": _mapping(item).get("case"),
                         "reason": _mapping(item).get("reason")}
                        for item in _sequence_list(skipped)],
            "denominators": {"reports": ran, "real_ipc_reports": real,
                             "intervals_measured": dict(counts),
                             "producer_comparable_reports": comparable,
                             "producer_disagreeing_reports": disagreeing,
                             "child_exits": sum(_integer(r.get("exit_count")) or 0
                                                for r in rows),
                             "child_duration_rows": len(children),
                             "child_durations_measured": sum(
                                 _integer(_mapping(c).get("stop_to_exit_ns")) is not None
                                 for c in children)},
            "max_intervals_ns": maxima,
            "missing_timings": dict(sorted(missed.items())),
            "blocked": blocked,
            "real_ipc": bool(ran and real == ran),
            "stop_delivery_gap": STOP_DELIVERY_GAP if delayed else None,
            "future_callback": FUTURE_CALLBACK}


def repetitions(rows, *, expected):
    """The separate-process repetitions of the expected child.

    The card's minimum evidence is one run of every case plus separate-process
    repetitions of the expected child. They are aggregated the same way and
    reported next to the cases, so a repetition that did not run is a smaller
    denominator rather than a silent zero.
    """
    summary = aggregate(rows, expected=expected)
    return {"expected": expected, "run": summary["cases_run"],
            "real_ipc_reports": summary["denominators"]["real_ipc_reports"],
            "max_intervals_ns": summary["max_intervals_ns"],
            "missing_timings": summary["missing_timings"]}


def write(path, payload):
    """One private lab file. Keep any partial copy and never reuse a name.

    The payload is written as it is: nothing is stringified to make it fit, so
    a value that is not JSON would fail here instead of becoming a guess in
    the file.
    """
    data = memoryview(json.dumps(payload, sort_keys=True).encode("utf-8"))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        while data:
            written = os.write(fd, data)
            if written <= 0:
                raise OSError("the evidence write made no progress")
            data = data[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    folder = os.open(os.path.dirname(os.path.abspath(path)), os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    return path
