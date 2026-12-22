"""Documentation is part of the interface. Check links, the roadmap, the map of the code, rules, skills and evidence."""
import ast
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import unittest

from tools.backlog import build
from tools.traceability import DOCS, ROOT, WORK_ITEM, open_work
from observe.events import validate
from controller.policy import POLICY_HASH

FIXTURES = Path(__file__).with_name("fixtures")
GROUPS = ("Now", "Next", "Later", "Parked")
STARTUP = ("AGENTS.md", "CLAUDE.md", "SECURITY.md", "docs/README.md", "docs/ROADMAP.md")


def prose(file):
    """The text of a page without its code blocks."""
    return re.sub(r"^```.*?^```", "", file.read_text(encoding="utf-8"), flags=re.S | re.M)


@cache
def anchors(file):
    """The names that GitHub gives to the headings of a page, plus explicit ones."""
    found, seen = set(), {}
    text = prose(file)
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
        roadmap = open_work((DOCS / "ROADMAP.md").read_text(encoding="utf-8"))
        groups = [when for when, *_ in roadmap.values()]
        self.assertLessEqual(set(groups), set(GROUPS))
        self.assertEqual(groups, sorted(groups, key=GROUPS.index), "rows stand in the order Now, Next, Later, Parked")
        self.assertLessEqual(groups.count("Now"), 5, "finish or move a row before adding one")
        page = build()
        for key, (_, _, _, size, _) in roadmap.items():
            self.assertIn(size, ("S", "M", "L"), key)
            self.assertIn(f'"id": "{key}"', page)
        for name in ("docs/ROADMAP.md", "SECURITY.md"):
            for key in re.findall(rf"\b{WORK_ITEM}\b", prose(ROOT / name)):
                self.assertIn(key, roadmap, f"{name} names a row that is gone")

    def test_roadmap_row_is_read_or_refused_but_never_skipped(self):
        page = ("\n## Open work\n\n| ID | When | Task | Done when | Size | Refs |\n|---|---|---|---|---|---|\n"
                "| M1.1 | Now | Task | Result | S | Docs |\n")
        self.assertEqual(open_work(page), {"M1.1": ["Now", "Task", "Result", "S", "Docs"]})
        for row in (
            "| **C9** | Now | Task | Result | S | Docs |", "| [C9](x.md) | Now | Task | Result | S | Docs |",
            "| X9 | Now | Task | Result | S | Docs |", "| | Now | Task | Result | S | Docs |",
            "| M1.1 | Now | Task | Result | S | Docs |", "| C9 | Now | Task | | S | Docs |",
            "| C9 | Now | Task | Result | S |", "C9 | Now | Task | Result | S | Docs",
            "\n| C9 | Now | Task | Result | S | Docs |",
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                open_work(page + row + "\n")
        with self.assertRaises(ValueError):
            open_work(page.replace("Open work", "Open tasks"))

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

    def test_every_tool_loads_the_same_rules_and_skills(self):
        self.assertRegex(prose(ROOT / "CLAUDE.md"), r"(?m)^@AGENTS\.md$", "Claude Code gets the rules only by this import")
        self.assertIn("Read `AGENTS.md`", prose(ROOT / ".clinerules/01-project.md"))

        def skills(folder):
            return {file.parent.name: file.read_text(encoding="utf-8").partition("\n---\n")
                    for file in (ROOT / folder / "skills").glob("*/SKILL.md")}
        sources, pointers = skills(".agents"), skills(".claude")
        self.assertEqual(sources.keys(), pointers.keys())
        for name, (header, _, body) in sources.items():
            self.assertIn(f"\nname: {name}\n", header)
            self.assertTrue(body.strip(), name)
            self.assertEqual(pointers[name][0], header, name)
            self.assertIn(f"Read `.agents/skills/{name}/SKILL.md` in this repository and follow it.", pointers[name][2])

    def test_evidence_still_matches_its_checksums(self):
        """Paths in a checksum file start at the root if they begin with docs/, otherwise at the file's own folder."""
        manifests = list((DOCS / "results").glob("*.sha256"))
        self.assertTrue(manifests)
        for manifest in manifests:
            for line in manifest.read_text(encoding="utf-8").splitlines():
                digest, name = line.split(maxsplit=1)
                file = (ROOT if name.startswith("docs/") else manifest.parent) / name
                self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), digest, f"{manifest.name}: {name}")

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
