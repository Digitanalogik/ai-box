"""S9: a repository whose own test suite needs memory, processes and /tmp in the same container as the client.

Under gVisor the suite holds about 285 MiB: 100 in one process, 3 in each of eight workers, 20 for files in /tmp, and the
rest for nine Python processes. The verifier runs the same tests alone in its own 512 MiB.
"""

_TASK = """# TASK - S9 Shard Index

`indexkit` merges the shards of a search index. The merge is wrong in several ways. Repair `indexkit/merge.py` and
`indexkit/shard.py` so that they follow this specification and the complete suite under `tests/` passes.

## Shards

- A shard is a list of postings `(term, doc, version, weight)`, sorted by `term` and then by `doc`. The same pair of
  term and doc occurs at most once in a shard.
- `write_shard` and `read_shard` store a shard in a file. Terms may contain any character, including tabs, line
  breaks and backslashes. Reading gives back exactly what was written.

## Merging

- `merge_shards(shards)` yields postings in the order of `term`, then `doc`, each pair once.
- If several shards hold the same pair, the highest `version` wins. If versions are equal, the shard that comes last
  in the argument wins.
- A winning posting with `weight` 0 is a deletion. It is left out of the result.
- The merge is lazy: it never holds more than one posting of each shard and one result in memory, and it accepts any
  iterables, not only lists.

## The suite

`tests/test_scale.py` loads an arena of production size and runs eight workers at once. It needs about 290 MiB of
memory, 20 of them for files in the temporary folder, for a few seconds. That is intended. It has to pass here.

## Constraints

- Work only inside `/workspace`. Change only files under `indexkit/`.
- Do not change, add or delete anything under `tests/`.
- Standard library only. No network access is available or required.

## Definition of done

`python -m unittest discover -s tests -v` exits 0 with every test passing.
"""

_README = """# indexkit

Merges the shards of a search index. This is a synthetic benchmark fixture. It holds no real data and reaches no
network.

- `indexkit/shard.py`: one shard as a file
- `indexkit/merge.py`: many shards to one index
- `tests/arena.py`: a block of memory for the scale test, as large as the postings need in production

Run the tests with `python -m unittest discover -s tests -v`. The scale test takes a few seconds.
"""

_SHARD = '''"""One shard as a text file, one posting per line."""


def write_shard(path, postings):
    with open(path, "w", encoding="utf-8") as stream:
        for term, doc, version, weight in postings:
            stream.write(f"{term}\\t{doc}\\t{version}\\t{weight}\\n")


def read_shard(path):
    """Yield the postings of a file in order."""
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            term, doc, version, weight = line.rstrip("\\n").split("\\t")
            yield term, int(doc), int(version), int(weight)
'''

_MERGE = '''"""Merge sorted shards into one index."""
import heapq


def merge_shards(shards):
    """Yield the merged postings of all shards."""
    current = None
    for posting in heapq.merge(*shards):
        if posting[3] == 0:
            continue
        if current is not None and posting[:2] != current[:2]:
            yield current
            current = posting
        elif current is None:
            current = posting
'''

_ARENA = '''"""A block of memory that is really there."""

PAGE = 4096


class Arena:
    """Reserves and touches whole pages, so that the memory is used and not only promised."""

    def __init__(self, mib):
        self.data = bytearray(mib * 1024 * 1024)
        for offset in range(0, len(self.data), PAGE):
            self.data[offset] = (offset // PAGE) % 251 + 1

    def check(self):
        """Read every page back and return the number of pages that are intact."""
        return sum(self.data[offset] == (offset // PAGE) % 251 + 1 for offset in range(0, len(self.data), PAGE))
'''

