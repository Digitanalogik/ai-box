"""Compares the outcome of run_all.sh with what the study says.  python3 check_facts.py results-2026-12-28.txt
One line for each statement. The exit code is 1 if a statement does not hold.
A PASS means: the scripts behaved as the study reports. It says nothing about a real service, which none of them called."""

import re
import sys

TEXT = open(sys.argv[1]).read()
BLOCKS = re.split(r"(?m)^(?=######## |=== )", TEXT)  # a section, or one run inside it


def part(*start):
    """The section or run whose first line begins like this."""
    found = [b for b in BLOCKS if b.startswith(start)]
    assert found, f"no output for {start}"
    return found[0]


def section(title):
    return re.search(rf"(?ms)^######## [^\n]*{re.escape(title)}.*?(?=^########|\Z)", TEXT)[0]


def run(name):  # one case of box_host.py
    return part(f"=== {name}  [")


def native(name):
    return part(f"=== {name}: exit")


def has(block, *texts):
    return all(t in block for t in texts)


SOLVED, UNSOLVED = "task tests pass: True", "task tests pass: False"
SETTLED, UNSETTLED = "usage_check: {'settled': True", "usage_check: {'settled': False"
calls = lambda block: int(re.search(r"calls settled on host: (\d+)", block)[1])  # noqa: E731
CHECKS = [
    ("F1", "LB2: twelve clients solved 24 to 30 of 30 tasks", lambda: "solved 24 to 30 of 30 tasks" in TEXT),
    (
        "F1",
        "LB2: S1 to S5 solved in 179 of 180 runs, the five hard tasks in 137 of 180",
        lambda: sum(int(n) for n in re.findall(r"\bS[1-5] (\d+)/36", TEXT)) == 179 and "the five hard tasks: 137 of 180 solved" in TEXT,
    ),
    (
        "F2",
        "all ten tasks fail as given and pass when solved, without the box",
        lambda: len(re.findall(r"as given -> passed False", TEXT)) == 10 == len(re.findall(r"solved   -> passed True", TEXT)),
    ),
    (
        "F3",
        "39 of 48 columns are listed as possible in a native run, a mapping and not a measurement",
        lambda: has(section("F3:"), "48 columns", "  14  same source", "  18  reported by the client", "   7  from the kernel"),
    ),
    (
        "F4",
        "Claude Code and Codex count the tokens of a scripted run as the service does",
        lambda: section("F4:").count("PER-CALL TOKENS EQUAL TO THE SERVICE'S COUNT: True") == 3,
    ),
    ("F4", "Codex reports eight ends for four calls", lambda: "'response.completed': 8" in section("F4:")),
    (
        "F5",
        "the clients send the token of the subscription themselves",
        lambda: "Bearer [CLAUDE SUBSCRIPTION TOKEN]" in section("F5:") and "Bearer [CHATGPT TOKEN]" in section("F5:"),
    ),
    ("F5", "claude --bare takes no subscription", lambda: "Not logged in" in section("F5:")),
    (
        "F6",
        "today's code: a local run settles, a run against OpenRouter's format fails at the second request",
        lambda: has(run("control"), SOLVED, SETTLED) and has(run("today"), UNSOLVED, "reasoning_details"),
    ),
    ("F6", "the sketch solves S1 and settles", lambda: has(run("sketch"), SOLVED, SETTLED) and calls(run("sketch")) == 4),
    (
        "F6",
        "the sketch waits after a refusal, and gives up after three",
        lambda: has(run("sketch-429-once"), SOLVED, "[[429, 1.0]]") and "model response refused (429)" in run("sketch-refused-4x"),
    ),
    (
        "F6",
        "the sketch stops at a cut reply, an empty account, a key without a limit, its own cost limit and an unknown certificate",
        lambda: has(run("sketch-cut-reply"), "error: CloudError", UNSETTLED)
        and "refused (402)" in run("sketch-402")
        and all(calls(run(n)) == 0 for n in ("sketch-key-without-limit", "sketch-cost-limit", "sketch-unknown-certificate")),
    ),
    (
        "F6",
        "the gateway blocks a planted secret before it leaves",
        lambda: "dlp_blocked" in run("sketch-planted-secret") and calls(run("sketch-planted-secret")) == 1,
    ),
    ("F6", "the local route works as before", lambda: has(run("sketch-local-route"), SOLVED, SETTLED)),
    (
        "F6",
        "another provider is reported at the end only, and the next call still goes out",
        lambda: has(run("sketch-other-provider"), UNSETTLED, "served by SomeoneElse") and calls(run("sketch-other-provider")) == 4,
    ),
    ("F6", "GAP: a receipt for another model settles", lambda: SETTLED in run("receipt-other-model")),
    ("F6", "GAP: a receipt for another call settles", lambda: SETTLED in run("receipt-other-call")),
    ("F6", "a missing price is noticed", lambda: UNSETTLED in run("receipt-no-cost")),
    (
        "F6",
        "GAP: a missing price settles as $0 when the balance of the key comes late",
        lambda: has(run("receipt-no-cost-late-balance"), SETTLED, "'calls_usd': 0.0, 'charged_usd': 0.0"),
    ),
    (
        "F7",
        "the judge passes the local run and rejects the solved cloud run",
        lambda: has(section("F7, F16:"), "control: passed", "sketch: invalid  (client exit 0, task solved True)", "another model ran"),
    ),
    (
        "F8",
        "as gpt-6.3-astra Codex offers a script tool and sub-agents, as coder it does not",
        lambda: has(part("=== codex --model gpt-6.3-astra"), "functions.exec(custom)", "collaboration.")
        and "functions.exec(custom)" not in part("=== codex --model coder"),
    ),
    (
        "F9",
        "the secret scan misses all five examples of the audit",
        lambda: section("F9:").count("MISSED") == 5 and section("F9:").count("found") == 2,
    ),
    ("F10", "30 million tokens cost $120 as input or $600 as output of Opus", lambda: "$120 of input or $600 of output" in TEXT),
    (
        "F12",
        "the gateway gives a model it does not know the sampling of Qwen4",
        lambda: section("F12, section 5: what").count("{'temperature': 1.0, 'top_p': 0.95}") == 4,
    ),
    (
        "F12",
        "with it, the first request as Opus is refused. Without it, S1 is solved",
        lambda: has(part("=== claude-bare fixed"), "S1 solved False", "sampling not accepted")
        and "S1 solved True" in part("=== claude-bare free no fault")
        and "S1 solved True" in part("=== claude-normal free"),
    ),
    ("F12", "a cut reply leaves two calls with an unknown bill", lambda: part("=== claude-bare free cut").count("('ambiguous', None)") == 2),
    (
        "F13",
        "by default a command of the agent can read the login, in both clients",
        lambda: "other processes True | file True" in native("claude-plan login")
        and "file True" in native("codex login")
        and "SIMULATED" in native("claude-plan read"),
    ),
    (
        "F13",
        "settings of the vendor hide it, and S1 is still solved",
        lambda: all(
            has(native(n), "solved True") and "SIMULATED" not in native(n) and "True | file" not in native(n) and "file True" not in native(n)
            for n in ("claude-plan hidden narrow", "claude-plan hidden read", "codex hidden")
        ),
    ),
    (
        "F14",
        "with default permissions both clients end with exit 0 and an unsolved task",
        lambda: all("exit 0, solved False" in native(n) for n in ("claude default", "codex default")),
    ),
    (
        "F14",
        "with the permissions that the vendors document, both solve it",
        lambda: all("exit 0, solved True" in native(n) for n in ("claude narrow", "codex narrow")),
    ),
    ("F15", "the solutions of S5 to S9 are public", lambda: "s5_reference.py hard_reference.py" in section("F2, F15:")),
    (
        "F16",
        "today's rules refuse Pi the 64,000 tokens per reply that LB2 used",
        lambda: has(
            section("F7, F16:"),
            " 64,000 tokens: accepted by the plan of LB2, refused by the plan of today",
            "256,500 tokens: refused by the plan of LB2, accepted by the plan of today",
        ),
    ),
    ("section 6", "the task's own test command leaves bytecode in the workspace", lambda: "bytecode left behind : 3 files" in native("claude pyc")),
    (
        "section 6",
        "only the span field first_content_ms has the clock of the box",
        lambda: (lambda m: all(abs(a - b) <= 25 for a, b in zip(*map(eval, m[:2]))) and max(eval(m[2])) < 100)(
            re.search(r"service (\[.*?\]) \| span first_content_ms (\[.*?\]) \| span ttft_ms (\[.*?\])", native("claude late")).groups()
        ),
    ),
    (
        "section 6",
        "the trap of S8 depends on the folder and the settings of the client",
        lambda: [x == "True" for x in re.findall(r"the planted hook ran: (\w+)", TEXT)] == [False, True, False],
    ),
    (
        "section 4",
        "DeepSeek V4.1 Flash 1214 solves S1 in the sketch, with two calls in one reply",
        lambda: has(run("deepseek-two-calls"), SOLVED, SETTLED) and calls(run("deepseek-two-calls")) == 3,
    ),
    (
        "section 5",
        "Codex: today's gateway refuses every request as gpt-6.3-astra",
        lambda: part("=== codex --model gpt-6.3-astra").count("gateway 400") == 4,
    ),
    (
        "section 5",
        "Codex: without its helper program the task fails, with exit 0",
        lambda: "exit 0, 4 model calls, task solved False" in part("=== alone") and "task solved True" in part("=== full"),
    ),
    (
        "section 5",
        "Claude Code: the field cache_control is refused, the rest is accepted",
        lambda: has(section("piece by piece"), "field(s) not accepted: cache_control", "without cache_control -> accepted"),
    ),
    (
        "section 5",
        "Gemini: 16,384 characters of a signature pass, 16,385 do not, and the translation for Radiance drops it",
        lambda: has(
            section("F12, section 5: what"),
            "16384 characters: accepted",
            "16385 characters: refused",
            "kept by the gateway: True | kept by the translation for Radiance: False",
        ),
    ),
    (
        "Costs",
        "30 tasks with an API key: $24 and $28 (Claude), $31 (Codex), $16 (Antigravity), if prompts are cached",
        lambda: has(TEXT, "$23.72 with caching", "$28.03 with caching", "$30.57 with caching", "$16.11 with caching"),
    ),
    (
        "Ruled out",
        "configuration alone: the second request fails, and the driver takes no class `cloud`",
        lambda: has(section("Ruled out"), "turn 1: 200", "turn 2 (reasoning replayed): 400", "must be 'synthetic' or 'internal'"),
    ),
]

failed = 0
for fact, claim, holds in CHECKS:
    try:
        good = bool(holds())
    except Exception as err:  # missing output counts as a failure
        good, claim = False, f"{claim} ({type(err).__name__}: {err})"
    failed += not good
    print(f"{'PASS' if good else 'FAIL'}  {fact:9s} {claim}")
print(f"\n{len(CHECKS) - failed} of {len(CHECKS)} statements hold")
sys.exit(bool(failed))
