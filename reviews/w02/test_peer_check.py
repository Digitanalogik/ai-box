"""Synthetic consistency checks only. The fixture has no provenance."""
import unittest
from lab.peer import evidence, scenarios
from lab.peer.__main__ import contract
from reviews.w02.peer_check import verify


def fixture():
    def row(name):
        labels = ["receiver"] + [label for label, script in scenarios.BY_NAME[name].producers]
        r = evidence.collect({"case": name, "release": False, "producer_ack_receipts": 3,
                              "receiver_ack_sends": 3, "admission": scenarios.BY_NAME[name].expect["admission"],
                              "children": [{"label": label, "stop_ns": 10, "exit_ns": 12} for label in labels]})
        r.update(real_ipc=True, divergences=[])
        if name == "owner_death_restart":
            r.update(owner_admission="closed", admission_after_death="closed")
        if name == "critical_storage_fault":
            r.update(first_decision_sequence=1, first_stop_preview=dict(
                sequence=2, send_to_preview_ns=3, preview_to_receipt_ns=1, send_to_receipt_ns=4))
        if name == "stop_during_storage_stall":
            r["stop_delivery"].update(stop_before_storage_possible=False,
                                      supervisor_action="STOP_AND_QUARANTINE", stall_entered_ns=9,
                                      stop_sent_ns=10, stall_end_ns=11, stop_processed_ns=12)
        return r
    rows = [row(name) for name in scenarios.BY_NAME]
    rep = [row("expected_child") for _ in range(10)]
    total = evidence.aggregate(rows, expected=19)
    total.update(repetitions=evidence.repetitions(rep, expected=10), contract=contract(rows + rep),
                 divergences=[])
    return dict(schema="lab.peer.summary/2", cases=rows, repetition_cases=rep, summary=total)


class SummaryCheck(unittest.TestCase):
    def test_consistent_numbers_still_confer_no_authority(self):
        result = verify(fixture())
        self.assertTrue(result["consistent"])
        self.assertFalse(any(result[k] for k in ("release", "effect_verified", "runtime_verified")))

    def test_wrong_claims_are_rejected(self):
        for change in (lambda r: r["repetition_cases"].pop(),
                       lambda r: r["cases"][-1].update(admission="open"),
                       lambda r: r["cases"][0].update(release=True),
                       lambda r: r["cases"][0]["child_exits"][0].update(stop_to_exit_ns=None),
                       lambda r: r["summary"]["denominators"].update(child_exits=38),
                       lambda r: r["cases"][1].update(case="expected_child")):
            data = fixture()
            change(data)
            with self.assertRaises(ValueError):
                verify(data)
