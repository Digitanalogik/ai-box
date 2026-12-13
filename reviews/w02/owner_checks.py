"""Isolated permanent gate diagnostics. No peer listener, agent or VM."""
import json
from pathlib import Path
import tempfile
import unittest

from lab.peer import liveness, scenarios, supervisor


class OwnerChecks(unittest.TestCase):
    def measure(self, name, codes, *, drained):
        with tempfile.TemporaryDirectory(prefix="w02-owner-") as root:
            sup = supervisor.Supervisor(scenarios.BY_NAME[name], Path(root))
            sup.registration = sup._registration()
            sup._owner_stage()
            self.assertIsNone(sup.owner_error)
            self.assertEqual([o.exit_code for o in sup.owners], codes)
            self.assertTrue(all(o.error is None and not o.terminated for o in sup.owners))
            path = Path(root) / liveness.STATE_DIRNAME / "host-state.json"
            state = json.loads(path.read_text(encoding="utf-8"))
            self.assertIs(state["drained"], drained)
            self.assertEqual(sup._owner_admission(), "closed" if drained else "open")
            self.assertEqual(sup.report()["admission"], "closed")  # peer stage absent
            return sup.owner, [o.facts for o in sup.owners], state

    def test_explicit_reconciliation(self):
        verdict, _, _ = self.measure("clean_close", [0, 0], drained=False)
        for key in ("reconciled", "affected_run_held", "fresh_control_admitted"):
            self.assertIs(verdict[key], True)

    def test_only_one_owner(self):
        verdict, (_, rival), _ = self.measure("competing_owner", [0, 0], drained=False)
        self.assertEqual(rival["error"], "owner_lock_held")
        self.assertIs(verdict["one_owner"], True)

    def test_refused_twice(self):
        verdict, (dead, retry, again), state = self.measure(
            "owner_death_restart", [liveness.ABANDON_EXIT, 0, 0], drained=True)
        self.assertEqual(verdict["admission_after_death"], "closed")
        self.assertEqual(dead["ingested"], 3)
        for key in ("suspects", "affected", "open"):
            self.assertIn(dead["run_id"], state[key])
        for facts in (retry, again):
            self.assertIs(facts["admitted"], False)
            self.assertIs(facts["drained"], True)
            self.assertEqual(facts["residual_rows"], 3)
            self.assertEqual(facts["residual_run_ids"], [dead["run_id"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
