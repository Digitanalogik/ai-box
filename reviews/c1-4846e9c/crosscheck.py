"""Read-only diagnostic. Run from a reviewed checkout using python3 -B.
Exit 0 only means the report was generated. Commands are mocked.
An unavailable socket is recorded separately, never counted as a pass.
"""
import errno
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from jsonschema import Draft202012Validator
import preflight_review as c


def cases(pf):
    result = {}
    for case in c.CASES:
        try:
            obs = c.simulate(pf, case)
        except PermissionError as exc:
            if case != 'binary_unreadable_socket':
                raise
            result[case] = {'environment_errno': exc.errno, 'passed': None}
            continue
        result[case] = dict(passed=not c.judge(case, obs), exit_code=obs['exit_code'],
                            error_type=obs['crash'].split(':')[0] if obs['crash'] else None,
                            simulated_commands=len(obs['calls']),
                            mismatched_digest=sum(not x['trusted'] for x in obs['calls']))
    return result


def injected_read_error(pf):
    # Additional synthetic evidence only. No socket and no OS permission changes.
    with tempfile.TemporaryDirectory() as name:
        target = Path(name) / 'runsc'
        target.write_bytes(c.GOOD)
        pin = {'version': c.PIN_VERSION, 'runsc_sha256': c.sha(c.GOOD)}
        def unexpected(*args):
            raise AssertionError('preflight dispatched a command despite read error')
        obj, method = (pf.os, 'open') if hasattr(pf, '_open_pinned') else (Path, 'read_bytes')
        with patch.object(obj, method, side_effect=OSError(errno.ENXIO, 'fixture')):
            try:
                record, reasons = pf.run_preflight(str(target), pin, unexpected)
                return dict(reasons=reasons, saved=bool(record))
            except OSError as exc:
                return dict(unhandled_errno=exc.errno)


def extra(pf):
    import lab.gvisor as lab
    need = pf.NEED
    meta = c.upstream_metadata(need)
    # Subset of named amd64 points at 45c1d7d9. No fictitious ftruncate points.
    named = [f'syscall/{key}/{side}' for key in ('openat', 'write', 'close')
             for side in ('enter', 'exit')]
    subset = c.upstream_metadata({'points': named})
    version = c.upstream_version()
    label = c.PIN_VERSION
    with tempfile.TemporaryDirectory() as name:
        exe, manifest = (Path(name) / key for key in ('fixture', 'pin.json'))
        exe.write_bytes(c.GOOD)
        def run(v=label, data=meta):
            manifest.write_text(json.dumps({'version': v, 'runsc_sha256': c.sha(c.GOOD)}))
            try:
                m = pf.load_manifest(manifest)
            except ValueError:
                return {'rejected_pin': True}
            def simulate(cmd):
                return version if cmd[-1] == '--version' else data
            rec, reasons = pf.run_preflight(str(exe), m, simulate)
            return {'reasons': list(reasons), 'missing': rec['missing'],
                    'runtime_verified': rec['runtime_verified'],
                    'metadata_verified': rec.get('metadata_verified'),
                    'record_bytes_min': len(json.dumps(rec, separators=(',', ':')).encode())}
        results = {
            'label_only_no_release_ref': run(),
            'pin_full_two_line_output': run(version.decode().strip()),
            'amd64_named_subset': run(data=subset),
            'incorrect_section_counts': run(data=meta.replace(b'POINTS (8)', b'POINTS (999)')),
            'optional_fields_missing': run(data=meta.replace(b'[fd_path]', b'[]')),
            'unknown_line': run(data=meta + b'unexpected line\n'),
            'long_manifest_label': run(v='x' * 9000),
        }
        run()
        read = Path.read_bytes
        def fake_read(path):
            if path == exe:
                raise PermissionError('injected read fault')
            return read(path)
        for func in (lab.requirements, lab.launch):
            with patch.object(Path, 'read_bytes', fake_read):
                try:
                    value = func(manifest_path=manifest, which=lambda _: str(exe))
                    state = str(value)
                except (lab.Blocked, OSError) as exc:
                    state = type(exc).__name__
                results['unreadable_' + func.__name__] = state
    return results


def identities():
    shipped = json.loads(Path('contracts/audit_event.schema.json').read_text())
    validate = Draft202012Validator(c.proposed_schema(shipped)).is_valid
    base = c.standalone_event()
    examples = {
        'kubernetes_zero_pod': c.v2(base, dict(c.KUBERNETES, pod_uid='00000000-0000-0000-0000-000000000000')),
        'vm_different_container_id': c.v2(base, dict(c.STANDALONE, sandbox_id='f'*64)),
        'bwrap_with_kubernetes': c.v2(base, c.KUBERNETES, runtime='bwrap-lab'),
        'gvisor_correctly_shaped_unregistered': c.v2(base, c.STANDALONE),
    }
    return {k: validate(v) for k, v in examples.items()}


def main():
    pf = c.import_module_under_test()
    rows = cases(pf)
    ip = c.identity_report(Path.cwd())
    print(json.dumps({
        'mode': 'simulated commands and synthetic records only',
        'cases': rows,
        'available': sum(r['passed'] is not None for r in rows.values()),
        'passed': sum(r['passed'] is True for r in rows.values()),
        'unhandled_in_preflight': sum(bool(r.get('error_type')) for r in rows.values()),
        'separate_enxio_fixture': injected_read_error(pf),
        'contracts': c.contract_checks(pf),
        'identity_examples_matching': sum(x['valid'] == x['expected_valid'] for x in ip['proposed']),
        'v1_valid': [x['shipped_schema_valid'] for x in ip['shipped']],
        'v2_extra_shape_valid': identities(),
        'additional_probes': extra(pf),
    }, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
