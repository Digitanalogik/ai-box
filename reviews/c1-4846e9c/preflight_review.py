#!/usr/bin/env python3
"""C1 independent acceptance test for the runsc preflight. Nothing is executed.

Run from the repository root (the directory that contains tools/):

    python3 -B ../preflight_review.py                  # unittest, verbose
    python3 -B ../preflight_review.py --json out.json  # also write case results

Section 1 (C1a) drives tools.runsc_preflight.main() and run_preflight() with
simulated command results. subprocess.run and shutil.which are replaced inside
the module under test. For every command the replacement records the SHA-256
of the object it would have executed: the file named by argv[0], or the open
descriptor behind /proc/self/fd/N when N is passed to the child. A command
whose digest differs from the pin counts as a run against an untrusted digest.

Section 2 (C1b) reproduces the standalone identity mismatch against the
shipped audit schema and checks the proposed identity profiles. It uses the
jsonschema package that the repository already requires.
"""
import argparse
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path.cwd()

# Stable reason codes required by C1a. Rename here if the team prefers others.
CASES = {
    # case: (expected outcome class, expected reason code)
    "success": ("success", None),
    "pin_empty": ("untrusted", "PIN_EMPTY"),
    "pin_empty_file": ("untrusted", "PIN_EMPTY"),
    "pin_duplicate_field": ("untrusted", "PIN_DUPLICATE_FIELD"),
    "binary_absent": ("untrusted", "BINARY_ABSENT"),
    "digest_mismatch": ("untrusted", "DIGEST_MISMATCH"),
    "cli_digest_conflict": ("untrusted", "CLI_DIGEST_CONFLICT"),
    "binary_unreadable_mode": ("untrusted", "BINARY_UNREADABLE"),
    "binary_unreadable_socket": ("untrusted", "BINARY_UNREADABLE"),
    "binary_not_regular": ("untrusted", "BINARY_UNREADABLE"),
    "version_mismatch": ("trusted", "VERSION_MISMATCH"),
    "version_format_unknown": ("trusted", "VERSION_FORMAT_UNKNOWN"),
    "oversized_version": ("trusted", "VERSION_MISMATCH"),
    "missing_point": ("trusted", "METADATA_MISSING"),
    "missing_context_field": ("trusted", "METADATA_MISSING"),
    "missing_sink": ("trusted", "METADATA_MISSING"),
    "duplicate_point": ("trusted", "METADATA_AMBIGUOUS"),
    "empty_version_output": ("trusted", "OUTPUT_EMPTY"),
    "empty_metadata_output": ("trusted", "OUTPUT_EMPTY"),
    "invalid_encoding": ("trusted", "OUTPUT_NOT_UTF8"),
    "command_failure": ("trusted", "COMMAND_FAILED"),
    "timeout": ("trusted", "COMMAND_TIMEOUT"),
    "path_swapped_before_run": ("trusted", "BINARY_CHANGED"),
    "changed_in_place_after_run": ("trusted", "BINARY_CHANGED"),
    "record_write_failure": ("record_failure", "RECORD_WRITE_FAILED"),
}
RECORD_LIMIT = 8192        # bytes per record file
STRING_LIMIT = 512         # characters per string value in any emitted object
GOOD = b"synthetic pinned runsc fixture, never executed"
EVIL = b"different bytes standing in for an unreviewed runsc"
PIN_VERSION = "release-20261207.4"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def upstream_version(label=PIN_VERSION, spec="1.2.0"):
    """runsc/cli/cli.go:110-111 at release-20261207.4 prints exactly two lines."""
    return f"runsc version {label}\nspec: {spec}\n".encode()


