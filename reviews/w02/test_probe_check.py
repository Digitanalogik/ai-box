"""Private synthetic summary consistency, also test the CLI without any IPC."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest

from lab.peer import stop_probe as probe
from reviews.w02.probe_check import main, verify
from tests.test_peer_probe_review import fixture, STUB


def report():
    rows = [probe.trial_row(fixture(v.name), v, i, None)
            for v in probe.VARIANTS for i in range(probe.REPEAT_TRIALS)]
    return probe.summary_payload(rows, STUB, STUB, 0)


class DiagnosticChecks(unittest.TestCase):
    def test_complete_table_is_diagnostic_only(self):
        verdict = verify(report())
        self.assertEqual(verdict["rechecked_closure_windows"], 6)
        self.assertEqual(verdict["worker_reports"], 6)
        self.assertEqual(verdict["independent_effects_verified"], 0)
        self.assertFalse(verdict["release"] or verdict["authenticated"]
                         or verdict["task_1_7_verified"])

    def test_invalid_facts_even_if_local_flags_pass(self):
        baseline = report()
        for name, changes in (
                ("lost_ack", {"grant_issued": True}),
                ("independent_stop", {"stop_processed_ns": 10}),
                ("independent_stop", {"closure_ns": 20}),
                ("healthy_control", {"verified_effect": True}),
                ("healthy_control", {"receiver_reason": "stopped"}),
                ("healthy_control", {"worker_report_ns": 481}),
                ("critical_replay", {"correlated_storage_faults": 1}),
                ("wrong_attempt", {"committed_rows": False}),
                ("wrong_attempt", {"trial": 2}),
                ("critical_replay", {"trial": False})):
            with self.subTest(name=name, changes=changes):
                doc = deepcopy(baseline)
                doc["variants"][name]["rows"][0].update(changes)
                with self.assertRaises(ValueError):
                    verify(doc)

    def test_aggregate_cannot_create_a_closure(self):
        doc = report()
        doc["denominators"]["closures_during_delay_measured"] = 9
        with self.assertRaises(ValueError):
            verify(doc)

    def test_cli_malformed_and_duplicate_keys_have_fixed_response(self):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "summary.json"
            for raw in (b"{}", b"NaN", b'{"a":1,"a":2}', b'{"variants":null}',
                        b"ignored"*100000, b"\xff"):
                data.write_bytes(raw)
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main([data]), 1)
                self.assertEqual(json.loads(output.getvalue()), {"consistent": False, "release": False})
