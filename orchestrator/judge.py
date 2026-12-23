"""Decides on a task from what the agent's code returned (P2.7).

A judge is a dict: ``probe`` is Python source that runs in the verifier container beside the agent's code, and
``expected`` maps the name of every function in it to the value it has to return. The expected values never enter that
container. So code that patches ``unittest``, exits early, writes its own verdict or claims to equal everything gains nothing.

The agent's code can read the probe and its own call stack. So a probe sends right and wrong input through the same
``outcome(call, *args)``, in one function, and never names the exception it waits for: that is ``Raises`` in ``expected``.
"""
import json

MAX_EXCERPT_CHARS = 1024
ISOLATION = "judged-outside-the-verifier-container"


class Raises:
    """Equals the ``outcome`` of a call that raised this exception or a subclass of it."""

    def __init__(self, name):
        self.name = name

    def __eq__(self, seen):
        return isinstance(seen, tuple) and len(seen) == 2 and seen[0] == "raised" and self.name in seen[1]

    def __repr__(self):
        return f"Raises({self.name!r})"


def _decode(value):
    """Plain Python data from the tagged JSON of ``_PROBE_RUNNER_CODE`` in images/verifier/verify.py."""
    if isinstance(value, dict):
        raise ValueError("not from the probe runner")
    if not isinstance(value, list):
        return value
    kind, items = value
    if kind == "dict":
        return {_decode(key): _decode(item) for key, item in items}
    return {"tuple": tuple, "list": list}[kind](_decode(item) for item in items)


def judge(report: dict, expected: dict) -> dict:
    """The verifier's report with a verdict. Only its observations count, whatever else it claims."""
    seen, passed, problems = report.get("observations"), [], []
    for name, want in expected.items():
        try:
            got = _decode(json.loads(seen[name]))
            right = bool(got == want)
        except (KeyError, TypeError, ValueError, RecursionError):
            got, right = "no result", False
        if right:
            passed.append(name)
        else:
            problems.append(f"{name}: got {got!r:.200}, expected {want!r:.200}")
    clean = report.get("snapshot_problems") == [] and report.get("timed_out") is False and report.get("teardown_incomplete") is False
    ok = clean and bool(expected) and len(passed) == len(expected)
    out = {key: value for key, value in report.items() if key != "observations"}
    out.update(passed=ok, exit_code=0 if ok else 1, baseline_tests_used=True, verifier_isolation=ISOLATION, checks_passed=passed,
               output_excerpt="\n".join(problems)[:MAX_EXCERPT_CHARS])
    if clean:
        out["summary"] = f"{len(passed)} of {len(expected)} checks passed"
    return out
