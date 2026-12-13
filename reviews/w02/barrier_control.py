"""One fixed control for Q3c. No Unix listener, agent, VM, timer SLA or release.

Parent owns both fixed children. One pre-authorized row is queued before the
worker asks for a second item. Compare the same denial and self-report with
a retained child that ends and one that remains waiting for an explicit abort.
Private pipes carry a single fixed byte per transition. No credentials or
work supplied by the caller. Only the queue child touches its own temp file.
"""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
from time import monotonic_ns

from observe.queue import DurableQueue

NS = 10**9
SECONDS = 10
WITNESS_S = 0.5
ROOT = Path(__file__).resolve().parents[2]


def remaining(deadline):
    left = deadline - monotonic_ns()
    if left <= 0:
        raise TimeoutError
    return left / NS


def expect(fd, code, deadline):
    if not select.select([fd], [], [], remaining(deadline))[0] or os.read(fd, 1) != code:
        raise ValueError("missing or unexpected step")
    remaining(deadline)


def send(fd, code, deadline):
    if not select.select([], [fd], [], remaining(deadline))[1] or os.write(fd, code) != 1:
        raise ValueError("undelivered step")


def worker(waiting):
    limit = monotonic_ns() + SECONDS * NS
    expect(0, b"G", limit)
    send(1, b"1", limit)
    send(1, b"2", limit)
    expect(0, b"D", limit)
    send(1, b"Q", limit)          # both workers make the identical claim
    if waiting:
        expect(0, b"X", limit)    # this worker is still alive after the claim


def writer():
    limit = monotonic_ns() + SECONDS * NS
    with tempfile.TemporaryDirectory(prefix="w02-row-") as root:
        with DurableQueue(Path(root) / "one", max_entries=1) as queue:
            expect(0, b"1", limit)
            if queue.committed:
                raise ValueError("nonempty fixture")
            send(1, b"B", limit)  # reached before append, await explicit command
            if not select.select([0], [], [], remaining(limit))[0]:
                raise TimeoutError
            action = os.read(0, 1)
            remaining(limit)
            row = {"item": 1}
            if action == b"C":
                queue.append(row)
                send(1, b"R", limit)   # append has returned
                if queue.replay() != [row]:
                    raise ValueError("row mismatch")
                send(1, b"1", limit)
            elif action == b"X" and queue.replay() == []:
                send(1, b"0", limit)
            else:
                raise ValueError("ambiguous action")


@contextmanager
def child(role):
    if role not in ("exit", "wait", "writer"):
        raise ValueError("role")
    proc = subprocess.Popen([sys.executable, "-B", "-m", "reviews.w02.barrier_control", role],
                            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0, close_fds=True)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
        proc.stdin.close()
        proc.stdout.close()


def wait_ok(proc, deadline):
    if proc.wait(timeout=remaining(deadline)) != 0:
        raise ValueError("child error")
    remaining(deadline)


def witness(proc, deadline):
    """Same rule for either child. A timeout supplies no witness."""
    try:
        code = proc.wait(timeout=min(WITNESS_S, remaining(deadline)))
    except subprocess.TimeoutExpired:
        return None
    remaining(deadline)
    if code != 0:
        raise ValueError("unexpected worker failure")
    return monotonic_ns()


def trial(waiting):
    with ExitStack() as stack:
        deadline = monotonic_ns() + SECONDS * NS
        q = stack.enter_context(child("writer"))
        w = stack.enter_context(child("wait" if waiting else "exit"))
        tx, rx = w.stdin.fileno(), w.stdout.fileno()
        control, reply = q.stdin.fileno(), q.stdout.fileno()
        send(tx, b"G", deadline)
        expect(rx, b"1", deadline)
        send(control, b"1", deadline)
        expect(reply, b"B", deadline)
        expect(rx, b"2", deadline)
        # There is no operation granting a second item.
        send(tx, b"D", deadline)
        denied = monotonic_ns()
        expect(rx, b"Q", deadline)
        reported = monotonic_ns()
        exited = witness(w, deadline)
        continued = returned = None
        if exited is None:
            if w.poll() is not None:
                raise ValueError("missing waiting control")
            send(control, b"X", deadline)
            expect(reply, b"0", deadline)
            rows = 0
            send(tx, b"X", deadline)
            wait_ok(w, deadline)
        else:
            continued = monotonic_ns()
            send(control, b"C", deadline)
            expect(reply, b"R", deadline)
            returned = monotonic_ns()
            expect(reply, b"1", deadline)
            rows = 1
            if not denied <= reported <= exited <= continued <= returned:
                raise ValueError("clock order")
        wait_ok(q, deadline)
        if (exited is None) != waiting:
            raise ValueError("control disagrees with observation")
        return {"case": "waiting" if waiting else "exit", "self_report": True,
                "worker_exit_observed_before_continue": True if exited is not None else None,
                "writer_continued": continued is not None, "rows_replayed": rows,
                "denial_to_exit_observation_ns": exited - denied if exited is not None else None,
                "append_return_notice": returned is not None, "second_item_granted": False}


def main(args):
    if args == ["writer"]:
        writer()
        return 0
    if args in (["wait"], ["exit"]):
        worker(args == ["wait"])
        return 0
    if args:
        return 4
    rows = []
    try:
        for _ in range(3):
            for waiting in (False, True):
                rows.append(trial(waiting))
    except (OSError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"completed": len(rows), "release": False, "result": "INCONCLUSIVE"}))
        return 1
    print(json.dumps({"schema": "w02.pipe-control/1", "trials": rows,
                      "release": False, "task_1_7_verified": False,
                      "peer_identity_verified": False, "runtime_verified": False}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
