"""Observations only, no runtime or acceptance claim. Use from the repository root."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from receiver_review_4846e9c import (source, HostGate, TrustedReceiver, DELTA,
                                    DurableQueue)
from dataclasses import replace
from jsonschema.exceptions import ValidationError
from observe.events import LocalSource


def diagnostic(folder):
    result = {}
    src, gate = source(), HostGate()
    if not gate.request(src.binding.run_id):
        raise RuntimeError('expected first admission to fresh simulation')
    path = folder / 'transient.jsonl'
    with TrustedReceiver(src.binding, {'sensor': src.epoch}, path, gate=gate,
                         fail_appends=1) as rx:
        e = src.emit('source_ready')
        rx.ingest('sensor', e)
        rx.ingest('sensor', dict(e))
        result['retry_after_failed_append'] = {
            'accepted': rx.accepted, 'committed': rx.queue.committed,
            'replayed': len(rx.queue.replay()), 'gate_drained': gate.drained}
    src = source()
    path = folder / 'order.jsonl'
    with TrustedReceiver(src.binding, {'sensor': src.epoch}, path) as rx:
        rx.ingest('sensor', src.emit('source_ready'))
        seen = []
        import os
        real = os.fsync

        def inspect_sync(fd):
            seen.append(rx.status()['action'])
            return real(fd)

        with patch('observe.queue.os.fsync', inspect_sync):
            rx.ingest('sensor', src.emit('write_succeeded', **DELTA))
        result['decision_order'] = {'during_fsync': seen, 'after_ingest': rx.status()['action']}
    path = folder / 'corrupt.jsonl'
    with DurableQueue(path) as q:
        for i in range(1, 6):
            q.append({'n': i, 'pad': 'x' * 40})
    path.write_bytes(path.read_bytes().replace(b'"n":2', b'"n":2,', 1))
    size = path.stat().st_size
    with DurableQueue(path):
        result['p2_active_path'] = {'before_bytes': size, 'after_bytes': path.stat().st_size}
    # A standalone lab has no Kubernetes pod. Check the real schema.
    try:
        LocalSource(replace(source().binding, runtime='gvisor'), 'sensor').emit('source_ready')
    except ValidationError:
        result['gvisor_without_pod_uid'] = 'schema_rejected'
    else:
        result['gvisor_without_pod_uid'] = 'schema_accepted'
    return result


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='sandbox-notes-') as tmp:
        print(json.dumps(diagnostic(Path(tmp)), indent=2))
