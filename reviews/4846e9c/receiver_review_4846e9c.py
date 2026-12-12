"""Defensive acceptance tests for the local receiver. Run in the source root.
    python3 -B /path/to/receiver_review_4846e9c.py
Temporary files and synthetic observations only. No privileges or real sandbox.
The two process tests spawn this file via the current Python interpreter.
"""
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path.cwd()
if not (ROOT / 'observe' / 'queue.py').is_file():
    raise SystemExit('Run from the root of the agent-sandbox source tree')
sys.path.insert(0, str(ROOT))
from observe.decision import HOLD, READY, STOP, Session
from observe.events import Binding, LocalSource, uid, validate
from observe.queue import DurableQueue, QueueFull, SaveFailure
from observe.receiver import HostGate, TrustedReceiver

OK = dict(complete=True, verified=True, export_validated=True)
DELTA = dict(operation='content_delta', proof='watched_inode_delta',
             target_class='read_only_root')
HANDLE = dict(operation='close_write', proof='close_write',
              target_class='read_only_root')


def source():
    return LocalSource(Binding(uid(), 1, '1' * 64, '2' * 64, '3' * 64,
                               'simulation', '4' * 64), 'sensor')


def subprocess_trial(kind, path):
    with tempfile.TemporaryFile() as err:
        proc = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()),
                               '--worker', kind, str(path)], cwd=ROOT, timeout=15,
                              stdout=subprocess.PIPE, stderr=err, text=True)
        if proc.returncode != 0:
            err.seek(0)
            raise RuntimeError(err.read().decode(errors='replace')[-1000:])
        return json.loads(proc.stdout)


def worker(kind, path):
    if kind == 'second':
        q = DurableQueue(path)
        try:
            q.open()
        except (OSError, RuntimeError) as exc:
            print(json.dumps({'opened': False, 'reason': type(exc).__name__}))
        else:
            print(json.dumps({'opened': True}))
        finally:
            q.close()
        return
    if kind != 'unfinished':
        raise ValueError('unknown worker')
    src, gate = source(), HostGate()
    if not gate.request(src.binding.run_id):
        raise AssertionError('Fresh host must accept the synthetic first job')
    rx = TrustedReceiver(src.binding, {'sensor': src.epoch}, path, gate=gate)
    rx.ingest('sensor', src.emit('source_ready'))
    rx.ingest('sensor', src.emit('coverage_gap', reason='lost'))
    rx.ingest('sensor', src.emit('write_succeeded', **DELTA))
    print(json.dumps(dict(old=src.binding.run_id, closed=gate.drained,
                          committed=rx.queue.committed, preview=rx.status()['action'])),
          flush=True)
    # This exits only this temporary worker. No close/seal, cleanup or destructors.
    os._exit(0)


class Fixture(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='sandbox-check-')
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def fresh(self, gate=None):
        src = source()
        gate = gate if gate is not None else HostGate()
        self.assertTrue(gate.request(src.binding.run_id))
        path = self.root / (src.binding.run_id + '.jsonl')
        rx = TrustedReceiver(src.binding, {'sensor': src.epoch}, path, gate=gate,
                             clock=lambda: 0)
        self.addCleanup(rx.close)
        first = src.emit('source_ready')
        rx.ingest('sensor', first)
        return rx, src, path, first

    def finish_source(self, rx, src):
        rx.ingest('sensor', src.emit('source_sealed', dropped=0))

    def held(self, rx, result, action=HOLD):
        self.assertEqual((result.action, 'AS-090' in result.rules, result.drain_host,
                          rx.gate.drained, rx.gate.request(uid())),
                         (action, True, True, True, False), result)


class Controls(Fixture):
    def test_clean_retry_and_replay(self):
        rx, src, path, first = self.fresh()
        rx.ingest('sensor', dict(first))
        self.finish_source(rx, src)
        before = path.read_bytes()
        self.assertEqual(len(rx.queue.replay()), 2)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(rx.seal(**OK).action, READY)
        self.assertFalse(rx.gate.drained)

    def test_torn_tail_without_intermediate_replay(self):
        rx, src, path, _ = self.fresh()
        self.finish_source(rx, src)
        with path.open('ab') as stream:
            stream.write(b'{"unfinished":')
        self.held(rx, rx.seal(**OK))

    def test_wrong_epoch_is_not_a_critical_fact(self):
        rx, src, path, first = self.fresh()
        bad = dict(src.emit('write_succeeded', **DELTA),
                   source_epoch=uid(), event_id=first['event_id'])
        rx.ingest('sensor', bad)
        self.finish_source(rx, src)
        verdict = rx.seal(**OK)
        self.held(rx, verdict)
        self.assertNotIn('AS-004', verdict.rules)

    def test_gap_and_critical_with_distinct_ids(self):
        rx, src, _, _ = self.fresh()
        rx.ingest('sensor', src.emit('coverage_gap', reason='lost'))
        rx.ingest('sensor', src.emit('write_succeeded', **DELTA))
        self.finish_source(rx, src)
        self.held(rx, rx.seal(**OK), STOP)


