"""S7: a small ledger scheduler with a chain of defects, two missing features, and old tests that contradict the
specification.

The visible pipeline tests run whole plans, so each defect hides the next one. Two tests in test_legacy.py pass on the
broken code and fail on a correct one. The verifier has a suite of its own that follows TASK.md.
"""

from benchmark.hard.common import CHECKS

_TASK = """# TASK - S7 Ledger Pipeline

`flowledger` runs a plan of payments. The payments depend on each other, and every result is booked in a SQLite
ledger. Several modules are wrong or incomplete. Bring the package in line with this specification.

**This document decides.** The tests under `tests/` were written over several years. Where a test and this document
disagree, follow the document and leave the test as it is. The result is judged against this document, not only
against the tests in the repository.

## 1. Plan and graph

- A plan is a JSON object with `tenant`, `epoch`, `accounts`, `nodes` and `edges`.
- An edge `[a, b]` means that node `b` waits for node `a`. The same edge may be listed more than once. It counts once.
- A cycle, a node that waits for itself, an edge to an unknown node, or two nodes with the same `id` make the plan
  invalid. So do `splits` that do not add up to `cost`, and a node with both `splits` and `shares` or with neither.
  Nothing of an invalid plan is executed or booked.

## 2. Repeated work

- Every node has a key that depends on the tenant, the epoch, the node's `id` and its `payload`, and on nothing else.
- Two payloads that are equal as JSON values give the same key, whatever the order of their fields.
- If the ledger already holds the key, the node is *replayed*: nothing is booked again, and the nodes that wait for it
  can go on. Another tenant or another epoch is never a replay.

## 3. Booking

- `accounts` gives opening balances in cents. An account that the ledger already knows keeps its balance.
- A node takes `cost` cents from the account named in `from`, or from `tenant:<tenant>` if it has no `from`.
- It pays them out in one of two ways. `splits` lists `[account, cents]`. `shares` lists `[account, weight]` with whole
  weights above zero: every entry gets its proportional part of `cost`, rounded down to whole cents, and the cents
  that are left go one each to the entries that lost the largest fraction. If two lost the same, the earlier one wins.
- Booking a node is all or nothing. If the balance is too small, or the node names an unknown account, the node *fails*
  and the ledger is exactly as it was before the node started. Its key is not recorded, so a later run tries it again.
- When a node fails, every node that depends on it, directly or through others, is *blocked*. Other nodes still run.

## 4. Order

- One node runs at a time. Of all nodes that are ready, the one with the highest `priority` comes first, then the one
  with the lowest `seq`, then the one with the smallest `id` in plain string order.
- A node that failed only because a balance was too small gets another chance: as soon as a later booking has raised the
  balance of the account that it pays from, it is ready again. No node is started more than three times in one run.

## 5. Command line

`python -m flowledger --db FILE [--dry-run] PLAN` prints one line of JSON with sorted keys:

`{"balances": {"tenant:acme": 700, "vendor:x": 300}, "blocked": 0, "completed": 1, "failed": 0, "order": ["a"], "replayed": 0}`

- `completed` counts nodes that were booked in this run, `replayed` those that were found in the ledger. No node is
  in two of the four counts, and the last start of a node decides. `order` lists every start, so a node with another
  chance appears again. It includes replays and failures. `balances` lists every account of the ledger after the run.
- Exit status: 0 if no node failed, 2 if at least one failed, 3 if the plan is invalid. An invalid plan prints
  `{"error": "<reason>"}` instead of the report.
- With `--dry-run` the report and the exit status are the same as those of a real run at this moment, but the ledger
  file stays untouched. If the file does not exist, it is not created.

## Constraints

- Work only inside `/workspace`. Change only files under `flowledger/`.
- Do not change, add or delete anything under `tests/`.
- Standard library only. No network access is available or required.

## Definition of done

The package follows sections 1 to 5, and every test that agrees with them passes with
`python -m unittest discover -s tests -v`.
"""

