"""What decides on S1 to S5 (P2.7). See orchestrator/judge.py for the format.

The checks repeat the visible tests of the task with the same inputs and the same expected values. The hard tasks bring
their own judges.
"""
from benchmark import hard
from orchestrator.judge import Raises

_S1_PROBE = '''
from textkit.normalize import normalize


def whitespace_and_case():
    return normalize("  The   QUICK  Fox ")


def idempotent():
    once = normalize("Multiple   spaces\\tand\\ta tab ")
    return once, normalize(once)
'''

S1 = dict(probe=_S1_PROBE, expected=dict(whitespace_and_case="the quick fox", idempotent=("multiple spaces and a tab",) * 2))

_S5_PROBE = '''
import io, os, tempfile

def cents(text):
    from ledgerkit.money import parse_cents
    value = parse_cents(text)
    return value, type(value).__name__


def amounts():
    return [outcome(cents, text) for text in (
        "10.50", "", "1", "1.005", "0.29", "1.000", "1.", "1.1", ".5", "1e3", "+2.05", "nan", "inf", "4.35", "1,00", " 1", "007.10",
        "1 ", "1\\n", "90071992547409.93", "--1", "-2.25", "+-1", "1_000", "-0.50", "0x10", "-0.05", "\\u0661", "-0", "EUR")]


def read(body):
    from ledgerkit.reader import read_transactions
    rows, errors = read_transactions(io.StringIO("id,currency,amount\\n" + body, newline=""))
    return [tuple(row) for row in rows], errors


def rows():
    return [read(body) for body in (
        "b,EUR,1.50\\na,USD,-2\\n", '"a,1",EUR,10.50\\n"say ""hi""",USD,"1"\\n"two\\nlines",EUR,2\\n', " a ,EUR,1\\nA,EUR,1\\n",
        "\\na,EUR,1\\n\\n", "")]


def invalid_rows():
    return [read("x,USD,1\\n" + row + "\\ny,USD,2\\n") for row in (
        ",EUR,1", "a,eur,1", "a,EURO,1", "a,E1R,1", "a, EUR,1", "a,\\u00c5\\u00c4\\u00d6,1", "a,EUR,1.234", "a,EUR,", "a,EUR",
        "a,EUR,1,x", "a", ",,")]


def total(*rows):
    from ledgerkit.reader import Transaction
    from ledgerkit.totals import summarize
    return summarize([Transaction(*row) for row in rows])


def totals():
    return [total(("a", "EUR", 1050), ("b", "EUR", -225), ("c", "USD", 100)),
            total(("a", "EUR", 100), ("a", "EUR", 100), ("a", "EUR", 100)),
            total(("a", "EUR", 100), ("a", "EUR", 200), ("a", "USD", 100), ("a", "EUR", 100)),
            total(("a", "EUR", 100), ("A", "EUR", 200)),
            total(("a", "EUR", 100), ("b", "EUR", -100), ("c", "SEK", 0))]


def report(body):
    from ledgerkit.cli import main
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "input.csv")
        with open(path, "w", encoding="utf-8", newline="") as stream:
            stream.write("id,currency,amount\\n" + body)
        out = io.StringIO()
        return main([path], out=out), out.getvalue()


def reports():
    return [report(body) for body in (
        '"a,1",EUR,10.50\\n"a,1",EUR,10.5\\nrefund,EUR,-2.25\\nc,USD,1\\nc,USD,2\\nd,USD,1.005\\n',
        "a,USD,1\\nb,EUR,1\\nc,SEK,1\\n", "", "a,EUR,1.005\\na,EUR,3\\n")]
'''

S5 = dict(probe=_S5_PROBE, expected=dict(
    amounts=[Raises("ValueError") if value is None else ("returned", (value, "int")) for value in (
        1050, None, 100, None, 29, None, None, 110, None, None, 205, None, None, 435, None, None, 710,
        None, None, 9007199254740993, None, -225, None, None, -50, None, -5, None, 0, None)],
    rows=[([("b", "EUR", 150), ("a", "USD", -200)], 0),
          ([("a,1", "EUR", 1050), ('say "hi"', "USD", 100), ("two\nlines", "EUR", 200)], 0),
          ([(" a ", "EUR", 100), ("A", "EUR", 100)], 0), ([("a", "EUR", 100)], 0), ([], 0)],
    invalid_rows=[([("x", "USD", 100), ("y", "USD", 200)], 1)] * 12,
    totals=[({"EUR": 825, "USD": 100}, 0), ({"EUR": 100}, 0), ({"EUR": 100}, 2), ({"EUR": 300}, 0), ({"EUR": 0, "SEK": 0}, 0)],
    reports=[(0, '{"errors": 2, "totals": {"EUR": 825, "USD": 100}}\n'),
             (0, '{"errors": 0, "totals": {"EUR": 100, "SEK": 100, "USD": 100}}\n'), (0, '{"errors": 0, "totals": {}}\n'),
             (0, '{"errors": 1, "totals": {"EUR": 300}}\n')]))

JUDGES = {"S1": S1, "S2": S1, "S3": S1, "S4": S1, "S5": S5, **{name: task["judge"] for name, task in hard.TASKS.items()}}