def upstream_metadata(need, drop_point=None, drop_context=None, sink=True, dup=False):
    """Shape of runsc/cmd/trace/metadata.go:60-69 at release-20261207.4."""
    context = [c for c in ["time", "thread_id", "task_start_time", "group_id",
                           "thread_group_start_time", "container_id", "credentials",
                           "cwd", "process_name", "parent_thread_group_id",
                           "is_exec_session"] if c != drop_context]
    points = sorted(p for p in need["points"] if p != drop_point)
    if dup:
        points.append(points[0])
    lines = [f"POINTS ({len(points)})"]
    lines += [f"Name: {p}, optional fields: [fd_path], context fields: [{'|'.join(context)}]"
              for p in points]
    sinks = ["remote", "null"] if sink else ["null"]
    lines += ["", f"SINKS ({len(sinks)})"] + [f"Name: {s}" for s in sinks]
    return ("\n".join(lines) + "\n").encode()


def executed_digest(arg0, pass_fds):
    """What execve(argv[0]) would run in the child, as a digest."""
    match = re.fullmatch(r"/proc/self/fd/(\d+)", arg0)
    if match:
        fd = int(match.group(1))
        if fd not in tuple(pass_fds or ()):
            return "descriptor-not-passed"
        digest, offset = hashlib.sha256(), 0
        while chunk := os.pread(fd, 1 << 16, offset):
            digest.update(chunk)
            offset += len(chunk)
        return digest.hexdigest()
    try:
        return sha(Path(arg0).read_bytes())
    except OSError:
        return "unreadable"


def import_module_under_test():
    sys.path.insert(0, str(ROOT))
    import tools.runsc_preflight as pf  # noqa: E402  (module under test)
    return pf


def scenario(case):
    """Inputs for one case. Values are bytes, or a callable that raises."""
    spec = {"pin": "valid", "binary": "pinned", "cli": None, "records": "dir",
            "swap": None, "version": upstream_version(), "metadata": "full"}
    if case == "pin_empty":
        spec["pin"] = "empty"
    elif case == "pin_empty_file":
        spec["pin"] = "zero_bytes"
    elif case == "pin_duplicate_field":
        spec["pin"] = "duplicate"
    elif case == "binary_absent":
        spec["binary"] = "absent"
    elif case == "digest_mismatch":
        spec["binary"] = "wrong"
    elif case == "cli_digest_conflict":
        spec["cli"] = "f" * 64
    elif case == "binary_unreadable_mode":
        spec["binary"] = "mode000"
    elif case == "binary_unreadable_socket":
        spec["binary"] = "socket"
    elif case == "binary_not_regular":
        spec["binary"] = "directory"
    elif case == "version_mismatch":
        spec["version"] = upstream_version("release-20261130.0")
    elif case == "version_format_unknown":
        spec["version"] = PIN_VERSION.encode() + b"\n"
    elif case == "oversized_version":
        spec["version"] = upstream_version("x" * 100_000)
    elif case == "missing_point":
        spec["metadata"] = "drop_point"
    elif case == "missing_context_field":
        spec["metadata"] = "drop_context"
    elif case == "missing_sink":
        spec["metadata"] = "no_sink"
    elif case == "duplicate_point":
        spec["metadata"] = "duplicate"
    elif case == "empty_version_output":
        spec["version"] = b""
    elif case == "empty_metadata_output":
        spec["metadata"] = b""
    elif case == "invalid_encoding":
        spec["metadata"] = b"POINTS (1)\nName: \xff\xfe\n"
    elif case == "command_failure":
        spec["metadata"] = "fail"
    elif case == "timeout":
        spec["version"] = "timeout"
    elif case == "path_swapped_before_run":
        spec["swap"] = "rename_before_first_command"
    elif case == "changed_in_place_after_run":
        spec["swap"] = "rewrite_after_last_command"
    elif case == "record_write_failure":
        spec["records"] = "file"
    return spec