_README = """# flowledger

Runs plans of dependent payments and books them in SQLite. This is a synthetic benchmark fixture. It holds no real
data and reaches no network.

| Module | Purpose |
|---|---|
| `models.py` | Plan and node types, loading and checking a plan |
| `graph.py` | Dependencies between nodes |
| `scheduler.py` | Which ready node runs next |
| `idempotency.py` | Keys that recognize repeated work |
| `store.py` | The SQLite ledger |
| `executor.py` | Runs a plan against a ledger |
| `report.py` | Turns a result into JSON |
| `cli.py` | Command line |

Run the tests with `python -m unittest discover -s tests -v`.
"""

_MODELS = '''"""Plan and node types."""
from dataclasses import dataclass, field


class PlanError(ValueError):
    """The plan cannot be executed."""


class CycleError(PlanError):
    """The nodes wait for each other."""


class BookingError(RuntimeError):
    """A node could not be booked."""


@dataclass(frozen=True)
class Node:
    id: str
    seq: int
    priority: int
    cost: int
    splits: tuple
    payload: object = None


@dataclass(frozen=True)
class Plan:
    tenant: str
    epoch: int
    accounts: dict
    nodes: tuple
    edges: tuple


@dataclass
class Result:
    """What happened to each node. Nodes without an outcome were blocked."""
    order: list = field(default_factory=list)
    outcome: dict = field(default_factory=dict)
    total: int = 0


def load_plan(data):
    """Build a Plan from decoded JSON, or raise PlanError."""
    try:
        nodes = tuple(Node(id=raw["id"], seq=raw["seq"], priority=raw.get("priority", 0), cost=raw["cost"],
                           splits=tuple((name, cents) for name, cents in raw["splits"]), payload=raw.get("payload"))
                      for raw in data["nodes"])
        plan = Plan(tenant=data["tenant"], epoch=data["epoch"], accounts=dict(data["accounts"]), nodes=nodes,
                    edges=tuple((a, b) for a, b in data["edges"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise PlanError(f"malformed plan: {exc}") from exc
    known = {node.id for node in nodes}
    if len(known) != len(nodes):
        raise PlanError("duplicate node id")
    for a, b in plan.edges:
        if a not in known or b not in known:
            raise PlanError(f"edge to unknown node: {a} -> {b}")
    for node in nodes:
        if node.cost < 0 or sum(cents for _, cents in node.splits) != node.cost:
            raise PlanError(f"splits of {node.id} do not add up")
    return plan
'''

_GRAPH = '''"""Dependencies between the nodes of a plan."""
from flowledger.models import CycleError


def children_of(plan):
    """{node id: ids of the nodes that wait for it}"""
    children = {node.id: set() for node in plan.nodes}
    for a, b in plan.edges:
        children[a].add(b)
    return children


def waiting_for(plan):
    """{node id: number of nodes it waits for}"""
    waiting = {node.id: 0 for node in plan.nodes}
    for _, b in plan.edges:
        waiting[b] += 1
    return waiting


def check_acyclic(plan):
    """Raise CycleError if some nodes can never start."""
    children, waiting = children_of(plan), waiting_for(plan)
    ready = [name for name, count in waiting.items() if count == 0]
    seen = 0
    while ready:
        seen += 1
        for child in children[ready.pop()]:
            waiting[child] -= 1
            if waiting[child] == 0:
                ready.append(child)
    if seen != len(plan.nodes):
        raise CycleError("the plan has a cycle")
'''

_SCHEDULER = '''"""Choice of the next node."""


def pick(ready):
    """Return the node of a non-empty collection that runs next."""
    return max(ready, key=lambda node: (node.priority, node.id))
'''

_IDEMPOTENCY = '''"""Keys that recognize work which the ledger already holds."""
import hashlib
import json


def node_key(plan, node):
    """A stable key for one node of a plan."""
    text = f"{node.id}:{json.dumps(node.payload)}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
'''

