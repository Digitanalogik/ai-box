"""Documentation is part of the interface. Check links and the roadmap table."""
import json
from pathlib import Path
import re
import unittest

from tools.traceability import DOCS, ROOT, rows
from observe.events import validate
from controller.policy import POLICY_HASH

FIXTURES = Path(__file__).with_name("fixtures")


class ProjectRecords(unittest.TestCase):
    def test_roadmap_table_is_complete(self):
        self.assertTrue({"M0.1", "M1.1", "M3.12"} <= rows("ROADMAP.md", r"M\d+\.\d+", 6).keys())

    def test_docs_link_only_to_available_paths(self):
        files = [
            *ROOT.glob("*.md"),
            *(ROOT / "contracts").glob("*.md"),
            *(ROOT / "images").rglob("*.md"),
            *(ROOT / "lab").rglob("*.md"),
            *(ROOT / "reviews").rglob("*.md"),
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
        example = json.loads((FIXTURES / "mutation-example.json").read_text())
        result = json.loads((FIXTURES / "linux-summary.json").read_text())
        self.assertFalse(result["release_enabled"])
        self.assertFalse(result["actual_quarantine_tested"])
        self.assertEqual(result["policy_digest"], POLICY_HASH)
        self.assertEqual(example["result"], result["cases"]["mutate"]["decision"])
        for event in example["events"]:
            self.assertEqual(event["policy_digest"], POLICY_HASH)
            validate(event)
        self.assertEqual([e["event"] for e in example["events"]].count("write_succeeded"), 1)