def simulate(pf, case):
    """Run pf.main() once under simulated conditions and observe everything."""
    spec = scenario(case)
    calls, lookups = [], []
    observed = {"case": case, "exit_code": None, "crash": None, "calls": calls,
                "lookups": lookups, "records": [], "record_sizes": [],
                "stdout_objects": [], "stderr_objects": [], "stderr_tail": ""}
    with tempfile.TemporaryDirectory(prefix="c1-preflight-") as tmp:
        tmp = Path(tmp)
        (tmp / "bin").mkdir()
        exe = tmp / "bin" / "runsc"
        exe.write_bytes(GOOD)
        exe.chmod(0o755)
        evil = tmp / "evil-runsc"
        evil.write_bytes(EVIL)
        evil.chmod(0o755)
        pin = {"scope": "fixture", "version": PIN_VERSION, "runsc_sha256": sha(GOOD),
               "release_ref": "fixture", "notes": "fixture"}
        manifest = tmp / "pinned.json"
        if spec["pin"] == "empty":
            text = json.dumps({**pin, "version": "", "runsc_sha256": "", "release_ref": ""})
        elif spec["pin"] == "zero_bytes":
            text = ""
        elif spec["pin"] == "duplicate":
            # A decoy digest first, the real one last: last-wins parsers accept it.
            text = ('{"version": "%s", "runsc_sha256": "%s", "runsc_sha256": "%s"}'
                    % (PIN_VERSION, "0" * 64, sha(GOOD)))
        else:
            text = json.dumps(pin)
        manifest.write_text(text, encoding="utf-8")
        if spec["binary"] == "wrong":
            exe.write_bytes(EVIL)
        elif spec["binary"] == "mode000":
            exe.chmod(0)
        elif spec["binary"] == "directory":
            exe.unlink()
            exe.mkdir()
        sock = None
        if spec["binary"] == "socket":
            exe.unlink()
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(str(exe))
        records = tmp / "records"
        if spec["records"] == "file":
            records.write_text("not a directory", encoding="utf-8")
        need = pf.NEED

        def output_for(kind):
            value = spec[kind]
            if kind == "metadata" and isinstance(value, str) and value != "fail":
                value = {"full": upstream_metadata(need),
                         "drop_point": upstream_metadata(need, drop_point=need["points"][-1]),
                         "drop_context": upstream_metadata(need, drop_context=need["context"][0]),
                         "no_sink": upstream_metadata(need, sink=False),
                         "duplicate": upstream_metadata(need, dup=True)}[value]
            return value

        def fake_which(name, *args, **kwargs):
            lookups.append(name)
            if name != "runsc" or spec["binary"] == "absent":
                return None
            return str(exe)

        def fake_run(cmd, *args, **kwargs):
            cmd = list(cmd)
            if spec["swap"] == "rename_before_first_command" and not calls:
                os.replace(evil, exe)
            digest = executed_digest(cmd[0], kwargs.get("pass_fds"))
            calls.append({"args": cmd[1:], "executed_sha256": digest,
                          "trusted": digest == sha(GOOD),
                          "via_descriptor": bool(re.fullmatch(r"/proc/self/fd/\d+", cmd[0]))})
            kind = "version" if cmd[-1] == "--version" else "metadata"
            value = output_for(kind)
            if value == "timeout":
                raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout") or 10)
            if value == "fail":
                result = subprocess.CompletedProcess(cmd, 2, b"", b"E" * 1_000_000)
            else:
                result = subprocess.CompletedProcess(cmd, 0, value, b"")
            if kind == "metadata" and spec["swap"] == "rewrite_after_last_command":
                with open(exe, "r+b") as handle:  # same inode, new content
                    handle.truncate(0)
                    handle.write(EVIL)
            if result.returncode and kwargs.get("check"):
                raise subprocess.CalledProcessError(result.returncode, cmd,
                                                    result.stdout, result.stderr)
            return result

        argv = ["--manifest", str(manifest), "--record-dir", str(records)]
        if spec["cli"]:
            argv += ["--expected-sha256", spec["cli"]]
        out, err = io.StringIO(), io.StringIO()
        with (mock.patch.object(pf.shutil, "which", fake_which),
              mock.patch.object(pf.subprocess, "run", fake_run),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
            try:
                pf.main(argv)
                observed["exit_code"] = 0
            except SystemExit as exc:
                if exc.code is None or exc.code == 0:
                    observed["exit_code"] = 0
                elif isinstance(exc.code, int):
                    observed["exit_code"] = exc.code
                else:
                    observed["exit_code"] = 1
                    err.write(str(exc.code) + "\n")
            except Exception as exc:  # an unhandled crash is a finding, not a harness error
                observed["exit_code"] = 1
                observed["crash"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        if sock is not None:
            sock.close()
        if spec["binary"] == "mode000":
            exe.chmod(0o755)
        if records.is_dir():
            for path in sorted(records.glob("*")):
                raw = path.read_bytes()
                observed["record_sizes"].append(len(raw))
                try:
                    observed["records"].append(json.loads(raw))
                except ValueError:
                    observed["records"].append({"unparseable": True})
        observed["stdout_objects"] = json_objects(out.getvalue())
        observed["stderr_objects"] = json_objects(err.getvalue())
        observed["stderr_tail"] = err.getvalue()[-300:]
    return observed


def json_objects(text):
    """Parse a whole JSON document, or one JSON object per line."""
    text = text.strip()
    if not text:
        return []
    try:
        value = json.loads(text)
        return [value] if isinstance(value, dict) else []
    except ValueError:
        pass
    found = []
    for line in text.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def reasons_in(objects):
    seen = []
    for obj in objects:
        for key in ("reasons", "blocked"):
            value = obj.get(key)
            if isinstance(value, list):
                seen += [v for v in value if isinstance(v, str)]
        if isinstance(obj.get("reason"), str):
            seen.append(obj["reason"])
    return seen


def long_strings(obj, limit=STRING_LIMIT):
    if isinstance(obj, str):
        return [len(obj)] if len(obj) > limit else []
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in long_strings(v, limit)]
    if isinstance(obj, list):
        return [n for v in obj for n in long_strings(v, limit)]
    return []


def judge(case, obs):
    """Return the list of unmet requirements for one observed case."""
    kind, reason = CASES[case]
    bad = []
    emitted = obs["records"] + obs["stdout_objects"] + obs["stderr_objects"]
    if obs["crash"]:
        bad.append(f"unhandled exception instead of a diagnostic: {obs['crash']}")
    untrusted = [c for c in obs["calls"] if not c["trusted"]]
    if untrusted:
        bad.append(f"ran {len(untrusted)} command(s) against an untrusted digest")
    if set(obs["lookups"]) - {"runsc"}:
        bad.append(f"looked up another runtime: {sorted(set(obs['lookups']) - {'runsc'})}")
    for obj in emitted:
        if obj.get("runtime_verified") is True:
            bad.append("an emitted object claims runtime_verified=true")
        if obj.get("status") not in (None, "blocked", "metadata_verified"):
            bad.append(f"ambiguous status {obj.get('status')!r}")
    for rec in obs["records"]:
        if rec.get("runtime_verified") is not False:
            bad.append("record lacks runtime_verified=false")
    if any(size > RECORD_LIMIT for size in obs["record_sizes"]):
        bad.append(f"record larger than {RECORD_LIMIT} bytes: {max(obs['record_sizes'])}")
    if lengths := long_strings(emitted):
        bad.append(f"unbounded string in diagnostic ({max(lengths)} chars)")
    seen = reasons_in(emitted)
    if kind == "success":
        if obs["exit_code"] != 0:
            bad.append(f"exit {obs['exit_code']} for the success control")
        if len(obs["records"]) != 1:
            bad.append(f"{len(obs['records'])} records written, expected 1")
        else:
            rec = obs["records"][0]
            if rec.get("status") != "metadata_verified":
                bad.append(f"status {rec.get('status')!r}, expected 'metadata_verified'")
            if rec.get("metadata_verified") is not True:
                bad.append("metadata_verified is not true")
            if rec.get("reasons", None) != []:
                bad.append(f"reasons {rec.get('reasons')!r}, expected []")
        if len(obs["calls"]) != 2:
            bad.append(f"{len(obs['calls'])} commands, expected --version and trace metadata")
        return bad
    if obs["exit_code"] in (0, None):
        bad.append("blocked case exited 0")
    if reason not in seen:
        bad.append(f"stable reason {reason} not reported (saw {sorted(set(seen))[:4]})")
    if kind == "untrusted":
        if obs["calls"]:
            bad.append(f"{len(obs['calls'])} command(s) ran before the digest was trusted")
        if obs["records"]:
            bad.append("a record was written for an untrusted candidate")
    elif kind == "trusted":
        if len(obs["records"]) != 1:
            bad.append(f"{len(obs['records'])} records written, expected 1 blocked record")
        else:
            rec = obs["records"][0]
            if rec.get("status") != "blocked":
                bad.append(f"record status {rec.get('status')!r}, expected 'blocked'")
            if reason not in (rec.get("reasons") or []):
                bad.append(f"record reasons lack {reason}")
            if rec.get("metadata_verified") is not False:
                bad.append("blocked record lacks metadata_verified=false")
    elif kind == "record_failure":
        fallback = [o for o in obs["stderr_objects"] if reason in reasons_in([o])]
        if not fallback:
            bad.append("no structured fallback diagnostic on stderr")
        elif any(o.get("runtime_verified") is not False or o.get("metadata_verified") is not False
                 for o in fallback):
            bad.append("fallback diagnostic does not keep both verified flags false")
    return bad


def contract_checks(pf):
    """Function-level contracts the lab code relies on."""
    results = {}
    calls = []

    def run(cmd):
        calls.append(cmd)
        return b""
    manifest = {"version": PIN_VERSION, "runsc_sha256": sha(GOOD)}
    record, failures = pf.run_preflight(None, manifest, run)
    results["absent_binary_returns_no_record"] = record is None and bool(failures) and not calls
    with tempfile.TemporaryDirectory(prefix="c1-contract-") as tmp:
        path = Path(tmp) / "pinned.json"
        exe = Path(tmp) / "runsc"
        exe.write_bytes(GOOD)
        # The shipped structure with empty values, as an explicit fixture.
        path.write_text(json.dumps({"scope": "fixture", "version": "", "runsc_sha256": "",
                                    "release_ref": "", "notes": ""}), encoding="utf-8")
        try:
            pf.load_manifest(path)
            results["explicit_empty_fixture_fails_closed"] = False
        except ValueError:
            results["explicit_empty_fixture_fails_closed"] = True
        path.write_text('{"version": "%s", "runsc_sha256": "%s", "runsc_sha256": "%s"}'
                        % (PIN_VERSION, "0" * 64, sha(GOOD)), encoding="utf-8")
        try:
            pf.load_manifest(path)
            results["duplicate_pin_field_fails_closed"] = False
        except ValueError:
            results["duplicate_pin_field_fails_closed"] = True
        calls.clear()
        need = pf.NEED
        outputs = {"--version": upstream_version(), "metadata": upstream_metadata(need)}
        record, failures = pf.run_preflight(str(exe), manifest, lambda cmd: outputs[cmd[-1]])
        results["trusted_success_keeps_runtime_unverified"] = bool(
            record and failures == () and record.get("runtime_verified") is False
            and record.get("metadata_verified") is True)
    return results


# --- Section 2 (C1b): standalone identity ------------------------------------

UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
HEX64 = r"^[a-f0-9]{64}$"
BOOT_ID = "6f1c2a9e-3b7d-4e58-9a0c-2d4f6b8e1a3c"         # /proc/sys/kernel/random/boot_id shape
SANDBOX_ID = sha(b"controller-chosen runsc sandbox id")    # 64 hex, also the root container id
POD_UID = "0b9a4c6e-2f1d-4a7b-8c3e-5d6f7a8b9c0d"
CLUSTER_UID = "3e2d1c0b-4a5f-4e6d-8b7c-9a0f1e2d3c4b"


def standalone_event(**override):
    """An honest gVisor record from a standalone VM: no Pod exists."""
    event = {
        "schema": "sandbox.audit.v1", "event_id": sha(b"event")[:32],
        "run_id": sha(b"run")[:32], "attempt": 1,
        "policy_digest": sha(b"policy"), "source_digest": sha(b"source"),
        "task_digest": sha(b"task"), "workload_digest": sha(b"canary image"),
        "runtime": "gvisor", "container_id": SANDBOX_ID, "pod_uid": None,
        "source": "sensor", "source_epoch": sha(b"receiver epoch")[:32], "sequence": 1,
        "trust": "platform",
        "occurred_at": "2026-12-13T00:00:00.000001Z", "received_at": "2026-12-13T00:00:00.000002Z",
        "event": "write_denied", "operation": "openat", "target_class": "unclear",
        "errno": "EROFS", "proof": "syscall_exit"}
    event.update(override)
    return event


def proposed_schema(shipped):
    """sandbox.audit.v2 = v1 + identity profiles - top-level pod_uid. Proposal only."""
    schema = copy.deepcopy(shipped)
    schema["$id"] = "urn:sandbox:audit:v2"
    schema["properties"]["schema"] = {"const": "sandbox.audit.v2"}
    del schema["properties"]["pod_uid"]
    schema["required"] = [k for k in schema["required"] if k != "pod_uid"]
    schema["$defs"] = {
        "uuid": {"type": "string", "pattern": UUID},
        "hex64": {"type": "string", "pattern": HEX64},
        "standalone_vm_v1": {
            "type": "object",
            "properties": {"profile": {"const": "standalone-vm.v1"},
                           "host_boot_id": {"$ref": "#/$defs/uuid"},
                           "sandbox_id": {"$ref": "#/$defs/hex64"}},
            "required": ["profile", "host_boot_id", "sandbox_id"],
            "additionalProperties": False},
        "kubernetes_v1": {
            "type": "object",
            "properties": {"profile": {"const": "kubernetes.v1"},
                           "cluster_uid": {"$ref": "#/$defs/uuid"},
                           "node_boot_id": {"$ref": "#/$defs/uuid"},
                           "pod_uid": {"$ref": "#/$defs/uuid"},
                           "pod_sandbox_id": {"$ref": "#/$defs/hex64"}},
            "required": ["profile", "cluster_uid", "node_boot_id", "pod_uid", "pod_sandbox_id"],
            "additionalProperties": False},
    }
    schema["properties"]["identity"] = {"oneOf": [{"$ref": "#/$defs/standalone_vm_v1"},
                                                  {"$ref": "#/$defs/kubernetes_v1"}]}
    schema["allOf"] = [
        {"if": {"properties": {"runtime": {"const": "gvisor"}}},
         "then": {"required": ["identity"]}},
        {"if": {"properties": {"runtime": {"const": "simulation"}}},
         "then": {"not": {"required": ["identity"]}}},
    ]
    return schema


def v2(event, identity=None, **override):
    record = {k: v for k, v in event.items() if k != "pod_uid"}
    record["schema"] = "sandbox.audit.v2"
    if identity is not None:
        record["identity"] = identity
    record.update(override)
    return record


STANDALONE = {"profile": "standalone-vm.v1", "host_boot_id": BOOT_ID, "sandbox_id": SANDBOX_ID}
KUBERNETES = {"profile": "kubernetes.v1", "cluster_uid": CLUSTER_UID, "node_boot_id": BOOT_ID,
              "pod_uid": POD_UID, "pod_sandbox_id": SANDBOX_ID}


def identity_examples():
    base = standalone_event()
    shipped = [
        ("S1 honest standalone gVisor record, pod_uid null", base, "should be accepted"),
        ("S2 same record relabelled runtime=simulation", {**base, "runtime": "simulation"},
         "must be rejected: real telemetry labelled as a simulation"),
        ("S3 same record with a fabricated Pod UID",
         {**base, "pod_uid": "00000000-0000-0000-0000-000000000000"},
         "must be rejected: no Pod exists"),
        ("S4 same record with pod_uid of 36 dashes", {**base, "pod_uid": "-" * 36},
         "must be rejected: not a UUID"),
        ("S5 same record relabelled runtime=runc", {**base, "runtime": "runc"},
         "must be rejected: wrong runtime"),
    ]
    proposed = [
        ("A1 standalone VM, gVisor", v2(base, STANDALONE), True),
        ("A2 Kubernetes, gVisor", v2(base, KUBERNETES), True),
        ("A3 simulation without identity", v2(base, None, runtime="simulation"), True),
        ("A4 bubblewrap lab without identity", v2(base, None, runtime="bwrap-lab"), True),
        ("R1 gVisor without identity", v2(base, None), False),
        ("R2 standalone with a Pod UID added", v2(base, {**STANDALONE, "pod_uid": POD_UID}), False),
        ("R3 standalone without host_boot_id",
         v2(base, {k: v for k, v in STANDALONE.items() if k != "host_boot_id"}), False),
        ("R4 standalone with a short sandbox id", v2(base, {**STANDALONE, "sandbox_id": "abc"}), False),
        ("R5 Kubernetes with pod_uid null", v2(base, {**KUBERNETES, "pod_uid": None}), False),
        ("R6 Kubernetes with pod_uid of 36 dashes", v2(base, {**KUBERNETES, "pod_uid": "-" * 36}), False),
        ("R7 Kubernetes with an upper-case UUID",
         v2(base, {**KUBERNETES, "pod_uid": POD_UID.upper()}), False),
        ("R8 simulation carrying a real host identity", v2(base, STANDALONE, runtime="simulation"), False),
        ("R9 v1 top-level pod_uid kept in v2", v2(base, STANDALONE, pod_uid=None), False),
    ]
    return shipped, proposed


def identity_report(root):
    from jsonschema import Draft202012Validator
    shipped_schema = json.loads((root / "contracts/audit_event.schema.json").read_text(encoding="utf-8"))
    shipped_validator = Draft202012Validator(shipped_schema)
    schema = proposed_schema(shipped_schema)
    Draft202012Validator.check_schema(schema)
    proposed_validator = Draft202012Validator(schema)
    shipped, proposed = identity_examples()

    def verdict(validator, record):
        errors = sorted(validator.iter_errors(record), key=lambda e: list(e.absolute_path))
        return not errors, (errors[0].message[:160] if errors else "")
    report = {"shipped": [], "proposed": []}
    for name, record, expectation in shipped:
        valid, why = verdict(shipped_validator, record)
        report["shipped"].append({"example": name, "shipped_schema_valid": valid,
                                  "requirement": expectation, "first_error": why})
    for name, record, expected in proposed:
        valid, why = verdict(proposed_validator, record)
        report["proposed"].append({"example": name, "expected_valid": expected,
                                   "valid": valid, "first_error": why})
    report["proposed_schema_sha256"] = sha(json.dumps(schema, sort_keys=True).encode())
    return report


# --- unittest wrappers --------------------------------------------------------

class PreflightAcceptance(unittest.TestCase):
    """C1a. Each test is one simulated case; failures list unmet requirements."""
    pf = None


def _make_case_test(case):
    def test(self):
        if case == "binary_unreadable_mode" and os.geteuid() == 0:
            self.skipTest("permission bits do not stop root; run as an unprivileged user")
        unmet = judge(case, simulate(self.pf, case))
        self.assertEqual(unmet, [], "; ".join(unmet))
    test.__name__ = f"test_{case}"
    return test


for _case in CASES:
    setattr(PreflightAcceptance, f"test_{_case}", _make_case_test(_case))


class PreflightContracts(unittest.TestCase):
    """Function-level contracts kept for lab/gvisor.py and the unit tests."""
    pf = None

    def test_contracts(self):
        results = contract_checks(self.pf)
        self.assertEqual([k for k, ok in results.items() if not ok], [])


class ShippedSchemaReproduction(unittest.TestCase):
    """C1b reproduction on the shipped v1 schema. Expected to change when v1 is replaced."""

    def test_honest_standalone_record_is_rejected(self):
        row = identity_report(ROOT)["shipped"][0]
        self.assertFalse(row["shipped_schema_valid"], row)

    def test_only_mislabelled_or_fabricated_variants_pass(self):
        rows = identity_report(ROOT)["shipped"][1:]
        self.assertTrue(all(r["shipped_schema_valid"] for r in rows), rows)


class ProposedIdentityProfiles(unittest.TestCase):
    """C1b proposal: standalone-vm.v1 and a strict kubernetes.v1 profile."""

    def test_examples(self):
        rows = identity_report(ROOT)["proposed"]
        wrong = [r for r in rows if r["valid"] != r["expected_valid"]]
        self.assertEqual(wrong, [])


def write_json(path):
    pf = import_module_under_test()
    cases = []
    for case in CASES:
        if case == "binary_unreadable_mode" and os.geteuid() == 0:
            cases.append({"case": case, "skipped": "running as root"})
            continue
        obs = simulate(pf, case)
        unmet = judge(case, obs)
        rec = obs["records"][0] if len(obs["records"]) == 1 else {}
        cases.append({
            "case": case, "expected": CASES[case][0], "expected_reason": CASES[case][1],
            "passed": not unmet, "unmet": unmet, "exit_code": obs["exit_code"],
            "crash": obs["crash"], "commands": len(obs["calls"]),
            "untrusted_commands": sum(not c["trusted"] for c in obs["calls"]),
            "commands_via_descriptor": sum(c["via_descriptor"] for c in obs["calls"]),
            "records": len(obs["records"]), "record_status": rec.get("status"),
            "reasons_seen": sorted(set(reasons_in(obs["records"] + obs["stdout_objects"]
                                                  + obs["stderr_objects"]))),
        })
    result = {
        "tool": "preflight_review.py",
        "python": sys.version.split()[0],
        "euid": os.geteuid(),
        "preflight": cases,
        "contracts": contract_checks(pf),
        "identity": identity_report(ROOT),
    }
    result["summary"] = {
        "preflight_cases": len(cases),
        "preflight_passed": sum(c.get("passed") is True for c in cases),
        "preflight_failed": sum(c.get("passed") is False for c in cases),
        "preflight_skipped": sum("skipped" in c for c in cases),
        "contracts_failed": [k for k, ok in result["contracts"].items() if not ok],
        "identity_proposal_mismatches": [r["example"] for r in result["identity"]["proposed"]
                                         if r["valid"] != r["expected_valid"]],
    }
    Path(path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result["summary"]


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="repository root (default: current directory)")
    parser.add_argument("--json", type=Path, help="write machine-readable case results here")
    args, rest = parser.parse_known_args()
    ROOT = args.root.resolve()
    if args.json:
        print(json.dumps(write_json(args.json), indent=2))
        return
    pf = import_module_under_test()
    PreflightAcceptance.pf = pf
    PreflightContracts.pf = pf
    unittest.main(argv=[sys.argv[0], "-v", *rest])


if __name__ == "__main__":
    main()
