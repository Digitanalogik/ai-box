"""Reapply the original lifecycle mutation corpus to the v2 final verifier."""
from collections import Counter
import json
from unittest.mock import patch
import test_vm0_lifecycle as t
from test_vm0_bound import references
from lab.vm0.bound import assess

def run():
    real = t.lifecycle.validate
    plan, receipt = references()
    counts = Counter()
    def track(a, w, **kw):
        local = real(a, w, **kw)
        try:
            with patch.object(t.lifecycle, "validate", real):
                r = assess(a, w, plan, receipt)
            counts[r["status"]] += 1
        except Exception as exc:
            counts[type(exc).__name__+": "+str(exc)] += 1
        return local
    tests = ("test_value_mutations_fail_closed","test_nested_mutations_fail_closed","test_deep_mutations_never_raise")
    with patch.object(t.lifecycle, "validate", track):
        for name in tests:
            result = t.Robustness(name).run()
            if not result.wasSuccessful(): raise AssertionError(name)
    print(json.dumps({"count":sum(counts.values()),"outcomes":counts},sort_keys=True))
    return counts == {"BLOCKED":3524}
if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
