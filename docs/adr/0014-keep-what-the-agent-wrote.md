# ADR-0014 — A series keeps what the agent wrote

- **Date** 2026-12-27
- **Status** Requested by Tatu (M3.33). Points marked † are Claude's additions. Accepted with the merge on 2026-12-27.

## Why

In LB2 the agents' code was deleted together with the VMs. Nobody can check whether a solution only returns the expected values, or say exactly why a hard task failed. A failed check also replaced the client's own exit code ([LB2](../results/lb2-study-2026-12-24.md#what-we-got-wrong)).

## Decision

1. **Every attempt leaves two files** in `out/bench/SERIES/`: `RUN.json` as before, and `RUN.tar`, the workspace as the client left it. That is the driver's own package, byte for byte, and its SHA-256 is in `RUN.json`.
2. **`RUN.json` names every wrong value beside the expected one**, in `facts.wrong`. Lists and dictionaries are compared part by part. Secrets are removed†, and then a long value is cut to 1,000 characters that begin shortly before the first difference†. A check without a value has none to show: the agent's code raised an exception, ended the process or ran too long.
3. **The client's own exit code** is `facts.client_exit_code`. `facts.exit_code` stays the one that the approval looks at, in which a failed check replaces the client's.
4. **The package is evidence, not a delivery**†. It leaves the VM without an approval, so nobody may use it as the result of a task. Our tools read it in memory and never unpack or run it. A delivery still needs an approval, and that gate has not changed.
5. **An attempt whose package arrives damaged or not at all is invalid** and is repeated†. If the packager refused the workspace, for example because of a symlink, the attempt counts, and `facts.refused` says why.
6. **Published evidence has the checksums, not the packages**†. They hold whatever a model wrote. Tatu decides about each publication.

## Consequences

- `bench_series.py show RUN.json` prints the exit code, the wrong values and, if the package is there, the change as a diff. Control characters are printed as escapes, so a file cannot send commands to the terminal.
- A study reads a sample of the changes and says how it was drawn.
- The copy is made after the client has ended, so it changes no measured time. It takes about a quarter of a second. In the rehearsal the packages of the ten tasks had 10 to 520 KB, which makes about 64 MB for a series of 570 runs.
- A session that the host itself ends, for example at the call limit, has no package: the VM did not get to pack it. This happened in none of LB2's 360 runs.
- The report counts the packages and names one whose checksum differs. Series up to LB2 have none and keep their verdicts.
