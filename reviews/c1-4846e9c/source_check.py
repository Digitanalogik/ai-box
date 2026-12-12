"""Offline cross-check of *source*, using an existing gVisor Git object store.
No build, fetch, runsc, host change, deployment or admission.
Usage from project root: python3 -B path/to/source_check.py /path/to/gvisor
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

COMMIT = '45c1d7d9be43d6c6f93656c5abe3b507d6073f59'
TAG = 'release-20261207.4'
HERE = Path(__file__).resolve().parent
S = 'pkg/sentry/seccheck/'
R = S + 'sinks/remote/'


def inspect_source(repo):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), '--no-replace-objects', *args])
    if git('rev-parse', 'refs/tags/' + TAG + '^{commit}').decode().strip() != COMMIT:
        raise ValueError('Different source revision')
    hashes = {}
    def read(path):
        content = git('cat-file', 'blob', COMMIT + ':' + path)
        hashes[path] = hashlib.sha256(content).hexdigest()
        return content.decode('utf-8')
    metadata = read(S + 'metadata.go')
    amd = read(S + 'metadata_amd64.go')
    table = read('pkg/sentry/syscalls/linux/linux64.go')
    remote = read(R + 'remote.go')
    checks = {
        'raw_enter_exit': ('sysno/%d' in metadata and 'name, "enter"' in metadata
                           and 'name, "exit"' in metadata and 'addRawSyscallPoint(uintptr(i))' in amd),
        'errno_exit': 'Errorno:' in read('pkg/sentry/kernel/task_syscall.go'),
        'initialization_warning': 'Warningf("unable to configure event session' in read('runsc/boot/loader.go'),
        'session_state': 'sink.Status()' in read(S + 'config.go'),
        'status_cast_from_same_counter': 'uint64(r.droppedCount.Load())' in remote,
        'header_reads_counter': 'DroppedCount: r.droppedCount.Load()' in remote,
        'header_counter_uint32': 'DroppedCount uint32' in read(R + 'wire/wire.go'),
        'return_before_counter_on_marshal_error': bool(re.search(
            r'proto\.Marshal\(msg\)\s+if err != nil \{[^}]*?\breturn\s+\}\s+hdr :=', remote)),
        'single_counter_increment_after_send': remote.count('r.droppedCount.Add(1)') == 1
            and 0 < remote.find('unix.SendmsgBuffers') < remote.find('r.droppedCount.Add(1)'),
        'list_uses_status': 'sink.Status.DroppedCount' in read('runsc/cmd/trace/list.go'),
        'prewarmer': 'GvisorSentryPrewarmer.Path()' in read('runsc/sandbox/sandbox.go'),
    }
    names = {call: int(n) for n, call in re.findall(r'addSyscallPoint\((\d+), "([^"]+)"', amd)}
    ftruncate = [int(n) for n in re.findall(r'(\d+):\s+syscalls\.Supported\("ftruncate"', table)]
    last = int(re.search(r'const lastSyscallInTable = (\d+)', amd)[1])
    context = re.findall(r'Name:\s+"(\w+)"', metadata.split('var defaultContextFields = ')[1].split('\n}')[0])
    need = json.loads(Path('sensor/gvisor/required.json').read_text())
    available = {f'syscall/{key}/{phase}' for key in names for phase in ('enter', 'exit')}
    candidate = json.loads((HERE / 'profile-proposal.json').read_text())
    available.update(f'syscall/sysno/{n}/{phase}' for n in range(last + 1)
                     for phase in ('enter', 'exit'))
    if 'Name: "container/start"' in metadata:
        available.add('container/start')
    def fields_for(key):
        if not key.startswith('syscall/') or key.startswith('syscall/sysno/'):
            return set()
        call = key.split('/')[1]
        entry = re.search(r'addSyscallPoint\(\d+, "' + re.escape(call) + r'", (.*?)\)', amd, re.S)
        return set(re.findall(r'Name:\s+"(\w+)"', entry[1])) if entry else set()
    proposed = candidate['points']
    return {
        'commit': COMMIT, 'tag': TAG, 'source_sha256': hashes, 'text_checks': checks,
        'shipped_points_missing': sorted(set(need['points']) - available),
        'shipped_context_missing': sorted(set(need['context']) - set(context)),
        'syscall_table_ftruncate_numbers': ftruncate,
        'amd64_named': {k: names.get(k) for k in ('openat', 'write', 'close', 'ftruncate')},
        'proposal_context_missing': sorted(set(candidate['context']) - set(context)),
        'proposal_points_missing': sorted(set(proposed) - available),
        'proposal_optional_missing': {k: sorted(set(v) - fields_for(k))
                                      for k, v in proposed.items() if set(v) - fields_for(k)},
        'runtime_verified': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repository', type=Path)
    result = inspect_source(parser.parse_args().repository)
    print(json.dumps(result, indent=2, sort_keys=True))
    ok = (all(result['text_checks'].values())
          and result['shipped_points_missing'] == ['syscall/ftruncate/enter', 'syscall/ftruncate/exit']
          and result['syscall_table_ftruncate_numbers'] == [77, 46]
          and not any(result[k] for k in ('shipped_context_missing', 'proposal_context_missing',
                                         'proposal_points_missing', 'proposal_optional_missing')))
    raise SystemExit(0 if ok else 1)