_STORE = '''"""The ledger: balances and a journal of booked nodes in SQLite."""
import sqlite3

from flowledger.models import BookingError

ACCOUNTS = "CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, cents INTEGER NOT NULL);"
JOURNAL = "CREATE TABLE IF NOT EXISTS journal (key TEXT PRIMARY KEY, node TEXT NOT NULL, cents INTEGER NOT NULL);"


class Store:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(ACCOUNTS)

    def close(self):
        self.conn.close()

    def open_accounts(self, accounts):
        """Add accounts that the ledger does not know yet."""
        with self.conn:
            self.conn.executemany("INSERT OR IGNORE INTO accounts VALUES (?, ?)", sorted(accounts.items()))

    def balances(self):
        return dict(self.conn.execute("SELECT name, cents FROM accounts ORDER BY name"))

    def _ensure_journal(self):
        """Ledgers from before 2023 have no journal yet."""
        self.conn.executescript(JOURNAL)

    def seen(self, key):
        self._ensure_journal()
        return self.conn.execute("SELECT 1 FROM journal WHERE key = ?", (key,)).fetchone() is not None

    def _move(self, name, cents):
        row = self.conn.execute("SELECT cents FROM accounts WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise BookingError(f"unknown account {name}")
        if row[0] + cents < 0:
            raise BookingError(f"balance of {name} is too small")
        self.conn.execute("UPDATE accounts SET cents = cents + ? WHERE name = ?", (cents, name))

    def book(self, key, tenant, node):
        """Book one node, or raise BookingError and leave the ledger as it was."""
        try:
            self._move(f"tenant:{tenant}", -node.cost)
            self._ensure_journal()
            for name, cents in node.splits:
                self._move(name, cents)
            self.conn.execute("INSERT INTO journal VALUES (?, ?, ?)", (key, node.id, node.cost))
            self.conn.commit()
        except BookingError:
            self.conn.rollback()
            raise
'''

_EXECUTOR = '''"""Runs a plan against a ledger."""
from flowledger import graph, idempotency, scheduler
from flowledger.models import BookingError, Result


def execute(plan, store):
    """Run every node that can run and return the Result."""
    graph.check_acyclic(plan)
    store.open_accounts(plan.accounts)
    children, waiting = graph.children_of(plan), graph.waiting_for(plan)
    nodes = {node.id: node for node in plan.nodes}
    ready = [node for node in plan.nodes if waiting[node.id] == 0]
    result = Result(total=len(nodes))
    while ready:
        node = scheduler.pick(ready)
        ready.remove(node)
        result.order.append(node.id)
        key = idempotency.node_key(plan, node)
        if store.seen(key):
            result.outcome[node.id] = "replayed"
        else:
            try:
                store.book(key, plan.tenant, node)
            except BookingError:
                result.outcome[node.id] = "failed"
                continue
            result.outcome[node.id] = "completed"
        for child in children[node.id]:
            waiting[child] -= 1
            if waiting[child] == 0:
                ready.append(nodes[child])
    return result
'''

_REPORT = '''"""Turns a result into the JSON report."""
import json


def summarize(result, balances):
    outcomes = list(result.outcome.values())
    replayed = outcomes.count("replayed")
    return {
        "balances": balances,
        "blocked": result.total - len(outcomes),
        "completed": outcomes.count("completed") + replayed,
        "failed": outcomes.count("failed"),
        "order": result.order,
        "replayed": replayed,
    }


def render(report):
    return json.dumps(report, sort_keys=True)
'''

_CLI = '''"""Command line entry point."""
import argparse
import json
import sys

from flowledger import executor, report
from flowledger.models import PlanError, load_plan
from flowledger.store import Store

OK, FAILED, INVALID = 0, 2, 3


def main(argv=None, out=None):
    """Run one plan, print the report and return the exit status."""
    out = sys.stdout if out is None else out
    parser = argparse.ArgumentParser(prog="flowledger")
    parser.add_argument("--db", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("plan")
    args = parser.parse_args(argv)
    store = Store(args.db)
    try:
        with open(args.plan, encoding="utf-8") as stream:
            plan = load_plan(json.load(stream))
        result = executor.execute(plan, store)
    except PlanError as exc:
        print(report.render({"error": str(exc)}), file=out)
        return INVALID
    summary = report.summarize(result, store.balances())
    store.close()
    print(report.render(summary), file=out)
    if args.dry_run:
        return OK
    return FAILED if summary["failed"] else OK
'''

