"""Decides on a task from what the agent's code returned (P2.7).

A judge is a dict: ``probe`` is Python source that runs in the verifier container beside the agent's code, and
``expected`` maps the name of every function in it to the value it has to return. The expected values never enter that
container. So code that patches ``unittest``, exits early, writes its own verdict or claims to equal everything gains nothing.

The agent's code can read the probe and its own call stack. So a probe sends right and wrong input through the same
``outcome(call, *args)``, in one function, and never names the exception it waits for: that is ``Raises`` in ``expected``.
"""
import json
import os.path

from gateway.server import scrub_secrets

MAX_EXCERPT_CHARS = 1024
MAX_VALUE_CHARS = 1000  # of one wrong value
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


def _beside(got: str, want: str) -> list:
    """Both texts, at most MAX_VALUE_CHARS of each. Long ones begin shortly before their first difference."""
    start = 0
    if max(len(got), len(want)) > MAX_VALUE_CHARS:
        start = max(0, len(os.path.commonprefix([got, want])) - 100)
    end = start + MAX_VALUE_CHARS
    return [("..." if start else "") + text[start:end] + (f"... ({len(text)} characters)" if len(text) > end else "")
            for text in (got, want)]


def _differences(got, want, place="") -> list:
    """[place, got, expected] for every wrong part. Containers of the same kind and size are compared part by part, but a
    call that raised instead of returning is one wrong value."""
    if got == want:
        return []
    if type(got) is type(want) in (list, tuple) and len(got) == len(want) and (want[0] != "returned" or got[0] == "returned"):
        parts = [(i, *pair) for i, pair in enumerate(zip(got, want))]
    elif type(got) is type(want) is dict and got.keys() == want.keys():
        parts = [(key, got[key], want[key]) for key in want]
    else:
        return [[place, *_beside(repr(got), repr(want))]]  # repr escapes control characters
    return [row for key, *pair in parts for row in _differences(*pair, f"{place}[{key!r}]")]


def judge(report: dict, expected: dict) -> dict:
    """The verifier's report with a verdict. Only its observations count, whatever else it claims.

    ``wrong`` maps every failed check to its wrong parts, without secrets, or to None if the agent's code gave no result."""
    seen, passed, problems, wrong = report.get("observations"), [], [], {}
    for name, want in expected.items():
        got = parts = None
        try:
            value = json.loads(seen[name])
            right = bool(_decode(value) == want)
            if not right:  # what we keep of it has no secrets. The verdict looked at the value as it was
                got = _decode(scrub_secrets(value))
                parts = _differences(got, want)
        except (KeyError, TypeError, ValueError, RecursionError):
            got, right = "no result", False
        if right:
            passed.append(name)
        else:
            problems.append(f"{name}: got {got!r:.200}, expected {want!r:.200}")
            wrong[name] = parts
    clean = report.get("snapshot_problems") == [] and report.get("timed_out") is False and report.get("teardown_incomplete") is False
    ok = clean and bool(expected) and len(passed) == len(expected)
    out = {key: value for key, value in report.items() if key != "observations"}
    out.update(passed=ok, exit_code=0 if ok else 1, baseline_tests_used=True, verifier_isolation=ISOLATION, checks_passed=passed,
               wrong=wrong, output_excerpt="\n".join(problems)[:MAX_EXCERPT_CHARS])
    if clean:
        out["summary"] = f"{len(passed)} of {len(expected)} checks passed"
    return out
