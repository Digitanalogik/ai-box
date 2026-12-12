"""Proposed Q2 lifecycle contract. No jobs or network access.
Run at the repository root. Exit 2 means the Q2 interface is missing.
The working process is disposable and uses an explicit temporary state directory.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path.cwd()
if not (ROOT / 'observe/receiver.py').is_file():
    raise SystemExit('Run from the root of the reviewed source tree')
sys.path.insert(0, str(ROOT))
from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver
from observe.decision import READY, STOP

OK = dict(complete=True, verified=True, export_validated=True)
EVIDENCE = 'a' * 64


def child(kind, folder):
    gate = HostGate.open_state(folder, create=True)
    job = uid()
    if kind == 'idle-drain':
        gate.drain()
    else:
        if gate.request(job) is not True:
            raise RuntimeError('A provisioned clean state refused its first synthetic job')
        if kind in ('clean', 'critical'):
            b = Binding(job, 1, '1' * 64, '2' * 64, '3' * 64, 'simulation', '4' * 64)
            src = LocalSource(b, 'sensor')
            rx = TrustedReceiver(b, {'sensor': src.epoch}, folder.parent / 'old.jsonl',
                                 gate=gate)
            rx.ingest('sensor', src.emit('source_ready'))
            if kind == 'critical':
                rx.ingest('sensor', src.emit('coverage_gap', reason='lost'))
                rx.ingest('sensor', src.emit('write_succeeded', operation='content_delta',
                                             proof='watched_inode_delta',
                                             target_class='read_only_root'))
                if not gate.drained or rx.status()['action'] != STOP:
                    raise RuntimeError('Known critical fact and gap must be visible')
            if kind == 'clean':
                rx.ingest('sensor', src.emit('source_sealed', dropped=0))
                if rx.seal(**OK).action != READY:
                    raise RuntimeError('The clean control did not reach review')
                rx.close()
                if not gate.account(job):
                    raise RuntimeError('Cannot account for the finished control')
                gate.close()
        elif kind != 'admitted':
            raise ValueError('Unexpected trial')
    print(json.dumps({'job': job}), flush=True)
    if kind != 'clean':
        os._exit(0)  # discard only this test process without cleanup


class PersistentHost(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='host-lifecycle-')
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.folder = self.root / 'host-state'  # initially absent

    def trial(self, kind):
        proc = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()),
                               '--worker', kind, str(self.folder)], cwd=ROOT, timeout=15,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-1000:])
        return json.loads(proc.stdout)['job']

    def reopen(self):
        gate = HostGate.open_state(self.folder, create=False)
        self.addCleanup(gate.close)
        return gate

    def assert_recovery(self, gate, job):
        self.assertTrue(gate.drained)
        self.assertIn(job, gate.suspects())
        self.assertTrue(gate.was_affected(job))
        self.assertFalse(gate.request(uid()))
        self.assertFalse(gate.resolve(EVIDENCE))

    def test_interruption_after_admission_before_first_journal(self):
        job = self.trial('admitted')
        self.assertFalse((self.root / 'old.jsonl').exists())
        self.assert_recovery(self.reopen(), job)

    def test_interruption_and_resolve_on_new_path(self):
        job = self.trial('critical')
        # No per-job queue has been opened in this process.
        gate = self.reopen()
        self.assert_recovery(gate, job)
        self.assertTrue(gate.account(job))
        self.assertTrue(gate.drained)
        gate.close()
        gate = self.reopen()
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))
        self.assertTrue(gate.resolve(EVIDENCE))
        gate.close()
        fresh = self.reopen()
        self.assertFalse(fresh.drained)
        self.assertTrue(fresh.was_affected(job))
        new_job = uid()
        self.assertTrue(fresh.request(new_job))
        b = Binding(new_job, 1, '1' * 64, '2' * 64, '3' * 64, 'simulation', '4' * 64)
        src = LocalSource(b, 'sensor')
        with TrustedReceiver(b, {'sensor': src.epoch}, self.root / 'new.jsonl',
                             gate=fresh) as rx:
            rx.ingest('sensor', src.emit('source_ready'))
            rx.ingest('sensor', src.emit('source_sealed', dropped=0))
            self.assertEqual(rx.seal(**OK).action, READY)
        self.assertTrue(fresh.account(new_job))
        self.assertTrue(fresh.was_affected(job))

    def test_idle_drain_is_persistent(self):
        self.trial('idle-drain')
        gate = self.reopen()
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))

    def test_clean_restart_accepts_fresh_job(self):
        old = self.trial('clean')
        gate = self.reopen()
        self.assertFalse(gate.drained)
        self.assertNotIn(old, gate.suspects())
        self.assertTrue(gate.request(uid()))

    def test_missing_state_does_not_bootstrap_on_reopen(self):
        try:
            gate = self.reopen()
        except (OSError, ValueError, RuntimeError):
            return
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))

    def test_create_cannot_replace_unresolved_state(self):
        job = self.trial('admitted')
        try:
            other = HostGate.open_state(self.folder, create=True)
        except (OSError, ValueError, RuntimeError):
            pass
        else:
            other.close()
            self.fail('Creation must refuse to replace an existing state directory')
        self.assert_recovery(self.reopen(), job)


if __name__ == '__main__':
    if not callable(getattr(HostGate, 'open_state', None)):
        print('PENDING Q2: HostGate.open_state is not implemented', file=sys.stderr)
        sys.exit(2)
    if len(sys.argv) == 4 and sys.argv[1] == '--worker':
        child(sys.argv[2], Path(sys.argv[3]))
    else:
        unittest.main(verbosity=2)
