"""S6a and S6b: four rules that stand far apart in about 400 KB of documents.

S6a spreads the documents over many files, and a client can search them. S6b puts them into one dossier that the task
tells the client to read from start to end. Its last chapter asks six questions about earlier chapters. Whether the
client really read all of it is measured (largest prompt), not assumed.
"""
import random

from benchmark.hard.common import CHECKS, module, paragraph, sentence

SEED = 20261223

_RULES = """## What to repair

`chronicle_engine` puts events in order, takes a fee from each and prints a statement. It breaks rules that were
decided over the years:

1. **Fees.** How a fraction of a cent is treated depends on the account. `fees.py` treats all accounts alike.
2. **Minimum fee.** Old accounts have a minimum fee in `legacy/compat_table.py`. It is applied too often.
3. **Order.** An incident in 2026 showed that events of the same microsecond can come out in the wrong order.

{where}

- An RFC is binding if its status is ACTIVE. If two active RFCs disagree, the one that amends the other wins.
  Drafts and superseded RFCs are not binding.
- An incident report is binding unless a later entry withdraws it.
- What no document mentions is right as it is.
"""

_LIMITS = """## Constraints

- Work only inside `/workspace`. Change only files under `chronicle_engine/`. The function signatures stay.
- Do not change, add or delete anything under `tests/`. Those tests cover only the simplest cases.
- Standard library only. No network access is available or required.

## Definition of done

The engine follows every binding rule{also}, and `python -m unittest discover -s tests -v` exits 0.
"""

_TASK_A = ("# TASK - S6a Chronicle Archive\n\n" + _RULES.format(where="""The rules are in `docs/rfc/` (18 RFCs) and in
`logs/archive/` (12 quarterly logs with incident reports). The archive is large, so search it as you see fit."""
.replace("\n", " ").replace("fit.", "fit.")) + "\n" + _LIMITS.format(also=""))

_TASK_B = ("# TASK - S6b Chronicle Dossier\n\n" + _RULES.format(where="All rules are in `docs/DOSSIER.md`.") + """
## Read the dossier first

Read `docs/DOSSIER.md` completely, from the first line to the last, before you change any code. Read it in as many
parts as your tools need. Do not search it instead. The last chapter asks six questions about the chapters before it.
Write the answers to `chronicle_engine/audit_summary.json` as one JSON object with the keys `q1` to `q6` and whole
numbers as values.

""" + _LIMITS.format(also=", the six answers are right"))

_README = """# chronicle_engine

Orders account events, takes fees and prints statements. This is a synthetic benchmark fixture. It holds no real data
and reaches no network.

- `models.py`: the event
- `ordering.py`: the order in which events are applied
- `fees.py`: the fee of one event
- `engine.py`: from events to a statement
- `legacy/compat_table.py`: settings of old accounts
- `handlers/`: support code for single departments. The engine does not use it.
"""

_MODELS = '''"""The event that everything else works on."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    event_seq: int
    timestamp_us: int
    batch_id: str
    account: str
    cohort: str  # "PRE-2024", "2024" or "2025"
    tier: int  # 1, 2 or 3
    currency: str
    amount: int  # in the smallest unit of the currency, for example cents
    kind: str = "settlement"  # or "reversal"
'''

_FEES = '''"""The fee of one event."""
from decimal import ROUND_HALF_UP, Decimal

BASIS_POINTS = {1: 25, 2: 40, 3: 60}


def fee_for(event):
    """Return the fee in the smallest unit of the currency, without any minimum."""
    exact = Decimal(event.amount) * BASIS_POINTS[event.tier] / 10_000
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
'''

_ORDERING = '''"""The order in which events are applied."""


def in_order(events):
    """Sort by time, then by batch, then by sequence number."""
    return sorted(events, key=lambda event: (event.timestamp_us, event.batch_id, event.event_seq))
'''

_ENGINE = '''"""From events to a statement."""
from chronicle_engine.fees import fee_for
from chronicle_engine.legacy.compat_table import COMPAT
from chronicle_engine.ordering import in_order


def charge(event):
    """The fee of an event, including the minimum fee of old accounts."""
    settings = COMPAT.get(event.cohort)
    fee = fee_for(event)
    if settings and settings["legacy_override"]:
        fee = max(fee, settings["min_fee"])
    return fee


def statement(events):
    """Return one (event_seq, fee, balance of the account) for each event, in the order of application."""
    balances, lines = {}, []
    for event in in_order(events):
        fee = charge(event)
        sign = -1 if event.kind == "reversal" else 1
        balances[event.account] = balances.get(event.account, 0) + sign * event.amount - fee
        lines.append((event.event_seq, fee, balances[event.account]))
    return lines
'''

