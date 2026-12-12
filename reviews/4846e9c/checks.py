"""Run independent review gates, from a reviewed Git checkout root.
Does not initialize a repo, import external branches or modify the source.
Use --lab only in a compatible non-root test environment.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PYTHON = [sys.executable, '-B']
BASES = ('4846e9cddc473de1a163016d86ddf611359873b3',
         '6a9cf71bb111a32a6f5de55c9f9b9efa623b3815')
CLAUDE_Q1 = [
    'Durability.test_p1_acknowledged_append_survives_a_partial_write',
    'Durability.test_p1_receiver_keeps_the_evidence_for_its_stop',
    'Durability.test_p2_recovery_does_not_delete_records_after_a_damaged_line',
    'Durability.test_p3_second_writer_is_refused'
]


def original_suite(target):
    """Retrieve original 106 tests in a temporary directory."""
    for baseline in BASES:
        if subprocess.run(['git', 'merge-base', '--is-ancestor', baseline, 'HEAD'],
                          stderr=subprocess.DEVNULL).returncode == 0:
            break
    else:
        raise SystemExit('A reviewed 4846e9c or 6a9cf71 ancestor is required.')
    files = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', baseline,
                                     '--', 'tests']).decode().splitlines()
    if not files or 'tests/test_review_regressions.py' not in files:
        raise SystemExit('Frozen test tree unavailable')
    for item in files:
        path = Path(item)
        if path.parent != Path('tests') or path.suffix != '.py':
            raise SystemExit('Unexpected path in frozen test tree')
        raw = subprocess.check_output(['git', 'show', baseline + ':' + item])
        (target / path.name).write_bytes(raw)
    print('Original tests from', baseline, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['decisions', 'q1', 'q2'], required=True)
    parser.add_argument('--lab', action='store_true', help='also run both fixed Linux labs')
    args = parser.parse_args()
    if not all(Path(p).is_file() for p in ('observe/receiver.py', 'Makefile', 'lab/matrix.py')):
        raise SystemExit('Run from the root of the reviewed Git checkout')
    old = PYTHON + [str(HERE / 'receiver_review_0884d58.py')]
    extra = PYTHON + [str(HERE / 'receiver_review_4846e9c.py')]
    claude = PYTHON + [str(HERE / 'durability_review.py')]
    with tempfile.TemporaryDirectory(prefix='sandbox-original-') as name:
        target = Path(name)
        original_suite(target)
        jobs = [
            ('frozen-106', PYTHON + ['-m', 'unittest', 'discover', '-s', str(target)]),
            ('current', PYTHON + ['-m', 'unittest', 'discover', '-s', 'tests']),
            ('review-26', old),
            ('controls-and-decisions', extra + ['Controls', 'Decisions']),
        ]
        if args.stage in ('q1', 'q2'):
            jobs += [('storage', extra + ['Storage'])]
            jobs += [('claude-P1-P3', claude + CLAUDE_Q1)] if args.stage == 'q1' else [
                ('claude-full-P4-deferred', claude), ('process-restart', extra + ['Restart'])]
        if args.lab:
            jobs += [('linux-session', PYTHON + ['-m', 'lab.matrix', '--repeats', '10']),
                     ('linux-receiver', old + ['--lab'])]
        failures = []
        for label, command in jobs:
            print('\n--', label, flush=True)
            try:
                status = subprocess.run(command, timeout=120).returncode
            except subprocess.TimeoutExpired:
                status = 'timeout'
            if status != 0:
                failures.append((label, status))
        print('\nStage', args.stage, '| labs', 'requested' if args.lab else 'not run',
              '| failing groups', failures, flush=True)
        if args.stage != 'q2':
            print('P5 remains a separate required Q2 gate.')
        print('P4 is deferred. This does not verify gVisor or authorize release.')
        return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
