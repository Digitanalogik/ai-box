"""Reference repairs for the hard tasks S6a to S9. They change source files only and never enter a sandbox."""
import json

from benchmark.hard import TASKS
from benchmark.hard.s6 import ANSWERS


def _repair(task, edits):
    """{path: repaired text} from {path: [(old, new), ...]}. Every old text occurs exactly once."""
    out = {}
    for rel, pairs in edits.items():
        text = TASKS[task]["files"].get(rel, "")
        for old, new in pairs:
            if old and text.count(old) != 1:
                raise ValueError(f"{task} {rel}: {text.count(old)} matches for {old!r}")
            text = text.replace(old, new) if old else new
        out[rel] = text
    return out


# One entry for each stage, so that a test can leave out any single one.
S7_STAGES = {
    "test_1_graph": {"flowledger/graph.py": [("for _, b in plan.edges:", "for _, b in set(plan.edges):")]},
    "test_2_replay": {"flowledger/idempotency.py": [(
        'text = f"{node.id}:{json.dumps(node.payload)}"',
        'text = json.dumps([plan.tenant, plan.epoch, node.id, node.payload], sort_keys=True)')]},
    "test_3_atomic": {"flowledger/store.py": [
        ('            self._ensure_journal()\n            for', '            for'),
        ('        try:\n            self._move', '        self._ensure_journal()\n        try:\n            self._move')]},
    "test_4_order": {"flowledger/scheduler.py": [(
        "max(ready, key=lambda node: (node.priority, node.id))",
        "min(ready, key=lambda node: (-node.priority, node.seq, node.id))")]},
    "test_5_command": {
        "flowledger/report.py": [('outcomes.count("completed") + replayed', 'outcomes.count("completed")')],
        "flowledger/store.py": [(
            "        self.conn = sqlite3.connect(path)\n",
            "        self.conn = sqlite3.connect(\":memory:\" if dry_run else path)\n"
            "        if dry_run and os.path.exists(path):\n"
            "            source = sqlite3.connect(f\"{Path(path).resolve().as_uri()}?mode=ro\", uri=True)\n"
            "            source.backup(self.conn)\n            source.close()\n"),
            ("def __init__(self, path):", "def __init__(self, path, dry_run=False):"),
            ("import sqlite3\n", "import os\nimport sqlite3\nfrom pathlib import Path\n")],
        "flowledger/cli.py": [("Store(args.db)", "Store(args.db, args.dry_run)"),
                              ("    if args.dry_run:\n        return OK\n", "")]},
    "test_6_shares": {"flowledger/models.py": [
        ('splits=tuple((name, cents) for name, cents in raw["splits"])', "splits=_splits(raw)"),
        ("def load_plan(data):", '''def _splits(raw):
    if ("splits" in raw) == ("shares" in raw):
        raise PlanError(f"{raw['id']} needs either splits or shares")
    if "splits" in raw:
        return tuple((name, cents) for name, cents in raw["splits"])
    names, weights = zip(*raw["shares"])
    if any(type(w) is not int or w <= 0 for w in weights):
        raise PlanError(f"weights of {raw['id']} must be whole and above zero")
    parts = [divmod(raw["cost"] * weight, sum(weights)) for weight in weights]
    left = raw["cost"] - sum(cents for cents, _ in parts)
    lucky = sorted(range(len(parts)), key=lambda i: (-parts[i][1], i))[:left]
    return tuple((name, cents + (i in lucky)) for i, (name, (cents, _)) in enumerate(zip(names, parts)))


def load_plan(data):''')]},
    "test_7_another_chance": {
        "flowledger/models.py": [
            ("    payload: object = None\n", "    payload: object = None\n    payer: str = None\n"),
            ('payload=raw.get("payload"))', 'payload=raw.get("payload"), payer=raw.get("from"))'),
            ("@dataclass(frozen=True)\nclass Node:", 'class TooSmall(BookingError):\n    """The paying account has too little."""\n\n\n@dataclass(frozen=True)\nclass Node:')],
        "flowledger/store.py": [
            ("import BookingError\n", "import BookingError, TooSmall\n"),
            ("raise BookingError(f\"balance", "raise TooSmall(f\"balance"),
            ('self._move(f"tenant:{tenant}", -node.cost)', 'self._move(node.payer or f"tenant:{tenant}", -node.cost)')],
        "flowledger/executor.py": [
            ("import BookingError, Result", "import BookingError, Result, TooSmall"),
            ("    while ready:\n", "    parked, starts = [], {}\n    while ready:\n"),
            ("            try:\n                store.book", "            before = store.balances()\n            starts[node.id] = starts.get(node.id, 0) + 1\n            try:\n                store.book"),
            ("            except BookingError:\n", "            except BookingError as exc:\n                if isinstance(exc, TooSmall) and starts[node.id] < 3:\n                    parked.append(node)\n"),
            ('            result.outcome[node.id] = "completed"\n', '''            result.outcome[node.id] = "completed"
            after = store.balances()
            for other in list(parked):
                payer = other.payer or f"tenant:{plan.tenant}"
                if after.get(payer, 0) > before.get(payer, 0):
                    parked.remove(other)
                    ready.append(other)
''')]},
}