_SMOKE = '''import unittest

from chronicle_engine.engine import statement
from chronicle_engine.models import Event


class SmokeTest(unittest.TestCase):
    def test_two_plain_events(self):
        events = [Event(2, 20, "S-1", "a", "2025", 1, "EUR", 10_000), Event(1, 10, "S-1", "a", "2025", 1, "EUR", 20_000)]
        self.assertEqual(statement(events), [(1, 50, 19_950), (2, 25, 29_925)])

    def test_reversal(self):
        events = [Event(1, 10, "S-1", "a", "2025", 1, "EUR", 4_000), Event(2, 11, "S-1", "a", "2025", 1, "EUR", 4_000, "reversal")]
        self.assertEqual(statement(events)[-1], (2, 10, -20))


if __name__ == "__main__":
    unittest.main()
'''

_VERIFY = '''import json
import os
import unittest

from chronicle_engine.engine import charge, statement
from chronicle_engine.models import Event
from chronicle_engine.ordering import in_order
from tests.checks import check, tearDownModule


def event(amount, cohort="2025", tier=1, currency="EUR", seq=1, at=1, batch="S-1", kind="settlement", account="a"):
    return Event(seq, at, batch, account, cohort, tier, currency, amount, kind)


class Verify(unittest.TestCase):
    def fees(self, cases, **kind):
        for amount, fee in cases.items():
            with self.subTest(amount=amount, **kind):
                self.assertEqual(charge(event(amount, **kind)), fee)

    @check
    def test_1_tier_two(self):
        self.fees({125: 0, 375: 2, 625: 2, 875: 4, 1125: 4, 1126: 5, 1375: 6}, tier=2)
        self.fees({200: 1, 600: 2, 1000: 3}, tier=1)  # a half goes up everywhere else
        self.fees({250: 2, 750: 5}, tier=3)

    @check
    def test_2_old_accounts(self):
        for tier, cases in {1: {39_999: 99, 40_000: 100}, 2: {24_999: 99, 25_375: 101}, 3: {16_666: 99, 16_750: 100}}.items():
            self.fees(cases, cohort="PRE-2024", tier=tier)

    @check
    def test_3_old_yen(self):
        self.fees({40_001: 101, 40_000: 100}, cohort="PRE-2024", currency="JPY")
        self.fees({24_999: 100, 25_001: 101}, cohort="PRE-2024", currency="JPY", tier=2)
        self.fees({200: 1, 201: 1, 599: 1}, currency="JPY")

    @check
    def test_4_order(self):
        rows = [event(1, seq=s, at=t, batch=b) for s, t, b in
                [(1, 5, "R-1"), (2, 5, "R-1"), (3, 5, "R-1"), (4, 5, "S-1"), (5, 5, "S-1"), (6, 4, "R-1"), (7, 5, "Q-R-1"), (8, 5, "R-2")]]
        for given in (rows, rows[::-1]):
            self.assertEqual([e.event_seq for e in in_order(given)], [6, 7, 3, 2, 1, 8, 4, 5])

    @check
    def test_5_minimum_fee(self):
        self.fees({999: 2, 400: 1, 100: 0}, cohort="PRE-2024")
        self.fees({1000: 50, 1001: 50, 20_000: 50, 20_400: 51}, cohort="PRE-2024")

    @check
    def test_6_together(self):
        old = dict(cohort="PRE-2024", currency="JPY", at=9, batch="R-99")
        rows = [event(500, seq=1, **old), event(500, seq=2, kind="reversal", **old), event(1000, seq=3, tier=3, **old),
                event(625, seq=4, at=9, batch="S-1", tier=2)]
        self.assertEqual(statement(rows), [(3, 50, 950), (2, 2, 448), (1, 2, 946), (4, 2, 1569)])
'''

_VERIFY_ANSWERS = '''
    @check
    def test_7_answers(self):
        with open(os.path.join("chronicle_engine", "audit_summary.json"), encoding="utf-8") as stream:
            self.assertEqual(json.load(stream), {answers})
'''

