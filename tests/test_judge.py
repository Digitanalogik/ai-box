"""P2.7: a verdict that the agent's code cannot reach. Runs the real probe runner of images/verifier/verify.py, without Docker."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from benchmark import fixtures
from benchmark.judges import JUDGES
from orchestrator import docker_driver
from orchestrator.judge import judge
from tests import s5_reference

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("verify", ROOT / "images/verifier/verify.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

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
}


def verdict(scenario, repairs, timeout_s=30):
    with tempfile.TemporaryDirectory() as folder:
        workspace, probe = Path(folder, "workspace"), Path(folder, "probe.py")
        workspace.mkdir()
        fixtures.materialize(str(workspace), scenario)
        for rel, text in repairs.items():
            (workspace / rel).parent.mkdir(parents=True, exist_ok=True)
            (workspace / rel).write_text(text, encoding="utf-8")
        task = JUDGES[scenario]
        probe.write_text(task["probe"], encoding="utf-8")
        report = verify.verify_workspace(str(workspace), probe=str(probe), checks=tuple(task["expected"]), timeout_s=timeout_s)
        return judge(json.loads(json.dumps(report)), task["expected"])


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

    def test_an_endless_loop_ends_at_the_time_limit(self):
        result = verdict("S1", {"textkit/normalize.py": "while True: pass\n"}, timeout_s=1)
        self.assertEqual((result["passed"], result["timed_out"]), (False, True))

    def test_only_equal_observations_of_an_intact_run_count(self):
        clean = dict(snapshot_problems=[], timed_out=False, teardown_incomplete=False, passed=True)
        for observations, more, expected in (
                (dict(a='["tuple", [1, "x"]]'), {}, True), (dict(a='["list", [1, "x"]]'), {}, False), ({}, {}, False), (None, {}, False),
                (dict(a=None), {}, False), (dict(a="[" * 100_000), {}, False), (dict(a='["code", []]'), {}, False), (dict(a="[]"), {}, False),
                (dict(a='["tuple", [1, "x"]]'), dict(timed_out=True), False),
                (dict(a='["tuple", [1, "x"]]'), dict(snapshot_problems=[dict(kind="symlink", path="a")]), False),
                (dict(a='["tuple", [1, "x"]]'), dict(teardown_incomplete=None), False)):
            with self.subTest(observations=str(observations)[:40], more=more):
                self.assertIs(judge(dict(clean, observations=observations, **more), dict(a=(1, "x")))["passed"], expected)
        self.assertFalse(judge(dict(clean, observations={}), {})["passed"])

    def test_the_driver_judges_and_never_shows_the_expected_values_to_the_container(self):
        cli = docker_driver.DockerCLI(docker_driver.DockerEndpoint("unix:///var/run/docker.sock", "rootful_unarmed", "/var/run/docker.sock", ""))
        for observations, expected in ((dict(a='"secret"'), True), (dict(a='"other"'), False)):
            out = dict(schema="sandbox.verifier.v1", passed=True, snapshot_problems=[], timed_out=False, teardown_incomplete=False,
                       observations=observations)
            with mock.patch.object(cli, "_run", return_value=subprocess.CompletedProcess([], 1, json.dumps(out), "")) as run:
                result = cli.run_verifier_container(image="agent-sandbox/verifier:dev", workspace_dir=Path("/w"), runner="unittest",
                                                    test_path=None, timeout_s=10, probe=Path("/p"), expected=dict(a="secret"))
            self.assertIs(result["passed"], expected)
            self.assertNotIn("secret", " ".join(run.call_args.args[0]))


if __name__ == "__main__":
    unittest.main()