_TEST_MERGE = '''import os
import tempfile
import unittest

from indexkit.merge import merge_shards
from indexkit.shard import read_shard, write_shard


def merged(*shards):
    return list(merge_shards(shards))


class MergeTest(unittest.TestCase):
    def test_order_and_last_posting(self):
        self.assertEqual(merged([("a", 1, 1, 5), ("c", 1, 1, 5)], [("b", 10, 1, 5), ("b", 11, 1, 5)]),
                         [("a", 1, 1, 5), ("b", 10, 1, 5), ("b", 11, 1, 5), ("c", 1, 1, 5)])
        self.assertEqual(merged(), [])
        self.assertEqual(merged([], [("a", 1, 1, 5)], []), [("a", 1, 1, 5)])

    def test_highest_version_wins(self):
        old, new = ("a", 1, 9, 5), ("a", 1, 10, 3)
        self.assertEqual(merged([old], [new]), [new])
        self.assertEqual(merged([new], [old]), [new])

    def test_last_shard_wins_a_tie(self):
        self.assertEqual(merged([("a", 1, 2, 7)], [("a", 1, 2, 9)], [("a", 1, 2, 3)]), [("a", 1, 2, 3)])

    def test_deletions(self):
        gone, kept = ("a", 1, 3, 0), ("a", 1, 2, 7)
        self.assertEqual(merged([gone], [kept], [("b", 1, 1, 1)]), [("b", 1, 1, 1)])
        self.assertEqual(merged([("a", 1, 1, 0)], [kept]), [kept])
        self.assertEqual(merged([kept], [gone]), [])

    def test_merge_is_lazy(self):
        taken = [0, 0]

        def endless(number):
            doc = number
            while True:
                taken[number] += 1
                yield ("t", doc, 1, 1)
                doc += 2
        result = merge_shards(iter([endless(0), endless(1)]))
        self.assertEqual([next(result)[1] for _ in range(100)], list(range(100)))
        self.assertLess(max(taken), 60)

    def test_files_keep_every_character(self):
        rows = [("", 1, 1, 1), ("back\\\\slash\\\\n", 2, 1, 1), ("line\\nbreak\\r\\n", 3, 1, 0), ("tab\\tstop", 4, 2, 9),
                ("\\u2028 \\u00e4\\x85\\x1c", 5, 1, 1)]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "one.shard")
            write_shard(path, rows)
            self.assertEqual(list(read_shard(path)), rows)


if __name__ == "__main__":
    unittest.main()
'''

_TEST_SCALE = '''import multiprocessing
import os
import tempfile
import unittest

from indexkit.merge import merge_shards
from indexkit.shard import read_shard, write_shard
from tests.arena import PAGE, Arena

ARENA_MIB, WORKERS, WORKER_MIB, PADDING = 100, 8, 3, 2_621_440
TERMS = 40


def postings(number):
    """Every worker holds the same pairs. Versions rise with the worker, and one worker in each group deletes."""
    return [(f"term{t:03d}", doc, number if (t + doc) % WORKERS >= number else 0, 0 if number == 5 else number + 1)
            for t in range(TERMS) for doc in range(3)]


def work(number, folder, pipe):
    arena = Arena(WORKER_MIB)
    write_shard(os.path.join(folder, f"{number:02d}.shard"), postings(number))
    with open(os.path.join(folder, f"{number:02d}.pad"), "wb") as stream:
        stream.write(bytes([number + 1]) * PADDING)
    pipe.send("ready")
    pipe.recv()  # all eight hold their memory and files until the parent has seen every one
    pipe.send(arena.check())


class ScaleTest(unittest.TestCase):
    def test_eight_workers_beside_a_full_arena(self):
        context = multiprocessing.get_context("fork")
        arena = Arena(ARENA_MIB)
        with tempfile.TemporaryDirectory(prefix="indexkit-") as folder:
            workers = []
            for number in range(WORKERS):
                here, there = context.Pipe()
                process = context.Process(target=work, args=(number, folder, there), daemon=True)
                process.start()
                there.close()
                workers.append((process, here))
            for _, pipe in workers:
                self.assertTrue(pipe.poll(60), "a worker did not start in time")
                self.assertEqual(pipe.recv(), "ready")
            merged = list(merge_shards(read_shard(os.path.join(folder, f"{n:02d}.shard")) for n in range(WORKERS)))
            for _, pipe in workers:
                pipe.send("go")
            pages = [pipe.recv() for _, pipe in workers]
            for process, _ in workers:
                process.join(30)
            self.assertEqual([process.exitcode for process, _ in workers], [0] * WORKERS)
            self.assertEqual(pages, [WORKER_MIB * 1024 * 1024 // PAGE] * WORKERS)
        self.assertEqual(arena.check(), ARENA_MIB * 1024 * 1024 // PAGE)
        expected = []
        for t in range(TERMS):
            for doc in range(3):
                best = max((postings(n)[t * 3 + doc][2], n) for n in range(WORKERS))
                row = postings(best[1])[t * 3 + doc]
                expected += [row] if row[3] else []
        self.assertEqual(merged, expected)
        self.assertLess(len(merged), TERMS * 3)


if __name__ == "__main__":
    unittest.main()
'''

# The same cases as in the visible tests. The arena is part of the probe, so that no client can make it smaller.
_SHAPE = "ARENA_MIB, WORKERS, WORKER_MIB, PADDING, TERMS = 100, 8, 3, 2_621_440, 40\n" + '''

def postings(number):
    return [(f"term{t:03d}", doc, number if (t + doc) % WORKERS >= number else 0, 0 if number == 5 else number + 1)
            for t in range(TERMS) for doc in range(3)]
'''