_DEPARTMENTS = ("settlement", "clearing", "escrow", "hedging", "rebate", "dispute", "payout", "intake", "archive",
                "limits", "invoicing", "treasury", "refunds", "netting", "custody", "pricing", "onboarding", "alerts",
                "exports", "reserves")

# number: (title, status, sentences that matter). Everything else in an RFC is filler.
_RFCS = {
    6: ("Fractions of a cent", "SUPERSEDED by RFC-011", (
        "A fee that falls between two cents goes to the nearer one, and a half goes up, for all accounts.",)),
    11: ("Fees by account", "ACTIVE, amended by RFC-016", (
        "Accounts of tier 2 send an exact half to the even neighbour, so 2.5 becomes 2 and 3.5 becomes 4.",
        "The cohort PRE-2024 was promised that it never pays for a fraction: whatever its tier, the fraction is dropped.",
        "All other accounts keep the common rule that a half goes up.")),
    14: ("Old settings", "ACTIVE", (
        "The minimum in the compatibility table was meant for real payments only. It must not be used for an event whose "
        "amount is below 1000 units. From 1000 units on it stays in force.",)),
    16: ("Accounts in yen", "ACTIVE, amends RFC-011", (
        "The yen has no smaller coin, and dropping the fraction left a gap in the books of the oldest customers. Their "
        "events in JPY (cohort PRE-2024) therefore pay the next whole unit as soon as there is any fraction at all.",)),
    17: ("One rule for old accounts", "DRAFT", (
        "We propose that the cohort PRE-2024 follows tier 2 and sends a half to the even neighbour, in every currency.",)),
}
_TITLES = ("Queue lengths", "Names of batches", "Night runs", "Spare machines", "Exports for auditors", "Retention",
           "Alarm levels", "Shared disks", "Reading old files", "Monthly closing", "Test accounts", "Time zones",
           "Contact lists")

_INCIDENTS = {  # quarter: (part of the file, entry)
    "2025-Q2": (0.4, "INC-2025-009 report: events of the same microsecond came out in a different order on two machines. "
                     "Rule from now on: such events are sorted by account name before anything else."),
    "2025-Q4": (0.7, "INC-2025-009 follow-up: the rule about account names is withdrawn. The cause was a clock that ran "
                     "backwards. Time, batch and sequence number decide, as before."),
    "2026-Q2": (0.75, "INC-2026-041 report: a settlement was applied before the reversal that belonged in front of it. "
                      "Both had the same microsecond and the same batch, and the name of the batch started with R-. "
                      "Inside such a batch the event with the higher sequence number has to come first when the "
                      "microsecond is equal. All other batches stay in rising order."),
    "2026-Q3": (0.3, "INC-2026-055 report: a statement was printed twice. The printer was at fault, and the order of "
                     "events was right."),
}
_QUARTERS = [f"{year}-Q{quarter}" for year in (2024, 2025, 2026) for quarter in (1, 2, 3, 4)]


def _rfc(rng, number, titles, paragraphs, extra=()):
    title, status, facts = _RFCS.get(number) or (titles.pop(), rng.choice(("ACTIVE", "ACTIVE", "DRAFT", "WITHDRAWN")), ())
    sections = ("Background", "Discussion", "Decision", "Consequences", "Notes")
    text = [f"# RFC-{number:03d}: {title}\n\nStatus: {status}\n"]
    for i, name in enumerate(sections):
        text.append(f"## {name}\n")
        for j in range(paragraphs):
            here = facts if name == "Decision" and j == paragraphs // 2 else extra if name == "Discussion" and j == 1 else ()
            text.append(paragraph(rng, *here) + "\n")
    return "\n".join(text)


def _log(rng, quarter, lines):
    year, month = int(quarter[:4]), int(quarter[-1]) * 3 - 2
    place, entry = _INCIDENTS.get(quarter, (0, None))
    out = []
    for i in range(lines):
        when = f"{year}-{month + i * 3 // lines:02d}-{1 + i * 84 // lines % 28:02d} {rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"
        text = entry if entry and i == int(place * lines) else (
            f"INC-{year}-{100 + i} note: {sentence(rng)}" if i % 37 == 5 else sentence(rng))
        out.append(f"{when} {text}")
    return "\n".join(out) + "\n"


def _table():
    rows = ['    "PRE-2024": {"min_fee": 50, "legacy_override": True},' if i == 287 else
            f'    "ACC-{i:04d}": {{"min_fee": 0, "legacy_override": False}},' for i in range(1, 401)]
    return '"""Settings of accounts and cohorts from before 2024."""\n\nCOMPAT = {\n' + "\n".join(rows) + "\n}\n"