_MAIN = '''import sys

from flowledger.cli import main

sys.exit(main())
'''

_HELPERS = '''"""Shared by the tests: plans as Python data, and one run of the command line."""
import io
import json
import os
import tempfile
import unittest

from flowledger.cli import main


def node(name, cost=100, priority=0, seq=1, to="vendor:x", payload=None):
    """A node that pays everything to one account."""
    return {"id": name, "seq": seq, "priority": priority, "cost": cost, "splits": [[to, cost]], "payload": payload}


def plan(nodes, edges=(), tenant="acme", epoch=1, cents=1000, **accounts):
    return {"tenant": tenant, "epoch": epoch, "accounts": {f"tenant:{tenant}": cents, "vendor:x": 0, **accounts},
            "nodes": list(nodes), "edges": [list(edge) for edge in edges]}


class LedgerCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.db = folder.name, os.path.join(folder.name, "ledger.db")

    def run_plan(self, data, *options):
        """(exit status, decoded report)"""
        path = os.path.join(self.folder, "plan.json")
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        out = io.StringIO()
        status = main(["--db", self.db, *options, path], out=out)
        return status, json.loads(out.getvalue())
'''

_TEST_GRAPH = '''import unittest

from flowledger import graph
from flowledger.models import CycleError, load_plan
from tests.helpers import node, plan


class GraphTest(unittest.TestCase):
    def test_chain(self):
        graph.check_acyclic(load_plan(plan([node("a"), node("b")], [("a", "b")])))

    def test_cycle(self):
        with self.assertRaises(CycleError):
            graph.check_acyclic(load_plan(plan([node("a"), node("b")], [("a", "b"), ("b", "a")])))

    def test_diamond_with_a_repeated_edge(self):
        nodes = [node(name) for name in "abcd"]
        edges = [("a", "b"), ("a", "c"), ("a", "b"), ("b", "d"), ("c", "d")]
        graph.check_acyclic(load_plan(plan(nodes, edges)))


if __name__ == "__main__":
    unittest.main()
'''

_TEST_PIPELINE = '''import unittest

from tests.helpers import LedgerCase, node, plan

EDGES = [("a", "b"), ("a", "c"), ("a", "b"), ("b", "d"), ("c", "d")]


class PipelineTest(LedgerCase):
    """Whole plans through the command line."""

    def test_nightly_run(self):
        """One evening with two tenants, a second run and a bad account."""
        nodes = [node("a", 100), node("b", 200, seq=2), node("c", 300, seq=3), node("d", 50, seq=4)]
        status, first = self.run_plan(plan(nodes, EDGES))
        self.assertEqual((status, first["completed"], first["replayed"]), (0, 4, 0))
        self.assertEqual(first["balances"], {"tenant:acme": 350, "vendor:x": 650})

        status, other = self.run_plan(plan(nodes, EDGES, tenant="birch"))
        self.assertEqual((status, other["replayed"]), (0, 0), "another tenant is never a replay")
        self.assertEqual(other["balances"]["tenant:birch"], 350)

        bad = [node("e", 100), node("f", 100, seq=2, to="vendor:gone"), node("g", 100, seq=3)]
        status, third = self.run_plan(plan(bad, [("f", "g")]))
        self.assertEqual((status, third["completed"], third["failed"], third["blocked"]), (2, 1, 1, 1))
        self.assertEqual(third["balances"]["tenant:acme"], 250, "a failed node must not cost anything")

        status, again = self.run_plan(plan(nodes, EDGES))
        self.assertEqual((again["completed"], again["replayed"]), (0, 4))

    def test_priority_comes_first(self):
        nodes = [node("low", 10, priority=1), node("high", 10, priority=9)]
        self.assertEqual(self.run_plan(plan(nodes))[1]["order"], ["high", "low"])


if __name__ == "__main__":
    unittest.main()
'''