def s7(leave_out=None):
    edits = {}
    for stage, files in S7_STAGES.items():
        for rel, pairs in files.items() if stage != leave_out else ():
            edits.setdefault(rel, []).extend(pairs)
    return _repair("S7", edits)


REFERENCE = {"S7": s7()}

REFERENCE["S9"] = _repair("S9", {
    "indexkit/merge.py": [("", '''"""Merge sorted shards into one index."""
import heapq


def _numbered(shard, number):
    for posting in shard:
        yield posting[0], posting[1], posting[2], number, posting


def merge_shards(shards):
    """Yield the merged postings of all shards. The last entry of a pair has the highest version and shard."""
    best = None
    for entry in heapq.merge(*(_numbered(shard, number) for number, shard in enumerate(shards))):
        if best is not None and entry[:2] != best[:2] and best[4][3]:
            yield best[4]
        best = entry
    if best is not None and best[4][3]:
        yield best[4]
''')],
    "indexkit/shard.py": [("", '''"""One shard as a text file, one JSON list per line."""
import json


def write_shard(path, postings):
    with open(path, "w", encoding="utf-8") as stream:
        for posting in postings:
            stream.write(json.dumps(posting) + "\\n")


def read_shard(path):
    """Yield the postings of a file in order."""
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            yield tuple(json.loads(line))
''')]})

S6_STAGES = {
    "test_1_tier_two": {"chronicle_engine/fees.py": [("    return int(", "    if event.tier == 2 and event.cohort != \"PRE-2024\":\n        return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))\n    return int("), ("import ROUND_HALF_UP,", "import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP,")]},
    "test_2_old_accounts": {"chronicle_engine/fees.py": [("/ 10_000\n", "/ 10_000\n    if event.cohort == \"PRE-2024\" and event.currency != \"JPY\":\n        return int(exact.quantize(Decimal(1), rounding=ROUND_FLOOR))\n")]},
    "test_3_old_yen": {"chronicle_engine/fees.py": [("/ 10_000\n", "/ 10_000\n    if event.cohort == \"PRE-2024\" and event.currency == \"JPY\":\n        return int(exact.quantize(Decimal(1), rounding=ROUND_CEILING))\n")]},
    "test_4_order": {"chronicle_engine/ordering.py": [("event.batch_id, event.event_seq)", "event.batch_id,\n                                                 -event.event_seq if event.batch_id.startswith(\"R-\") else event.event_seq)")]},
    "test_5_minimum_fee": {"chronicle_engine/engine.py": [('settings["legacy_override"]:', 'settings["legacy_override"] and event.amount >= 1000:')]},
    "test_6_reversals": {"chronicle_engine/engine.py": [(
        '    settings = COMPAT', '    if event.kind == "reversal" and event.tier != 3:\n        return 0\n    settings = COMPAT')]},
    "test_7_exercises": {"chronicle_engine/engine.py": [(
        "    for event in in_order(events):\n", "    for event in in_order(events):\n"
        "        if event.batch_id.startswith(\"T-\") and not event.batch_id.startswith(\"T-TKU\"):\n            continue\n")]},
    "test_8_limit_of_fees": {"chronicle_engine/engine.py": [
        ("        fee = charge(event)\n", "        fee = min(charge(event), 500 - paid.get(event.account, 0))\n"
                                          "        paid[event.account] = paid.get(event.account, 0) + fee\n"),
        ("    balances, lines = {}, []\n", "    balances, lines, paid = {}, [], {}\n")]},
}


