"""Shared by the hard tasks. All text is made from a seeded generator, so two builds are identical."""
import textwrap

# A file of the verifier's suites. It prints one line with the names of the checks that passed. The verifier keeps the
# first 1,024 characters of the output, standard output first, so the line survives the report of a failed test.
CHECKS = '''"""Records which checks passed."""
import functools

PASSED = []


def check(test):
    @functools.wraps(test)
    def run(self):
        test(self)
        if self._outcome.success:  # false after a failed subTest, which does not raise
            PASSED.append(test.__name__)
    return run


def tearDownModule():
    print("CHECKS-PASSED", *PASSED, "END", flush=True)
'''

_PARTS = ("settlement relay", "clearing worker", "escrow reader", "rebate queue", "statement printer", "intake gate",
          "archive mover", "currency desk", "dispute inbox", "payout planner", "audit feed", "limit checker")
_PEOPLE = ("operations", "the finance team", "the platform group", "support", "the auditors", "the Tampere office",
           "the night shift", "the release crew")
_THINGS = ("a shorter queue", "one more index", "a second reader", "smaller batches", "a slower start", "fixed windows",
           "an extra copy", "a plain text export", "fewer connections", "a warm spare")
_EFFECTS = ("made the morning load easier to follow", "did not change the totals", "cost more than it saved",
            "helped only on the last day of a month", "was easy to undo", "moved the problem to another place",
            "gave support a clearer answer", "removed a class of alarms", "hid a real fault for two weeks")
_SENTENCES = (
    "The {part} was measured for {n} days, and {thing} {effect}.",
    "{People} asked for {thing}, because the {part} fell behind by {n} minutes in {month}.",
    "We compared {thing} with {thing2} on the {part}. The first {effect}, the second {effect2}.",
    "Nobody could explain why the {part} needed {n} connections, so {people} drew the whole path on paper.",
    "In {month} the {part} handled {n} thousand records in an hour, which is more than it was built for.",
    "A trial with {thing} on the {part} {effect}. It ended after {n} days.",
    "{People} keep a list of open questions about the {part}. It had {n} entries at the end of {month}.",
    "The {part} and the {part2} share one disk, and {thing} {effect}.",
    "An earlier text promised {thing} for the {part}. {People} did not need it in the end.",
    "When the {part} stops, the {part2} waits for {n} seconds and then reports it to {people}.",
    "The drill in {month} showed that {people} can move the {part} in {n} minutes without {thing}.",
    "Two customers noticed the change to the {part}. For both of them it {effect}.",
)
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December")


def sentence(rng):
    part, part2 = rng.sample(_PARTS, 2)
    thing, thing2 = rng.sample(_THINGS, 2)
    effect, effect2 = rng.sample(_EFFECTS, 2)
    people = rng.choice(_PEOPLE)
    return rng.choice(_SENTENCES).format(part=part, part2=part2, thing=thing, thing2=thing2, effect=effect,
                                         effect2=effect2, people=people, People=people[0].upper() + people[1:],
                                         n=rng.randint(3, 90), month=rng.choice(_MONTHS))


def paragraph(rng, *facts, sentences=5):
    """Filler prose, wrapped to 100 characters. The given facts stand in the middle of it."""
    said = [sentence(rng) for _ in range(sentences)]
    said[sentences // 2:sentences // 2] = facts
    return textwrap.fill(" ".join(said), 100, break_long_words=False, break_on_hyphens=False)


def module(rng, name, functions=6):
    """A plausible Python module that nothing depends on."""
    parts = [f'"""Support for the {name.replace("_", " ")}. {sentence(rng)}"""\n', "LIMITS = {"]
    parts += [f'    "{rng.choice(_PARTS).replace(" ", "_")}_{i}": {rng.randint(2, 900)},' for i in range(6)] + ["}\n"]
    for i in range(functions):
        what = rng.choice(("collect", "check", "split", "count", "label", "queue"))
        limit, step = rng.randint(5, 400), rng.randint(2, 9)
        parts.append(textwrap.indent(paragraph(rng, sentences=2), "# "))
        parts.append(f'''def {what}_{name}_{i}(records, limit={limit}):
    """Return up to `limit` records of the {name.replace("_", " ")}, in groups of {step}."""
    groups, current = [], []
    for record in records:
        if len(groups) * {step} >= limit:
            break
        current.append(record)
        if len(current) == {step}:
            groups.append(tuple(current))
            current = []
    if current:
        groups.append(tuple(current))
    return groups
''')
    return "\n".join(parts)
