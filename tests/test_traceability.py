"""Documentation is part of the interface: links, roadmap, map of the code, rules, skills and evidence."""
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
FOLDERS = {folder.name for folder in ROOT.iterdir() if folder.is_dir() and not folder.name.startswith(".")
           and folder.name not in ("evidence", "out", "reviews", "tests") and next(folder.rglob("*.py"), None)}
AGAINST_THE_RULE = {
    "controller/review.py", "gateway/contract.py", "lab/gvisor.py", "lab/matrix.py",  # they go with P2.5
    "lab/vm0/evidence.py",  # goes with M3.26
    "policy/profiles/compiler.py",  # needs AttestationSpec from orchestrator/attest.py
}


def prose(file):
    """The text of a page without comments and code blocks. One that is never closed runs to the end."""
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", file.read_text(encoding="utf-8"), flags=re.S)
    return re.sub(r"^[ \t]*(```+|~~~+).*?(?:^[ \t]*\1[`~]*[ \t]*$|\Z)", "", text, flags=re.S | re.M)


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
        following = int(re.search(r"next free number is (\d+)", prose(DOCS / "ROADMAP.md"))[1])
        self.assertGreater(following, max(int(key[3:]) for key in roadmap if key.startswith("M3.")), "count it up")

    def test_roadmap_row_is_read_or_refused_but_never_skipped(self):
        head, line = "\n## Open work\n\n| ID | When | Task | Done when | Size | Refs |\n", "|---|---|---|---|---|---|\n"
        first, second = "| M1.1 | Now | Task | Result | S | Docs |\n", "| M1.2 | Now | Task | Result | S | Docs |\n"
        page = head + line + first
        self.assertEqual(open_work(page), {"M1.1": ["Now", "Task", "Result", "S", "Docs"]})
        for row in (
            "| **C9** | Now | Task | Result | S | Docs |", "| [C9](x.md) | Now | Task | Result | S | Docs |",
            "| X9 | Now | Task | Result | S | Docs |", "| | Now | Task | Result | S | Docs |",
            "| M1.1 | Now | Task | Result | S | Docs |", "| C9 | Now | Task | | S | Docs |",
            "| C9 | Now | Task | Result | S |", "C9 | Now | Task | Result | S | Docs",
            "\n| C9 | Now | Task | Result | S | Docs |", "| C9 | Now | Task | Result | S | Docs | and more",
            "and | C9 | Now | Task | Result | S | Docs |", "<!-- | C9 | Now | Task | Result | S | Docs | -->",
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                open_work(page + row + "\n")
        for name, broken in {
            "other heading": page.replace("Open work", "Open tasks"), "no rows": head + line,
            "no line below the columns": head + first + second, "a row above that line": head + first + line + second,
            "the section twice": page + page.replace("M1.1", "M1.2"), "in a comment": f"<!--{page}-->",
            "in a code block": f"\n```{page}```\n",
            "a second table elsewhere": page + "\n## More\n\n| ID | Task |\n|---|---|\n| M1.2 | Task |\n",
        }.items():
            with self.subTest(name), self.assertRaises(ValueError):
                open_work(broken)

    def test_docs_link_only_to_available_paths(self):
        files = [
            *ROOT.glob("*.md"),
            *(file for folder in ("contracts", "docs", "images", "lab", "reviews", ".agents", ".claude", ".clinerules")
              for file in (ROOT / folder).rglob("*.md")),
        ]
        for file in files:
            text = re.sub(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", "", file.read_text(encoding="utf-8"))
            for link in re.findall(r"\]\(([^)]+)\)", text):  # everywhere but in `code`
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
        names = re.findall(r"`([^`]+)`", (DOCS / "CODE-MAP.md").read_text(encoding="utf-8"))
        paths = {path for path in (name.partition("::")[0] for name in names if "/" in name) if (ROOT / path).exists()}
        defined = {path: definitions(ROOT / path) for path in paths if path.endswith(".py")}
        # Two APIs, a model name, a setting, and the module and the client without a real model.
        others = {"openai", "anthropic", "coder", "pi_socket", "mock_llm", "reference"}
        single = others.union(FOLDERS, paths, *defined.values())

        def exists(name):
            path, _, symbol = name.partition("::")
            return symbol in defined.get(path, ()) if symbol else name in single
        self.assertEqual([name for name in names if not exists(name)], [], "the map names what does not exist")

    def test_imports_go_one_way(self):
        """The line in the map of the code is the rule: a folder imports only from the folders further right."""
        line = re.search(r"^`tools` →.*$", prose(DOCS / "CODE-MAP.md"), re.M)[0]
        rank = {name: place for place, group in enumerate(line.split("→")) for name in re.findall(r"`(\w+)`", group)}
        self.assertEqual(rank.keys(), FOLDERS)
        rank.update(reviews=-1, tests=-1)
        against = set()
        for folder in FOLDERS:
            for file in (ROOT / folder).rglob("*.py"):
                for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                    modules = [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else (
                        [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
                    targets = {module.partition(".")[0] for module in modules} & rank.keys() - {folder}
                    if any(rank[target] <= rank[folder] for target in targets):
                        against.add(str(file.relative_to(ROOT)))
        self.assertEqual(against, AGAINST_THE_RULE, "move the import, or delete an exception that is no longer needed")

    def test_every_tool_loads_the_same_rules_and_skills(self):
        self.assertRegex(prose(ROOT / "CLAUDE.md"), r"(?m)^@AGENTS\.md$", "only this gives Claude Code the rules")
        self.assertIn("Read `AGENTS.md`", prose(ROOT / ".clinerules/01-project.md"))

        def skills(folder):
            found = {}
            for entry in (ROOT / folder / "skills").iterdir():
                self.assertIn("SKILL.md", [file.name for file in entry.iterdir()], entry)
                file = entry / "SKILL.md"
                self.assertEqual(file.resolve(), file, "a linked folder stops every series")
                found[entry.name] = prose(file).partition("\n---\n")
            return found
        sources, pointers = skills(".agents"), skills(".claude")
        self.assertTrue(sources)
        self.assertEqual(sources.keys(), pointers.keys())
        for name, (header, _, body) in sources.items():
            self.assertRegex(header, rf"\A---\nname: {name}\ndescription: (>-\n  )?\w")
            self.assertTrue(body.strip(), name)
            self.assertEqual(pointers[name][0], header, name)
            self.assertRegex(pointers[name][2], rf"\A\nRead `\.agents/skills/{name}/SKILL\.md` in this repository "
                                                r"and follow it\. .*\n\Z", "one paragraph that leads to the source")

    def test_evidence_still_matches_its_checksums(self):
        """Paths in a checksum file start at the root if they begin with docs/, otherwise at the file's own folder."""
        results, listed = DOCS / "results", set()
        for manifest in results.rglob("*.sha256"):
            lines = manifest.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines, manifest.name)
            for line in lines:
                digest, name = line.split(maxsplit=1)
                file = ((ROOT if name.startswith("docs/") else manifest.parent) / name).resolve()
                self.assertTrue(file.is_relative_to(results), f"{manifest.name}: {name}")
                self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), digest, f"{manifest.name}: {name}")
                listed.add(file)
        evidence = {file for file in results.rglob("*") if file.is_file() and file.suffix not in (".md", ".sha256")}
        self.assertFalse(evidence - listed, "evidence without a checksum")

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