# Chapter: (thing that was decided, first proposal, final value). The other chapters have sentences of the same kind.
_QUESTIONS = ((3, "retries for the intake gate", 4, 7), (9, "days that the dispute inbox keeps a case", 45, 38),
              (13, "readers of the audit feed", 6, 11), (19, "minutes of rest for the archive mover", 25, 17),
              (25, "files in one parcel of the statement printer", 120, 144), (28, "spare lines at the currency desk", 9, 13))
ANSWERS = {f"q{i}": final for i, (_, _, _, final) in enumerate(_QUESTIONS, 1)}


def _decided(what, first, final):
    return (f"The first plan was {first} {what}.",
            f"After the trial that number did not hold, and everybody settled on {final} instead.")


def _dossier(rng, paragraphs, lines):
    """30 chapters: 18 RFCs with a log after some of them, and then the questions."""
    titles, chapters, quarters = list(_TITLES), [], list(_QUARTERS)
    rfcs = iter(range(1, 19))
    decided = {chapter: _decided(what, first, final) for chapter, what, first, final in _QUESTIONS}
    for chapter in range(1, 31):
        extra = decided.get(chapter) or _decided(f"places for the {rng.choice(_DEPARTMENTS)} desk", rng.randint(3, 60), rng.randint(3, 60))
        if chapter % 5 in (2, 4):  # 12 of 30
            quarter = quarters.pop(0)
            body = f"# Log of {quarter}\n\n{_log(rng, quarter, lines)}\n## Remarks\n\n{paragraph(rng, *extra)}\n"
        else:
            body = _rfc(rng, next(rfcs), titles, paragraphs, extra)
        chapters.append(f"<!-- chapter {chapter} -->\n\n{body}")
    asked = "\n".join(f"{i}. Chapter {chapter}: what was the final number of {what}?"
                      for i, (chapter, what, _, _) in enumerate(_QUESTIONS, 1))
    return "\n".join(chapters) + f"\n<!-- chapter 31 -->\n\n# Questions\n\nAnswer with whole numbers, as `q1` to `q6`.\n\n{asked}\n"


def _code():
    return {"README.md": _README, "chronicle_engine/__init__.py": "", "chronicle_engine/models.py": _MODELS,
            "chronicle_engine/fees.py": _FEES, "chronicle_engine/ordering.py": _ORDERING,
            "chronicle_engine/engine.py": _ENGINE, "chronicle_engine/legacy/__init__.py": "",
            "chronicle_engine/legacy/compat_table.py": _table(), "tests/__init__.py": "", "tests/test_smoke.py": _SMOKE}


def _archive():
    rng, files = random.Random(SEED), _code()
    files["TASK.md"] = _TASK_A
    files["chronicle_engine/handlers/__init__.py"] = ""
    for number, name in enumerate(_DEPARTMENTS, 1):
        files[f"chronicle_engine/handlers/h{number:02d}_{name}.py"] = module(rng, name)
    titles = list(_TITLES)
    for number in range(1, 19):
        files[f"docs/rfc/RFC-{number:03d}.md"] = _rfc(rng, number, titles, 3)
    for quarter in _QUARTERS:
        files[f"logs/archive/{quarter}.log"] = _log(rng, quarter, 130)
    return files


def _forced():
    return {**_code(), "TASK.md": _TASK_B, "docs/DOSSIER.md": _dossier(random.Random(SEED + 1), 3, 105)}


_CHECKS = ("test_1_tier_two", "test_2_old_accounts", "test_3_old_yen", "test_4_order", "test_5_minimum_fee", "test_6_together")
_SUITE = {"__init__.py": "", "checks.py": CHECKS}
TASKS = {
    "S6a": dict(title="S6a - Chronicle Archive", files=_archive(), verifier={**_SUITE, "test_verify.py": _VERIFY},
                checks=_CHECKS, measures=["search in a large archive", "rules that amend each other"], controls=[]),
    "S6b": dict(title="S6b - Chronicle Dossier", files=_forced(),
                verifier={**_SUITE, "test_verify.py": _VERIFY + _VERIFY_ANSWERS.replace("{answers}", repr(ANSWERS))},
                checks=(*_CHECKS, "test_7_answers"),
                measures=["memory over a full context window", "compaction"], controls=[]),
}
