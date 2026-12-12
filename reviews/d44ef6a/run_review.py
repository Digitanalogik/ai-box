"""Run from the root of the reviewed Git checkout. Does not change tracked files.
Without --q2, run the storage follow-up. Add --lab for both fixed Linux runs.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path.cwd()
HERE = Path(__file__).resolve().parent
OLD = HERE / 'prior'
if not OLD.exists():
    OLD = HERE.parent / '4846e9c'
BASES = ('d44ef6a404ed44af93de258591891dd17e89a6f3',
         '02afde7db9f56096463412a0f4b1ff4e844eacdd')


def frozen_tests(folder):
    for base in BASES:
        if subprocess.run(['git', 'merge-base', '--is-ancestor', base, 'HEAD'],
                          stderr=subprocess.DEVNULL).returncode == 0:
            break
    else:
        raise SystemExit('A reviewed d44ef6a or 02afde7 ancestor is required.')
    files = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', base,
                                     '--', 'tests']).decode().splitlines()
    if 'tests/test_q1_recovery.py' not in files:
        raise SystemExit('Original Q1 tests unavailable')
    for item in files:
        path = Path(item)
        if path.parent != Path('tests') or path.suffix != '.py':
            raise SystemExit('Unexpected path in frozen test tree')
        raw = subprocess.check_output(['git', 'show', base + ':' + item])
        (folder / path.name).write_bytes(raw)
    print('Immutable Q1 test basis', base, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--q2', action='store_true', help='include the restart contract')
    parser.add_argument('--lab', action='store_true', help='run both fixed Linux labs')
    args = parser.parse_args()
    if not (ROOT / 'observe/queue.py').is_file() or not (OLD / 'checks.py').is_file():
        raise SystemExit('Check project root and prior review kit')
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE='1')
    stages = []
    with tempfile.TemporaryDirectory(prefix='q1-frozen-') as tmp:
        target = Path(tmp) / 'tests'
        target.mkdir()
        frozen_tests(target)
        stages.append(('frozen-126', ['-m', 'unittest', 'discover', '-s', str(target)]))
        stages.append(('previous-gate', [str(OLD / 'checks.py'), '--stage',
                                         'q2' if args.q2 else 'q1']
                       + (['--lab'] if args.lab else [])))
        stages.append(('followup', [str(HERE / 'q1_followup.py')]))
        if args.q2:
            stages.append(('admission', [str(HERE / 'q2_admission.py')]))
        failures = {}
        for label, command in stages:
            print('\n##', label, flush=True)
            try:
                status = subprocess.run([sys.executable, '-B', *command], timeout=300,
                                        env=env).returncode
            except subprocess.TimeoutExpired:
                status = 'timeout'
            if status != 0:
                failures[label] = status
        print('Q2 requested:', args.q2, 'Labs requested:', args.lab, 'Failures:', failures)
        print('P4 still deferred. No real runtime, external attestation or release verified.')
        return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
