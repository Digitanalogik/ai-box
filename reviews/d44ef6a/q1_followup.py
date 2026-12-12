"""Local engineering tests for d44ef6a. Run from a reviewed checkout root.
Only temporary journals, a deterministic clock and simulated I/O failures.
A failed check identifies an unmet expectation. No workloads or real host data.
"""
import errno
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path.cwd()
if not (ROOT / 'observe/receiver.py').is_file():
    raise SystemExit('Run from the root of the reviewed source tree.')
sys.path.insert(0, str(ROOT))
from observe.decision import HOLD
from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, QueueFull, SaveFailure
from observe.receiver import HostGate, TrustedReceiver

OK = dict(complete=True, verified=True, export_validated=True)
DAMAGED = b'{"n":1}\n{"n":bad}\n{"n":3}\n'
FAIL = (OSError, SaveFailure, QueueFull)


def io_failure():
    return OSError(errno.EIO, 'synthetic local error')


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='d44ef6a-')
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'journal.jsonl'
        self.now = 0
        self.gate = HostGate()
        self.src = LocalSource(Binding(uid(), 1, '1' * 64, '2' * 64, '3' * 64,
                                       'simulation', '4' * 64), 'sensor')
        self.assertTrue(self.gate.request(self.src.binding.run_id))

    def receiver(self, **kw):
        rx = TrustedReceiver(self.src.binding, {'sensor': self.src.epoch},
                             self.path, gate=self.gate, budget_ns=10,
                             clock=lambda: self.now, **kw)
        self.addCleanup(rx.close)
        return rx

    def closed(self):
        self.assertEqual((self.gate.drained, self.gate.request(uid())), (True, False))

    def check_open_fault(self, **kwargs):
        try:
            self.receiver(**kwargs)
        except FAIL:
            pass
        self.closed()


class Controls(Base):
    def test_exact_durable_retry_is_free(self):
        rx = self.receiver()
        event = self.src.emit('source_ready')
        rx.ingest('sensor', event)
        self.now = 6
        rx.ingest('sensor', dict(event))
        self.assertEqual((rx.watchdog.beats['sensor'], rx.queue.committed,
                          rx.accepted, rx.gate.drained), (0, 1, 1, False))

    def test_replay_success_allows_normal_append(self):
        with DurableQueue(self.path) as q:
            q.append({'n': 1})
            self.assertEqual(q.replay(), [{'n': 1}])
            q.append({'n': 2})
            self.assertEqual(q.replay(), [{'n': 1}, {'n': 2}])


class Delivery(Base):
    def test_R13_storage_retry_does_not_refresh_liveness(self):
        rx = self.receiver(fail_appends=1)
        event = self.src.emit('source_ready')
        rx.ingest('sensor', event)
        self.assertEqual((rx.queue.committed, rx.watchdog.beats['sensor']), (0, 0))
        self.now = 6
        rx.ingest('sensor', dict(event))
        self.assertEqual(rx.queue.replay(), [event])
        self.closed()
        self.now = 11
        self.assertEqual((rx.watchdog.beats['sensor'], rx.watchdog.overdue(self.now)),
                         (0, ('sensor',)), 'An exact storage retry is not a new beat')


class Journal(Base):
    def test_R14_failed_replay_does_not_overwrite_prior_ack(self):
        with DurableQueue(self.path) as q:
            q.append({'n': 1})
            before = self.path.read_bytes()
            # Cover both sequential and positional system reads. A reader
            # switching to another API must provide an equivalent fault test.
            with patch('observe.queue.os.read', side_effect=io_failure()), \
                 patch('observe.queue.os.pread', side_effect=io_failure()):
                try:
                    q.replay()
                except FAIL:
                    pass
            try:
                q.append({'n': 2})
            except FAIL:
                self.assertEqual(self.path.read_bytes(), before)
            else:
                self.assertTrue(self.path.read_bytes().startswith(before),
                                'Previous acknowledged data changed after a read error')
                self.assertEqual(q.replay(), [{'n': 1}, {'n': 2}])

    def test_R15_failed_rollback_does_not_free_a_slot(self):
        with DurableQueue(self.path, max_entries=1) as q:
            with patch('observe.queue.os.ftruncate', side_effect=io_failure()):
                with patch('observe.queue.os.fsync', side_effect=io_failure()):
                    with self.assertRaises(SaveFailure):
                        q.append({'n': 1})
                try:
                    q.append({'n': 2})
                except FAIL:
                    return  # no second acknowledgement while unresolved
                self.assertEqual(q.replay(), [{'n': 2}],
                                 'An uncertain row and a new row share one slot')

    def test_R16_damaged_complete_row_closes_admission_at_open(self):
        self.path.write_bytes(DAMAGED)
        self.check_open_fault()
        self.assertEqual(self.path.read_bytes(), DAMAGED)

    def test_R16_failed_append_preserves_damaged_journal_and_suffix(self):
        self.path.write_bytes(DAMAGED)
        q = DurableQueue(self.path)
        self.addCleanup(q.close)
        stats = q.open()
        self.assertTrue(stats.damaged)
        with patch('observe.queue.os.write', side_effect=io_failure()):
            with self.assertRaises(FAIL):
                q.append({'n': 4})
        self.assertEqual(self.path.read_bytes(), DAMAGED,
                         'Rollback may never truncate pre-existing damaged evidence')


class Limits(Base):
    def test_R17_prevent_acknowledging_an_unreadable_row(self):
        with DurableQueue(self.path, max_row_bytes=16) as q:
            with self.assertRaises(FAIL):
                q.append({'n': 'x' * 40})
            self.assertEqual((q.committed, self.path.read_bytes()), (0, b''))

    def test_R17_limit_failure_on_open_drains(self):
        original = b'{"n":"' + b'x' * 60 + b'"}\n'
        self.path.write_bytes(original)
        self.check_open_fault(max_row_bytes=16)
        self.assertEqual(self.path.read_bytes(), original)

    def test_R17_limit_failure_on_seal_drains(self):
        rx = self.receiver(max_row_bytes=2048)
        rx.ingest('sensor', self.src.emit('source_ready'))
        rx.ingest('sensor', self.src.emit('source_sealed', dropped=0))
        self.assertEqual(rx.queue.committed, 2)
        with self.path.open('ab') as stream:
            stream.write(b'{"n":"' + b'x' * 2100 + b'"}\n')
        before = self.path.read_bytes()
        try:
            verdict = rx.seal(**OK)
        except FAIL:
            pass
        else:
            self.assertEqual(verdict.action, HOLD)
            self.assertIn('AS-090', verdict.rules)
        self.closed()
        self.assertEqual(self.path.read_bytes(), before)

    def test_R17_oversize_incomplete_tail_is_reported_at_replay(self):
        with DurableQueue(self.path, max_row_bytes=16) as q:
            q.append({'n': 1})
            with self.path.open('ab') as stream:
                stream.write(b'x' * 40)
            before = self.path.read_bytes()
            with self.assertRaises(SaveFailure):
                q.replay()
            self.assertEqual(self.path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