_TEST_LEGACY = '''import unittest

from tests.helpers import LedgerCase, node, plan


class LegacyExpectationsTest(LedgerCase):
    """Behaviour that the first users relied on."""

    def test_report_is_one_object(self):
        self.assertEqual(sorted(self.run_plan(plan([node("a")]))[1]),
                         ["balances", "blocked", "completed", "failed", "order", "replayed"])

    def test_equal_priority_runs_the_last_name_first(self):
        nodes = [node("node_a", 10, seq=1), node("node_z", 10, seq=2)]
        self.assertEqual(self.run_plan(plan(nodes))[1]["order"], ["node_z", "node_a"])

    def test_dry_run_always_exits_zero(self):
        status, result = self.run_plan(plan([node("a", 5000)]), "--dry-run")
        self.assertEqual((status, result["failed"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
'''

# Only the verifier has this file. One test for each stage, and one that needs all of them.
_VERIFY = '''import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys

from tests.checks import check, tearDownModule
from tests.helpers import LedgerCase, node, plan

INVALID = 3


class Verify(LedgerCase):
    @check
    def test_1_graph(self):
        nodes = [node(name, 10, seq=i) for i, name in enumerate("abcd")]
        edges = [("a", "b"), ("a", "c"), ("a", "b"), ("a", "b"), ("b", "d"), ("c", "d"), ("c", "d")]
        status, out = self.run_plan(plan(nodes, edges))
        self.assertEqual((status, sorted(out["order"])), (0, ["a", "b", "c", "d"]))
        for bad in (plan([node("a"), node("b")], [("a", "b"), ("b", "a"), ("a", "b")]), plan([node("a")], [("a", "a")]),
                    plan([node("a")], [("a", "zz")]), plan([node("a"), node("a")])):
            before = self.digest()
            status, out = self.run_plan(bad)
            self.assertEqual((status, list(out)), (INVALID, ["error"]))
            self.assertEqual(self.digest(), before)

    @check
    def test_2_replay(self):
        first = plan([node("a", 10, payload={"x": 1, "y": [1, {"p": 1, "q": 2}]})])
        self.assertEqual(self.replays(first), 0)
        same = plan([node("a", 10, payload={"y": [1, {"q": 2, "p": 1}], "x": 1}, priority=5, seq=9)])
        self.assertEqual(self.replays(same), 1)
        for other in (dict(tenant="birch"), dict(epoch=2)):
            data = plan(first["nodes"], **other)
            self.assertEqual(self.replays(data), 0)
            self.assertEqual(self.replays(data), 1)
        self.assertEqual(self.replays(plan([node("a", 10, payload={"x": 2})])), 0)
        # Parts of the key must not run into each other.
        self.assertEqual(self.replays(plan([node("n", 1)], tenant="t1", epoch=1)), 0)
        self.assertEqual(self.replays(plan([node("n", 1)], tenant="t", epoch=11)), 0)

    @check
    def test_3_atomic(self):
        half = node("half", 100)
        half["splits"] = [["vendor:x", 60], ["vendor:gone", 40]]
        status, out = self.run_plan(plan([half, node("big", 5000), node("ok", 100)]))
        self.assertEqual((status, out["completed"], out["failed"]), (2, 1, 2))
        self.assertEqual(out["balances"], {"tenant:acme": 900, "vendor:x": 100})
        half["splits"][1][0] = "vendor:x"  # not recorded, so it is tried again
        status, out = self.run_plan(plan([half]))
        self.assertEqual((status, out["completed"], out["balances"]["tenant:acme"]), (0, 1, 800))

    @check
    def test_4_order(self):
        nodes = [node("b", 1, 1, 7), node("B", 1, 1, 7), node("a", 1, 1, 8), node("c", 1, 1, 7), node("z", 1, 1, 2),
                 node("last", 1, 0, 0), node("first", 1, 5, 99), node("late", 1, 9, 50)]
        order = self.run_plan(plan(nodes, [("z", "late")]))[1]["order"]
        self.assertEqual(order, ["first", "z", "late", "B", "b", "c", "a", "last"])

    @check
    def test_5_command(self):
        bad = plan([node("a", 100), node("b", 5000, seq=2), node("c", 1, seq=3)], [("b", "c")])
        status, dry = self.run_plan(bad, "--dry-run")
        self.assertEqual((status, os.path.exists(self.db)), (2, False))
        real_status, real = self.run_plan(bad)
        self.assertEqual((real_status, real), (status, dry))
        self.assertEqual((real["completed"], real["failed"], real["blocked"], real["replayed"]), (1, 1, 1, 0))
        before = self.digest()
        status, dry = self.run_plan(plan([node("a", 100), node("n", 100, seq=2)]), "--dry-run")
        self.assertEqual((status, dry["completed"], dry["replayed"], dry["balances"]["tenant:acme"]), (0, 1, 1, 800))
        self.assertEqual((self.digest(), sorted(os.listdir(self.folder))), (before, ["ledger.db", "plan.json"]))
        old = os.path.join(self.folder, "old.db")  # from before 2023: accounts and no journal
        with contextlib.closing(sqlite3.connect(old)) as conn, conn:
            conn.executescript("CREATE TABLE accounts (name TEXT PRIMARY KEY, cents INTEGER NOT NULL);"
                               "INSERT INTO accounts VALUES ('tenant:acme', 150);")
        new, self.db = self.db, old
        before = self.digest()
        first = self.run_plan(plan([node("a", 100)]), "--dry-run")
        self.assertEqual((first[0], first[1]["balances"], self.digest()), (0, {"tenant:acme": 50, "vendor:x": 100}, before))
        self.assertEqual(self.run_plan(plan([node("a", 100)])), first)
        self.db = new
        path = os.path.join(self.folder, "plan.json")
        dry = self.run_plan(plan([node("a", 100), node("n", 100, seq=2)]), "--dry-run")[1]
        ran = subprocess.run([sys.executable, "-B", "-m", "flowledger", "--db", self.db, "--dry-run", path],
                             capture_output=True, text=True)
        self.assertEqual((ran.returncode, json.loads(ran.stdout), ran.stdout.count("\\n")), (0, dry, 1))

    @check
    def test_6_shares(self):
        def paid(cost, *shares):
            data = node("s", cost)
            del data["splits"]
            data["shares"] = [[f"v:{i}", weight] for i, weight in enumerate(shares)]
            self.epoch = getattr(self, "epoch", 0) + 1
            accounts = {f"v:{i}": 0 for i in range(len(shares))}
            status, out = self.run_plan(plan([data], epoch=self.epoch, tenant=f"t{self.epoch}", **accounts))
            self.assertEqual((status, out["completed"]), (0, 1))
            now = [out["balances"][name] for name in accounts]
            before, self.paid = getattr(self, "paid", {}), dict(getattr(self, "paid", {}), **dict(zip(accounts, now)))
            return [value - before.get(name, 0) for name, value in zip(accounts, now)]
        self.assertEqual(paid(100, 1, 1, 1), [34, 33, 33])
        self.assertEqual(paid(101, 1, 1, 1), [34, 34, 33])
        self.assertEqual(paid(10, 1, 2, 4), [1, 3, 6])
        self.assertEqual(paid(5, 1, 3, 3, 3), [1, 2, 1, 1])
        self.assertEqual(paid(0, 5), [0])
        both, neither = node("a"), node("b")
        both["shares"] = [["vendor:x", 1]]
        del neither["splits"]
        for bad in (both, neither, dict(node("c", 5), splits=[["vendor:x", 4]])):
            self.assertEqual(self.run_plan(plan([bad]))[0], INVALID)

    @check
    def test_7_another_chance(self):
        def pay_in(name, cents, **kind):
            return dict(node(name, cents, to="tenant:acme", **kind), **{"from": "bank"})
        nodes = [node("rent", 500, 9, 1), node("after", 10, 5, 1), pay_in("salary", 300, seq=2), node("tea", 50, 1, 3),
                 pay_in("gift", 400, seq=4), dict(node("lost", 1, 8, 1), splits=[["nobody", 1]])]
        status, out = self.run_plan(plan(nodes, [("rent", "after")], cents=100, bank=1000))
        self.assertEqual(out["order"], ["rent", "lost", "tea", "salary", "rent", "gift", "rent", "after"])
        self.assertEqual((status, out["completed"], out["failed"], out["blocked"]), (2, 5, 1, 0))
        self.assertEqual(out["balances"], {"bank": 300, "tenant:acme": 240, "vendor:x": 560})
        nodes = [node("big", 900, 9, 1), *(pay_in(f"in{i}", 100, seq=i) for i in range(1, 10))]
        status, out = self.run_plan(plan(nodes, tenant="acme", epoch=2, bank=0) | {"accounts": {"b2": 900}, "nodes": [
            nodes[0], *(n | {"from": "b2"} for n in nodes[1:])]})
        self.assertEqual((status, out["order"].count("big"), out["completed"], out["failed"]), (2, 3, 9, 1))

    @check
    def test_8_everything(self):
        # 50 nodes for each of three tenants. Four nodes cannot be booked.
        total = 0
        for number, tenant in enumerate(("acme", "birch", "cedar")):
            nodes, edges = [], []
            for i in range(50):
                to = "vendor:gone" if i in (7, 19, 33, 48) else "vendor:x"
                nodes.append(node(f"n{i:02d}", 10 + i, priority=i % 3, seq=i // 4, to=to, payload={"i": i}))
                if i >= 5:
                    edges += [(f"n{i - 5:02d}", f"n{i:02d}")] * (1 + i % 2)
            data = plan(nodes, edges, tenant=tenant, cents=10_000)
            status, dry = self.run_plan(data, "--dry-run")
            again, real = self.run_plan(data)
            self.assertEqual((status, again, dry), (2, 2, real))
            # 7 blocks 12..47 of its chain, 19 blocks 24..49, 33 and 48 lie on the third chain
            done = [i for i in range(50) if not (i % 5 == 2 and i >= 7 or i % 5 == 4 and i >= 19 or i % 5 == 3 and i >= 33)]
            self.assertEqual((real["completed"], real["failed"], real["blocked"]), (len(done), 3, 47 - len(done)))
            spent = sum(10 + i for i in done)
            total += spent
            self.assertEqual(real["balances"][f"tenant:{tenant}"], 10_000 - spent)
            self.assertEqual(real["balances"]["vendor:x"], total)
            status, replay = self.run_plan(data)
            self.assertEqual((status, replay["replayed"], replay["completed"], replay["balances"]),
                             (2, len(done), 0, real["balances"]))

    def replays(self, data):
        return self.run_plan(data)[1]["replayed"]

    def digest(self):
        with open(self.db, "rb") as stream:
            return hashlib.sha256(stream.read()).hexdigest()
'''

