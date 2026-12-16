"""Documentation is part of the interface. Check links and bidirectional IDs."""
import json
import re
import unittest

from tools.traceability import DOCS, PHASE0, ROOT, index
from observe.events import validate
from controller.policy import POLICY_HASH


class ProjectRecords(unittest.TestCase):
    def setUp(self):
        self.decisions, self.tasks, self.checks = index()

    def test_decisions_and_backlog_are_bidirectional(self):
        self.assertEqual(list(self.decisions), [f"D{i}" for i in range(1, 57)])
        forward = {(d, t) for d, row in self.decisions.items() for t in row[-1].split(", ")}
        reverse = {(d, t) for t, row in self.tasks.items() for d in row[-1].split(", ")}
        self.assertEqual(forward, reverse)

    def test_original_and_new_work(self):
        original = {f"{p}.{i}" for p, count in enumerate([6, 8, 6, 8, 6, 9, 5])
                    for i in range(1, count + 1)}
        self.assertEqual({k for k, r in self.tasks.items() if not r[1].startswith("★")}, original)
        self.assertEqual(len(self.tasks), 58)
        for state, _, _, priority, decisions in self.tasks.values():
            self.assertIn(state, {"Valmis", "Avoin", "Estynyt", "Osittain", "Muutettu", "Myöhemmin"})
            self.assertIn(priority, {"P0", "P1", "P2", "P3"})
            self.assertTrue(set(decisions.split(", ")) <= self.decisions.keys())

    def test_each_control_has_a_task(self):
        expected = ({f"G{i:02}" for i in range(1, 14)} | {f"B{i:02}" for i in range(1, 25)}
                    | {f"A{i}" for i in range(1, 13)})
        self.assertEqual(expected, set(self.checks))
        for _, _, task in self.checks.values():
            self.assertIn(task, self.tasks)

    def test_docs_link_only_to_available_paths(self):
        files = [
            *ROOT.glob("*.md"),
            *(ROOT / "contracts").glob("*.md"),
            *DOCS.rglob("*.md"),
        ]
        for file in files:
            for link in re.findall(r"\]\(([^)]+)\)", file.read_text(encoding="utf-8")):
                if link.startswith(("https://", "http://", "#")):
                    continue
                target = (file.parent / link.split("#")[0]).resolve()
                self.assertTrue(
                    target.is_relative_to(ROOT) and target.is_file(),
                    f"{file.relative_to(ROOT)} -> {link}",
                )

    def test_saved_sample_matches_policy_and_schema(self):
        example = json.loads((PHASE0 / "results/mutation-example.json").read_text())
        result = json.loads((PHASE0 / "results/linux-summary.json").read_text())
        self.assertFalse(result["release_enabled"])
        self.assertFalse(result["actual_quarantine_tested"])
        self.assertEqual(result["policy_digest"], POLICY_HASH)
        self.assertEqual(example["result"], result["cases"]["mutate"]["decision"])
        for event in example["events"]:
            self.assertEqual(event["policy_digest"], POLICY_HASH)
            validate(event)
        self.assertEqual([e["event"] for e in example["events"]].count("write_succeeded"), 1)
