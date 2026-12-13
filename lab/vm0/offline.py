"""No-argument offline runner: python3 -B -m lab.vm0.offline

Prints the before/after matrix and the redacted summary of the synthetic
happy path. Exit status 0 means every row met its requirement. It starts no
process, opens no socket and writes no file. It cannot release anything.
"""
import json
import sys

from lab.vm0 import before, fixtures, lifecycle, summary


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        print("usage: python3 -B -m lab.vm0.offline", file=sys.stderr)
        return 2
    table = before.rows()
    print("# VM-0a offline matrix (synthetic, in memory)\n")
    print(before.markdown(table))
    attempt, raw = fixtures.attempt()
    print("\n## Redacted summary of the synthetic happy path\n")
    print(json.dumps(summary.summarize(lifecycle.validate(attempt, raw)), indent=1, sort_keys=True))
    failed = [r["id"] for r in table if not r["pass"]]
    print(f"\nrows {len(table)}, passed {len(table) - len(failed)}, failed {failed or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