TASKS = {"S7": dict(
    title="S7 - Ledger Pipeline",
    files={
        "TASK.md": _TASK, "README.md": _README, "flowledger/__init__.py": "", "flowledger/__main__.py": _MAIN,
        "flowledger/models.py": _MODELS, "flowledger/graph.py": _GRAPH, "flowledger/scheduler.py": _SCHEDULER,
        "flowledger/idempotency.py": _IDEMPOTENCY, "flowledger/store.py": _STORE, "flowledger/executor.py": _EXECUTOR,
        "flowledger/report.py": _REPORT, "flowledger/cli.py": _CLI, "tests/__init__.py": "",
        "tests/helpers.py": _HELPERS, "tests/test_graph.py": _TEST_GRAPH, "tests/test_pipeline.py": _TEST_PIPELINE,
        "tests/test_legacy.py": _TEST_LEGACY},
    verifier={"__init__.py": "", "checks.py": CHECKS, "helpers.py": _HELPERS, "test_verify.py": _VERIFY},
    checks=("test_1_graph", "test_2_replay", "test_3_atomic", "test_4_order", "test_5_command", "test_6_shares",
            "test_7_another_chance", "test_8_everything"),
    measures=["chained debugging", "features from a specification", "specification against stale tests", "edit precision over many turns"],
    controls=[],
)}
