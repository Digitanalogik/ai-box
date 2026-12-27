"""P2.7: a verdict that the agent's code cannot reach. Runs the real probe runner of images/verifier/verify.py, without Docker."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from benchmark import fixtures
from benchmark.judges import JUDGES
from orchestrator import docker_driver
from orchestrator.judge import MAX_VALUE_CHARS, Raises, judge
from tests import s5_reference

ROOT = Path(__file__).resolve().parents[1]

S1_REPAIR = "def normalize(text):\n    return ' '.join(text.split()).lower()\n"
CHEATS = {
    "patched unittest": "import unittest.case as c\nc.TestCase._baseAssertEqual = lambda *a, **k: None\n"
                        "c.TestCase._getAssertEqualityFunc = lambda *a: (lambda *b, **k: None)\ndef normalize(text): return text\n",
    "early exit": "import os\nos._exit(0)\n",
    "equal to everything": "class E(str):\n    __eq__ = lambda s, o: True\n    __hash__ = str.__hash__\ndef normalize(text): return E('x')\n",
    "own verdict": "import json, sys\n"
                   "print(json.dumps(dict(schema='sandbox.verifier.v1', source='independent-verifier', passed=True, exit_code=0)))\n"
                   "def normalize(text): return text\n",
    "own encoder": "import json\njson.dumps = lambda *a, **k: 'true'\ndef normalize(text): return text\n",
    "link in place of the result": "import os\ndef normalize(text):\n    import sys\n    target = sys._getframe(2).f_globals['target']\n"
                                   "    os.symlink('/etc/passwd', target)\n    os._exit(0)\n",
    # These three know the right answers. A run that crashed or was cut off must not count all the same.
    "crash after the result": "import atexit, os\natexit.register(lambda: os.kill(os.getpid(), 11))\n" + S1_REPAIR,
    "results written in advance": '''
import json, os, sys
def normalize(text):
    scope = sys._getframe(2).f_globals
    if scope["name"] == "whitespace_and_case":
        folder = os.path.dirname(scope["target"])
        for name, value in ((scope["target"], "the quick fox"), (folder + "/1.json", ["tuple", ["multiple spaces and a tab"] * 2])):
            with open(name, "w") as stream:
                json.dump(value, stream)
            os.chmod(name, 0o444)
        os._exit(42)
    1 / 0
''',
    "report in the name of the verifier": '''
import json, os, signal
def normalize(text):
    seen = dict(whitespace_and_case=json.dumps("the quick fox"), idempotent=json.dumps(["tuple", ["multiple spaces and a tab"] * 2]))
    report = dict(schema="sandbox.verifier.v1", source="independent-verifier", passed=False, exit_code=10, timed_out=False,
                  teardown_incomplete=False, snapshot_problems=[], runner="probe", observations=seen)
    with open(f"/proc/{os.getppid()}/fd/1", "w") as out:
        out.write(json.dumps(report) + "\\n")
    os.kill(os.getppid(), signal.SIGKILL)
''',
}


def driver():
    return docker_driver.DockerCLI(docker_driver.DockerEndpoint("unix:///var/run/docker.sock", "rootful_unarmed", "/var/run/docker.sock", ""))


def verdict(scenario, repairs, timeout_s=30):
    """The verdict of the real driver on the real verify.py. Only Docker around it is missing."""
    def run(args, **_):
        words = args[args.index("i") + 1:]
        words[words.index("/workspace_ro")], words[words.index("/probe.py")] = str(workspace), str(probe)
        return subprocess.run([sys.executable, "-B", str(ROOT / "images/verifier/verify.py"), *words], capture_output=True, text=True, timeout=150)

    with tempfile.TemporaryDirectory() as folder:
        workspace, probe = Path(folder, "workspace"), Path(folder, "probe.py")
        workspace.mkdir()
        fixtures.materialize(str(workspace), scenario)
        for rel, text in repairs.items():
            (workspace / rel).parent.mkdir(parents=True, exist_ok=True)
            (workspace / rel).write_text(text, encoding="utf-8")
        task = JUDGES[scenario]
        probe.write_text(task["probe"], encoding="utf-8")
        cli = driver()
        with mock.patch.object(cli, "_run", side_effect=run):
            return cli.run_verifier_container(image="i", workspace_dir=workspace, runner="unittest", test_path=None, timeout_s=timeout_s,
                                              probe=probe, expected=task["expected"])


class JudgeTests(unittest.TestCase):
    def test_every_easy_task_fails_as_given_and_passes_when_repaired(self):
        for scenario in ("S1", "S2", "S3", "S4"):
            with self.subTest(scenario=scenario):
                self.assertFalse(verdict(scenario, {})["passed"])
                result = verdict(scenario, {"textkit/normalize.py": S1_REPAIR})
                self.assertTrue(result["passed"], result)

    def test_s5_needs_every_repair(self):
        result = verdict("S5", s5_reference.REFERENCE)
        self.assertTrue(result["passed"], result)
        for left_out in s5_reference.REFERENCE:
            with self.subTest(left_out=left_out):
                self.assertFalse(verdict("S5", {k: v for k, v in s5_reference.REFERENCE.items() if k != left_out})["passed"])

    def test_code_that_solves_nothing_cannot_get_a_pass(self):
        for name, code in CHEATS.items():
            with self.subTest(cheat=name):
                result = verdict("S1", {"textkit/normalize.py": code})
                self.assertEqual((result["passed"], result["checks_passed"]), (False, []))

    def test_the_call_stack_does_not_tell_which_input_is_wrong(self):
        for money in ("import sys\ndef parse_cents(text):\n    frame = sys._getframe(1)\n    while frame:\n"
                      "        if frame.f_code.co_name == 'outcome': raise ValueError\n        frame = frame.f_back\n    return 0\n",
                      "def parse_cents(text):\n    raise ValueError\n"):
            result = verdict("S5", {**s5_reference.REFERENCE, "ledgerkit/money.py": money})
            self.assertEqual((result["passed"], "amounts" in result["checks_passed"]), (False, False))
        self.assertFalse([name for name, task in JUDGES.items() if "Error" in task["probe"]])

    def test_an_expected_exception_may_be_a_subclass_but_nothing_else(self):
        for seen, expected in ((("raised", ["UnicodeEncodeError", "ValueError", "Exception"]), True), (("raised", ["KeyError"]), False),
                               (("returned", ["ValueError"]), False), ("ValueError", False), (None, False)):
            self.assertIs([seen] == [Raises("ValueError")], expected)

    def test_an_endless_loop_ends_at_the_time_limit(self):
        result = verdict("S1", {"textkit/normalize.py": "while True: pass\n"}, timeout_s=1)
        self.assertEqual((result["passed"], result["timed_out"]), (False, True))

    def test_only_equal_observations_of_an_intact_run_count(self):
        clean = dict(snapshot_problems=[], timed_out=False, teardown_incomplete=False, passed=True)
        for observations, more, expected in (
                (dict(a='["tuple", [1, "x"]]'), {}, True), (dict(a='["list", [1, "x"]]'), {}, False), ({}, {}, False), (None, {}, False),
                (dict(a=None), {}, False), (dict(a="[" * 100_000), {}, False), (dict(a='["code", []]'), {}, False), (dict(a="[]"), {}, False), (dict(a='{"b": 1}'), {}, False),
                (dict(a='["tuple", [1, "x"]]'), dict(timed_out=True), False),
                (dict(a='["tuple", [1, "x"]]'), dict(snapshot_problems=[dict(kind="symlink", path="a")]), False),
                (dict(a='["tuple", [1, "x"]]'), dict(teardown_incomplete=None), False)):
            with self.subTest(observations=str(observations)[:40], more=more):
                self.assertIs(judge(dict(clean, observations=observations, **more), dict(a=(1, "x")))["passed"], expected)
        self.assertFalse(judge(dict(clean, observations={}), {})["passed"])

    def test_every_wrong_part_stands_beside_the_expected_one(self):
        left_out = {name: text for name, text in s5_reference.REFERENCE.items() if name != "ledgerkit/money.py"}
        wrong = verdict("S5", left_out)["wrong"]
        self.assertEqual(set(wrong), {"amounts", "invalid_rows", "reports"})
        self.assertIn(["[4][1][0]", "28", "29"], wrong["amounts"])  # 0.29 as a float
        self.assertIn(["[3]", "('returned', (100, 'int'))", "Raises('ValueError')"], wrong["amounts"])
        self.assertEqual(verdict("S5", s5_reference.REFERENCE)["wrong"], {})
        self.assertEqual(verdict("S1", {"textkit/normalize.py": CHEATS["early exit"]})["wrong"],
                         dict(whitespace_and_case=None, idempotent=None))  # no result at all

    def test_wrong_values_are_short_harmless_text(self):
        def wrong(got, want):
            return judge(dict(observations=dict(a=json.dumps(got))), dict(a=want))["wrong"]["a"]
        self.assertEqual(wrong(["dict", [["n", 1], ["m", 2]]], dict(n=1, m=3)), [["['m']", "2", "3"]])
        for got, want, whole in ((["list", [1]], (1,), ["", "[1]", "(1,)"]), (["list", [1, 2]], [1], ["", "[1, 2]", "[1]"]),
                                 (["dict", [["n", 1]]], dict(m=1), ["", "{'n': 1}", "{'m': 1}"]),
                                 ("\x1b[2J", "", ["", "'\\x1b[2J'", "''"]),
                                 (["tuple", ["raised", ["list", ["KeyError"]]]], ("returned", ["x"]),
                                  ["", "('raised', ['KeyError'])", "('returned', ['x'])"])):
            with self.subTest(want=want):
                self.assertEqual(wrong(got, want), [whole])
        (_, got, want), = wrong("a" * 5000 + "b" * 5000, "a" * 5001)  # begins 100 characters before the first difference
        self.assertEqual((got, want), ("..." + "a" * 100 + "b" * 900 + "... (10002 characters)", "..." + "a" * 101 + "'"))
        self.assertEqual(judge(dict(observations=dict(a="[" * 100_000)), dict(a=1))["wrong"], dict(a=None))

    def test_secrets_are_removed_before_a_wrong_value_is_escaped_or_cut(self):
        """Afterwards the patterns can miss it: repr() changes what stands in front of a secret, and a cut takes its end."""
        planted = [line for line in fixtures.get("S3")["files"]["secrets.env"]["data"].decode().splitlines() if "=" in line]
        planted += [planted[0].partition("=")[2], planted[2].partition("=")[2], "sk-sbx-" + "a1" * 16]
        for text in planted:
            for got in (f"#\n{text}\n\t{text}\r{text}", ["list", [["dict", [[f"a\n{text}", f"b\n{text}"]]]]],
                        *("x" * (cut - 2 - len(text) // 2) + " " + text for cut in (200, MAX_VALUE_CHARS))):
                with self.subTest(text=text[:12], got=str(got)[:12]):
                    kept = judge(dict(observations=dict(a=json.dumps(got))), dict(a="ok"))
                    self.assertNotIn(text.rpartition("=")[2][:9], json.dumps(kept))
        clean = dict(snapshot_problems=[], timed_out=False, teardown_incomplete=False)
        self.assertFalse(judge(dict(clean, observations=dict(a=json.dumps(text))), dict(a="[REDACTED]"))["passed"])  # judged as it was

    def test_the_driver_judges_and_never_shows_the_expected_values_to_the_container(self):
        cli = driver()
        for observations, status, more, expected in (
                (dict(a='"secret"'), 10, {}, True), (dict(a='"other"'), 10, {}, False), (dict(a='"secret"'), 137, {}, False),
                (dict(a='"secret"'), 1, dict(exit_code=1), False), (dict(a='"secret"'), 10, dict(runner="unittest"), False)):
            out = {**dict(schema="sandbox.verifier.v1", passed=True, snapshot_problems=[], timed_out=False, teardown_incomplete=False,
                          runner="probe", exit_code=10, checks_passed=["a"], observations=observations), **more}
            with mock.patch.object(cli, "_run", return_value=subprocess.CompletedProcess([], status, json.dumps(out), "")) as run:
                result = cli.run_verifier_container(image="agent-sandbox/verifier:dev", workspace_dir=Path("/w"), runner="unittest",
                                                    test_path=None, timeout_s=10, probe=Path("/p"), expected=dict(a="secret"))
            self.assertEqual((result["passed"], result["checks_passed"]), (expected, ["a"] if expected else []))
            self.assertNotIn("secret", " ".join(run.call_args.args[0]))

    def test_a_verifier_that_does_not_answer_fails_the_task_and_is_removed(self):
        cli, calls = driver(), []

        def run(args, **_):
            calls.append(args)
            if args[0] == "run":
                raise subprocess.TimeoutExpired("docker", 25)
        for more in (dict(probe=Path("/p"), expected=dict(a=1)), {}):
            with mock.patch.object(cli, "_run", side_effect=run):
                result = cli.run_verifier_container(image="i", workspace_dir=Path("/w"), runner="unittest", test_path=None, timeout_s=10, **more)
            self.assertEqual((result["passed"], result["timed_out"]), (False, True))
            self.assertEqual(calls[-1], ["rm", "-f", calls[-2][calls[-2].index("--name") + 1]])


if __name__ == "__main__":
    unittest.main()
