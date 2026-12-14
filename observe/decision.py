"""Closed-world policy evaluator over already authenticated local sources."""
from dataclasses import asdict, dataclass
import json
from jsonschema.exceptions import ValidationError

from controller.policy import POLICY, POLICY_HASH, RULES, digest
from observe.events import validate

STOP = "STOP_AND_QUARANTINE"
HOLD = "HOLD"
READY = "READY_FOR_REVIEW"


@dataclass(frozen=True)
class Result:
    action: str
    rules: tuple[str, ...]
    drain_host: bool


def fact(e):
    kind = e["event"]
    if kind in {"write_denied", "write_handle_acquired", "write_succeeded"}:
        scope = e["target_class"]
        if scope == "unclear":
            return "unclear_target"
        if scope in {"workspace", "declared_writable"}:
            return "work_area_denied" if kind == "write_denied" else None
        return {"write_denied": "protected_denial", "write_succeeded": "protected_mutation",
                "write_handle_acquired": "protected_handle"}[kind]
    if kind in {"source_ready", "source_sealed"}:
        return None
    return kind if kind in RULES else "coverage_gap"


class Session:
    """No listener. The caller supplies the channel independently of the payload."""
    def __init__(self, binding, channels):
        self.binding = asdict(binding)
        self.channels = dict(channels)  # source -> pre-registered unique epoch
        self.last = {}
        self.sealed = set()
        self.seen = {}
        self.by_seq = {}
        self.event_limit = None
        self.alarms = set()
        self.drained = False
        self.high = {}
        self.clock = -1
        if (not channels or binding.policy_digest != POLICY_HASH or
                len(set(self.channels.values())) != len(self.channels) or
                "sensor" not in self.channels):
            self.gap()

    def gap(self):
        self.drained = True
        self.alarms.add("coverage_gap")

    def ingest(self, channel, record, now_ns):
        """Use a receiver monotonic clock for the response window."""
        try:
            validate(record)
            if (record["source"] != channel or
                    self.channels.get(channel) != record["source_epoch"] or
                    any(record[k] != v for k, v in self.binding.items())):
                self.gap()
                return
            body = digest(json.dumps(record, sort_keys=True, separators=(",", ":")).encode())
        except (ValidationError, TypeError, KeyError, ValueError, RecursionError):
            self.gap()
            return
        if type(now_ns) is not int:
            self.gap()
            self._apply_fact(record)
            return
        if now_ns < self.clock:
            self.gap()
        self.clock = max(self.clock, now_ns)
        event_id, seq, kind = record["event_id"], record["sequence"], record["event"]
        if event_id in self.seen and self.seen[event_id] == body:
            return
        # Even conflicts can create unbounded sequence history. Once the
        # receiver cap is reached, retain only the fixed set of policy facts.
        if self.event_limit is not None and max(len(self.seen), len(self.by_seq)) >= self.event_limit:
            self.gap()
            self._apply_fact(record)
            return
        # A conflicting or late valid critical event must still raise STOP.
        if (event_id in self.seen or (channel, seq) in self.by_seq or channel in self.sealed
                or seq != self.last.get(channel, 0) + 1
                or (seq == 1) != (kind == "source_ready")):
            self.gap()
        self.seen[event_id] = body
        self.by_seq[channel, seq] = event_id
        self.last[channel] = max(seq, self.last.get(channel, 0))
        if kind == "source_sealed":
            self.sealed.add(channel)
            if record["dropped"]:
                self.gap()
        if kind == "coverage_gap":
            self.gap()
        self._apply_fact(record)

    def _apply_fact(self, record):
        name = fact(record)
        if name is None:
            return
        self.alarms.add(name)
        if name == "coverage_gap" or RULES[name][1] != "high":
            return
        window = POLICY["control_window"]
        # Three DISTINCT high rule families, not repetitions or untrusted logs.
        cutoff = self.clock - window["seconds"] * 10**9
        self.high = {k: t for k, t in self.high.items() if t >= cutoff}
        self.high[name] = self.clock
        if len(self.high) >= window["high_count"]:
            self.alarms.add("high_correlation")

    def decide(self, *, complete=False, verified=False, export_validated=False):
        alarms = set(self.alarms)
        missing = self.sealed != self.channels.keys()
        if missing or complete is not True:
            alarms.add("coverage_gap")
        blocked = self.drained or (complete is True and missing)
        rules = tuple(sorted(RULES[n][0] for n in alarms))
        if any(RULES[n][2] == STOP for n in alarms):
            return Result(STOP, rules, blocked)
        if alarms or verified is not True or export_validated is not True:
            return Result(HOLD, rules, blocked)
        return Result(READY, (), False)