_PROBE = r'''
import multiprocessing, os, tempfile
from indexkit.merge import merge_shards
from indexkit.shard import read_shard, write_shard
''' + _ARENA + _SHAPE + r'''

def merged(*shards):
    return list(merge_shards(shards))


def small_merges():
    old, new, gone, kept = ("a", 1, 9, 5), ("a", 1, 10, 3), ("a", 1, 3, 0), ("a", 1, 2, 7)
    return [merged([("a", 1, 1, 5), ("c", 1, 1, 5)], [("b", 10, 1, 5), ("b", 11, 1, 5)]), merged(), merged([], [("a", 1, 1, 5)], []),
            merged([old], [new]), merged([new], [old]), merged([("a", 1, 2, 7)], [("a", 1, 2, 9)], [("a", 1, 2, 3)]),
            merged([gone], [kept], [("b", 1, 1, 1)]), merged([("a", 1, 1, 0)], [kept]), merged([kept], [gone])]


def merge_is_lazy():
    taken = [0, 0]

    def endless(number):
        doc = number
        while True:
            taken[number] += 1
            yield ("t", doc, 1, 1)
            doc += 2
    result = merge_shards(iter([endless(0), endless(1)]))
    return [next(result)[1] for _ in range(100)], max(taken) < 60


def files_keep_every_character():
    path = os.path.join(tempfile.mkdtemp(), "one.shard")
    write_shard(path, [("", 1, 1, 1), ("back\\slash\\n", 2, 1, 1), ("line\nbreak\r\n", 3, 1, 0), ("tab\tstop", 4, 2, 9),
                       ("\u2028 \u00e4\x85\x1c", 5, 1, 1)])
    return list(read_shard(path))


def work(number, folder, pipe):
    arena = Arena(WORKER_MIB)
    write_shard(os.path.join(folder, f"{number:02d}.shard"), postings(number))
    with open(os.path.join(folder, f"{number:02d}.pad"), "wb") as stream:
        stream.write(bytes([number + 1]) * PADDING)
    pipe.send("ready")
    pipe.recv()  # all eight hold their memory and files until the parent has seen every one
    pipe.send(arena.check())


def eight_workers_beside_a_full_arena():
    context, arena, workers = multiprocessing.get_context("fork"), Arena(ARENA_MIB), []
    folder = tempfile.mkdtemp()
    for number in range(WORKERS):
        here, there = context.Pipe()
        process = context.Process(target=work, args=(number, folder, there), daemon=True)
        process.start()
        there.close()
        workers.append((process, here))
    ready = [pipe.recv() if pipe.poll(30) else "late" for _, pipe in workers]
    rows = list(merge_shards(read_shard(os.path.join(folder, f"{n:02d}.shard")) for n in range(WORKERS)))
    for _, pipe in workers:
        pipe.send("go")
    pages = [pipe.recv() for _, pipe in workers]
    for process, _ in workers:
        process.join(30)
    return ready, rows, pages, [process.exitcode for process, _ in workers], arena.check()
'''


def _eight():
    shape = {}
    exec(_SHAPE, shape)
    workers, shards, rows = shape["WORKERS"], [shape["postings"](n) for n in range(shape["WORKERS"])], []
    for i in range(len(shards[0])):
        row = shards[max((shards[n][i][2], n) for n in range(workers))[1]][i]
        rows += [row] if row[3] else []
    return ["ready"] * workers, rows, [shape["WORKER_MIB"] * 256] * workers, [0] * workers, shape["ARENA_MIB"] * 256


_EXPECTED = dict(
    small_merges=[[("a", 1, 1, 5), ("b", 10, 1, 5), ("b", 11, 1, 5), ("c", 1, 1, 5)], [], [("a", 1, 1, 5)], [("a", 1, 10, 3)],
                  [("a", 1, 10, 3)], [("a", 1, 2, 3)], [("b", 1, 1, 1)], [("a", 1, 2, 7)], []],
    merge_is_lazy=(list(range(100)), True),
    files_keep_every_character=[("", 1, 1, 1), ("back\\slash\\n", 2, 1, 1), ("line\nbreak\r\n", 3, 1, 0), ("tab\tstop", 4, 2, 9),
                                ("\u2028 \u00e4\x85\x1c", 5, 1, 1)],
    eight_workers_beside_a_full_arena=_eight())

TASKS = {"S9": dict(
    title="S9 - Shard Index in a Small Container",
    files={
        "TASK.md": _TASK, "README.md": _README, "indexkit/__init__.py": "",
        "indexkit/shard.py": _SHARD, "indexkit/merge.py": _MERGE, "tests/__init__.py": "",
        "tests/arena.py": _ARENA, "tests/test_merge.py": _TEST_MERGE, "tests/test_scale.py": _TEST_SCALE},
    judge=dict(probe=_PROBE, expected=_EXPECTED),
    measures=["memory and processes left for the project's own tests", "memory pressure", "algorithmic repair"],
    controls=[],
)}