class Decisions(Fixture):
    def conflict(self, kind, args, rule):
        rx, src, path, first = self.fresh()
        original = path.read_bytes()
        critical = dict(src.emit(kind, **args), event_id=first['event_id'])
        validate(critical)
        last = src.emit('source_sealed', dropped=0)
        reference = Session(src.binding, {'sensor': src.epoch})
        for row in (first, critical, last):
            reference.ingest('sensor', row, 0)
        expected = reference.decide(**OK)
        self.assertEqual(expected.action, STOP)
        self.assertTrue({rule, 'AS-090'} <= set(expected.rules))
        rx.ingest('sensor', critical)
        rx.ingest('sensor', last)
        self.assertTrue(path.read_bytes().startswith(original))
        actual = rx.seal(**OK)
        self.assertEqual(actual, expected)
        self.held(rx, actual, STOP)

    def test_R08_same_id_bound_mutation(self):
        self.conflict('write_succeeded', DELTA, 'AS-004')

    def test_R08_same_id_bound_handle(self):
        self.conflict('write_handle_acquired', HANDLE, 'AS-005')

    def test_R09_prior_sibling_hold_survives_resolution(self):
        gate = HostGate()
        a, sa, _, _ = self.fresh(gate)
        b, sb, _, _ = self.fresh(gate)
        a.ingest('sensor', sa.emit('coverage_gap', reason='lost'))
        self.finish_source(a, sa)
        self.finish_source(b, sb)
        self.held(a, a.seal(**OK))
        self.held(b, b.seal(**OK))
        self.assertTrue(gate.account(sa.binding.run_id))
        self.assertTrue(gate.account(sb.binding.run_id))
        self.assertTrue(gate.resolve('a' * 64))
        self.assertFalse(gate.drained)
        self.assertTrue(gate.request(uid()))
        second = b.seal(**OK)
        self.assertEqual((second.action, 'AS-090' in second.rules),
                         (HOLD, True), 'Reopening admission must not clear a past gap')


class Storage(Fixture):
    def test_R10_replay_cannot_erase_an_unobserved_gap(self):
        rx, src, path, _ = self.fresh()
        self.finish_source(rx, src)
        with path.open('ab') as stream:
            stream.write(b'{"unfinished":')
        before = path.read_bytes()
        try:
            rx.queue.replay()
        except (SaveFailure, OSError, ValueError, RuntimeError):
            pass  # explicit rejection is acceptable if the evidence survives
        unchanged = path.read_bytes() == before
        verdict = rx.seal(**OK)
        self.assertEqual((unchanged, verdict.action, 'AS-090' in verdict.rules,
                          rx.gate.drained), (True, HOLD, True, True), verdict)

    def test_R11_failed_sync_does_not_create_an_extra_slot(self):
        path = self.root / 'one.jsonl'
        with DurableQueue(path, max_entries=1) as q:
            with patch('observe.queue.os.fsync', side_effect=OSError(errno.EIO, 'fixture')):
                with self.assertRaises(SaveFailure):
                    q.append({'n': 1})
            try:
                q.append({'n': 2})
            except (QueueFull, SaveFailure):
                return  # the writer is blocked or counts the uncertain record
            rows = q.replay()
            self.assertEqual(rows, [{'n': 2}], 'A safe rollback may reuse the one slot')

    def test_R12_unannounced_rotation_requires_review(self):
        rx, src, path, _ = self.fresh()
        self.finish_source(rx, src)
        path.rename(self.root / 'rotated.jsonl')
        path.write_bytes(b'')  # local maintenance model, not an authorized rotation
        try:
            verdict = rx.seal(**OK)
        except (OSError, SaveFailure):
            self.assertTrue(rx.gate.drained)
        else:
            self.held(rx, verdict)

    def test_P3_two_independent_processes(self):
        path = self.root / 'writer.jsonl'
        with DurableQueue(path) as first:
            first.append({'n': 1})
            second = subprocess_trial('second', path)
            self.assertEqual(first.replay(), [{'n': 1}])
        after = subprocess_trial('second', path)
        self.assertEqual((second['opened'], after['opened']), (False, True))


class Restart(Fixture):
    def test_P5_old_host_closed_before_new_work(self):
        path = self.root / 'restart.jsonl'
        old = subprocess_trial('unfinished', path)
        self.assertEqual((old['closed'], old['preview'], old['committed']),
                         (True, STOP, 3))
        new_gate, second = HostGate(), source()
        # This compatibility check sees the previous queue. Also require a
        # project test of persistent admission BEFORE any per-job queue opens.
        with TrustedReceiver(second.binding, {'sensor': second.epoch}, path, gate=new_gate):
            observed = (new_gate.drained, old['old'] in new_gate.suspects(),
                        new_gate.request(second.binding.run_id))
            self.assertEqual(observed, (True, True, False))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--worker':
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        unittest.main(verbosity=2)