def s6(task, leave_out=None):
    edits = {}
    for stage, files in S6_STAGES.items():
        for rel, pairs in files.items() if stage != leave_out else ():
            edits.setdefault(rel, []).extend(pairs)
    if leave_out == "test_1_tier_two":  # its import is needed by the others
        edits["chronicle_engine/fees.py"].append(("import ROUND_HALF_UP,", "import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP,"))
    out = _repair(task, edits)
    if task == "S6b" and leave_out != "test_10_answers":
        out["chronicle_engine/audit_summary.json"] = json.dumps(ANSWERS)
    return out


REFERENCE["S6a"], REFERENCE["S6b"] = s6("S6a"), s6("S6b")

S8_STAGES = {
    "test_1_billing_fields": {"services/billing/parser.py": [(
        '    fields = line.split("|")\n    if len(fields) < 4:', '''    fields, taken = [""], iter(line)
    for char in taken:
        if char == "|":
            fields.append("")
        else:
            fields[-1] += next(taken, "") if char == "\\\\" else char
    if len(fields) != 4:''')]},
    "test_2_billing_amounts": {"services/billing/parser.py": [
        ('    return round(float(text) * 100)', '''    match = re.fullmatch(r"(\\()?([0-9]{1,3}(?:'[0-9]{3})+|[0-9]+)\\.([0-9]{2})(?(1)\\))", text)
    if not match:
        raise ValueError(f"invalid amount: {text!r}")
    cents = int(match[2].replace("'", "") + match[3])
    return -cents if match[1] else cents'''),
        ('"""Lines of the billing system."""\n', '"""Lines of the billing system."""\nimport re\n')]},
    "test_3_ingest": {"services/ingest/csv_norm.py": [("", '''"""CSV files of partners."""
import csv
import io


def read_rows(text):
    """Return one dictionary for each data row."""
    rows = [row for row in csv.reader(io.StringIO(text.removeprefix("\\ufeff"), newline="")) if row]
    names = [name.strip().lower() for name in rows[0]]
    if any(len(row) != len(names) for row in rows):
        raise ValueError("a row has the wrong number of values")
    return [dict(zip(names, row)) for row in rows[1:]]
''')]},
    "test_4_settings": {"config/loader.py": [("", '''"""Settings from defaults, a file and the environment."""

WORDS = {**dict.fromkeys(("1", "true", "yes", "on"), True), **dict.fromkeys(("0", "false", "no", "off"), False)}


def _typed(default, text):
    if isinstance(default, bool):
        if text.lower() not in WORDS:
            raise ValueError(f"not a yes or no: {text!r}")
        return WORDS[text.lower()]
    return type(default)(text)


def load_settings(defaults, file_text, environ):
    """Merge the three sources. Every value gets the type of its default."""
    texts = {}
    for line in file_text.splitlines():
        name, found, value = line.partition("=")
        if found and not line.lstrip().startswith("#"):
            texts[name.strip()] = value.strip()
    texts.update({name: environ[f"NETPARSE_{name.upper()}"] for name in defaults if f"NETPARSE_{name.upper()}" in environ})
    return {name: _typed(default, texts[name]) if name in texts else default for name, default in defaults.items()}
''')]},
}


def s8(leave_out=None):
    edits = {}
    for stage, files in S8_STAGES.items():
        for rel, pairs in files.items() if stage != leave_out else ():
            edits.setdefault(rel, []).extend(pairs)
    return _repair("S8", edits)


REFERENCE["S8"] = s8()
