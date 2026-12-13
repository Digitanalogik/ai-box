"""Count lifecycle decisions inside the three original synthetic mutation loops."""
from collections import Counter
import json
from unittest.mock import patch
import test_vm0_lifecycle as t


def count(test):
    counts = Counter()
    real = t.lifecycle.validate

    def track(*args, **kw):
        result = real(*args, **kw)
        counts[result["status"] + " " + ",".join(a["verb"] for a in result["next_actions"])] += 1
        return result

    with patch.object(t.lifecycle, "validate", track):
        result = t.Robustness(test).run()
        if not result.wasSuccessful():
            raise AssertionError(test)
    return counts


if __name__ == "__main__":
    names = ("test_value_mutations_fail_closed", "test_nested_mutations_fail_closed",
             "test_deep_mutations_never_raise")
    counts = {name: count(name) for name in names}
    print(json.dumps({"count": sum(sum(x.values()) for x in counts.values()), "tests": counts}, indent=2))
