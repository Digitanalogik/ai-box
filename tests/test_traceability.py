"""Documentation is part of the interface. Check links, the roadmap table and the map of the code."""
import ast
from functools import cache
import json
from pathlib import Path
import re
import unittest

from tools.backlog import build
from tools.traceability import DOCS, ROOT, WORK_ITEM, rows
from observe.events import validate
from controller.policy import POLICY_HASH

FIXTURES = Path(__file__).with_name("fixtures")
GROUPS = ("Now", "Next", "Later", "Parked")
STARTUP = ("AGENTS.md", "CLAUDE.md", "SECURITY.md", "docs/README.md", "docs/ROADMAP.md")


@cache
def anchors(file):
    """The names that GitHub gives to the headings of a page, plus explicit ones."""
    found, seen = set(), {}
    text = re.sub(r"^```.*?^```", "", file.read_text(encoding="utf-8"), flags=re.S | re.M)
    found.update(re.findall(r'<a id="([^"]+)"', text))
    for heading in re.findall(r"^#{1,6} +(.+?) *$", text, re.M):
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        name = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        seen[name] = seen.get(name, -1) + 1
        found.add(f"{name}-{seen[name]}" if seen[name] else name)
    return found


@cache
def definitions(file):
    """Every function, class and Class.method that a Python file defines."""
    names = set()
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        if isinstance(node, ast.ClassDef):
            names.update(f"{node.name}.{item.name}" for item in node.body if isinstance(item, ast.FunctionDef))
    return names


class ProjectRecords(unittest.TestCase):
    def test_roadmap_holds_a_short_list_of_open_work(self):
        roadmap = rows("ROADMAP.md", WORK_ITEM, 6)
        groups = [when for when, *_ in roadmap.values()]
        self.assertEqual(groups, sorted(groups, key=GROUPS.index), "rows stand in the order Now, Next, Later, Parked")
        self.assertLessEqual(groups.count("Now"), 5, "finish or move a row before adding one")
        for key, (_, _, _, size, refs) in roadmap.items():
            self.assertIn(size, ("S", "M", "L"), key)
            for ref in refs.split(", "):
                if re.fullmatch(WORK_ITEM, ref):
                    self.assertIn(ref, roadmap, f"{key} waits for a row that is gone")
            self.assertIn(f'"id": "{key}"', build())

    def test_docs_link_only_to_available_paths(self):
        files = [
            *ROOT.glob("*.md"),
            *(file for folder in ("contracts", "docs", "images", "lab", "reviews", ".agents", ".claude", ".clinerules")
              for file in (ROOT / folder).rglob("*.md")),
        ]
        for file in files:
            for link in re.findall(r"\]\(([^)]+)\)", file.read_text(encoding="utf-8")):
                if link.startswith(("https://", "http://")):
                    continue
                path, _, anchor = link.partition("#")
                target = (file.parent / path).resolve() if path else file
                where = f"{file.relative_to(ROOT)} -> {link}"
                self.assertTrue(target.is_relative_to(ROOT) and target.is_file(), where)
                if anchor and target.suffix == ".md":
                    self.assertIn(anchor, anchors(target), where)

    def test_startup_reading_stays_short(self):
        size = sum((ROOT / name).stat().st_size for name in STARTUP)
        self.assertLess(size, 40_000, "every agent reads these pages first: move details to the page they belong to")

    def test_code_map_names_what_exists(self):
        text = (DOCS / "CODE-MAP.md").read_text(encoding="utf-8")
        for path, name in re.findall(r"`([\w./-]+\.py)::([\w.]+)`", text):
            self.assertIn(name, definitions(ROOT / path), path)
        known = set().union(*(definitions(ROOT / path) for path in re.findall(r"`([\w./-]+\.py)(?:::[\w.]+)?`", text)))
        for name in re.findall(r"^\| `(\w+)`", text, re.M):
            self.assertIn(name, known | {"openai", "mock_llm", "coder"})

    def test_every_tool_finds_the_same_skills(self):
        def headers(folder):
            return {file.parent.name: file.read_text(encoding="utf-8").split("\n---\n")[0]
                    for file in (ROOT / folder / "skills").glob("*/SKILL.md")}
        self.assertEqual(headers(".claude"), headers(".agents"))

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
