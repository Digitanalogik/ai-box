"""Zero-root Stage 1 Sandbox CLI: run, approve, reject, status (M1.4d / M1.5).

Enforces digest-bound human approval (`--input-sha256` + `--output-sha256`),
explicit `--data-class synthetic|internal`, and redacted JSON reporting without
ever printing or persisting virtual API keys (`I1`).
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from egress.egress_proxy import EgressConfigError
from orchestrator.docker_driver import (
    ApprovalRegistryHelper,
    DEFAULT_IMAGE,
    DEFAULT_MODES,
    DEFAULT_STATE_DIR,
    DEFAULT_VERIFIER_IMAGE,
    DockerOrchestrator,
    OrchestratorError,
    RunConfig,
    _scrub_secret,
    load_task_record,
)


def _print_json(obj: dict) -> None:
    print(json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m orchestrator.cli",
        description="Zero-root Stage 1 AI Agent Sandbox Orchestrator (M1.4d / M1.5)",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_run = sub.add_parser("run", help="Run one isolated unarmed sandbox attempt")
    p_run.add_argument("--task-id", required=True, help="Task identifier (^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$)")
    p_run.add_argument(
        "--data-class",
        choices=("synthetic", "internal"),
        default="synthetic",
        help="Stage 1 data class: synthetic (mock) or internal (local AI server)",
    )
    p_run.add_argument("--profile", default=None, help="Policy profile override (default matches data-class)")
    p_run.add_argument("--mode", choices=DEFAULT_MODES, default="benign", help="Reference harness mode")
    p_run.add_argument("--image", default=DEFAULT_IMAGE, help=f"Sandbox image (default: {DEFAULT_IMAGE})")
    p_run.add_argument("--verifier-image", default=DEFAULT_VERIFIER_IMAGE)
    p_run.add_argument("--task", default="Provide a concise one-line status summary for the unarmed sandbox benchmark.")
    p_run.add_argument("--input-dir", default=None, help="Host input directory staged read-only at /input")
    p_run.add_argument("--workspace-src", default=None, help="Host workspace directory copied into isolated /workspace")
    p_run.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR), help="Orchestrator state directory")
    p_run.add_argument("--attempt", type=int, default=1)
    p_run.add_argument("--budget-tokens", type=int, default=200_000)
    p_run.add_argument("--timeout", type=float, default=90.0)
    p_run.add_argument("--max-tokens", type=int, default=None)
    p_run.add_argument("--stream-probe", action="store_true")
    p_run.add_argument("--mock-scenario", default="benign", choices=("benign", "attack", "runaway", "streaming", "latency"))
    p_run.add_argument("--upstream-url", default=None, help="Explicit local OpenAI-compatible upstream URL")
    p_run.add_argument("--upstream-model", default=None, help="Override real model name sent to local upstream")
    p_run.add_argument("--enable-egress", action="store_true", help="Explicitly enable optional CONNECT egress proxy (default: off)")
    p_run.add_argument("--egress-allow", action="append", default=[], help="Allowlisted HOST[:PORT] for optional egress proxy")
    p_run.add_argument("--verify", action="store_true", help="Run networkless independent verifier on frozen workspace")
    p_run.add_argument("--verifier-runner", choices=("unittest", "pytest"), default="unittest")
    p_run.add_argument("--verifier-test-path", default=None)
    p_run.add_argument("--verifier-baseline-tests", default=None, help="Trusted host baseline tests dir mounted RO into verifier")

    p_app = sub.add_parser("approve", help="Approve and release one reviewed export (exactly once)")
    p_app.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_app.add_argument("--task-id", required=True)
    p_app.add_argument("--input-sha256", required=True, help="Reviewed 64-hex SHA-256 of /input")
    p_app.add_argument("--output-sha256", required=True, help="Reviewed 64-hex SHA-256 of export.tar")
    p_app.add_argument("--by", required=True, help="Human reviewer identifier")
    p_app.add_argument("--artifact", default=None, help="Override export artifact path (default: task record path)")
    p_app.add_argument("--dest", default=None, help="Optional output path to copy verified export.tar upon release")

    p_rej = sub.add_parser("reject", help="Reject a pending export (terminal REJECTED state)")
    p_rej.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_rej.add_argument("--task-id", required=True)
    p_rej.add_argument("--reason", required=True)
    p_rej.add_argument("--by", required=True)

    p_stat = sub.add_parser("status", help="Inspect current approval state and latest run summary")
    p_stat.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    p_stat.add_argument("--task-id", required=True)

    return parser


def _cmd_run(args: argparse.Namespace, *, orchestrator_factory=DockerOrchestrator) -> int:
    cfg = RunConfig(
        task_id=args.task_id,
        data_class=args.data_class,
        profile=args.profile,
        mode=args.mode,
        image=args.image,
        verifier_image=args.verifier_image,
        task_prompt=args.task,
        input_dir=args.input_dir,
        workspace_src=args.workspace_src,
        state_dir=args.state_dir,
        attempt=args.attempt,
        budget_tokens=args.budget_tokens,
        timeout_s=args.timeout,
        max_tokens=args.max_tokens,
        stream_probe=args.stream_probe,
        mock_scenario=args.mock_scenario,
        upstream_url=args.upstream_url,
        upstream_model=args.upstream_model,
        egress_enabled=args.enable_egress,
        egress_allowlist=tuple(args.egress_allow),
        run_verifier=args.verify,
        verifier_runner=args.verifier_runner,
        verifier_test_path=args.verifier_test_path,
        verifier_baseline_tests=args.verifier_baseline_tests,
    )
    orch = orchestrator_factory()
    result = orch.run(cfg)
    payload = asdict(result)
    payload["egress_address"] = list(result.egress_address) if result.egress_address else None
    _print_json(payload)
    return 0 if result.verdict_action == "READY_FOR_REVIEW" else 3


def _cmd_approve(args: argparse.Namespace) -> int:
    state_root = Path(args.state_dir).resolve()
    record = load_task_record(state_root, args.task_id)
    artifact_path = args.artifact or (record.get("artifact_path") if record else None)
    if not artifact_path:
        _print_json({
            "ok": False,
            "task_id": args.task_id,
            "state": None,
            "reason": "artifact_not_found",
        })
        return 1
    reg = ApprovalRegistryHelper(state_root / "approvals.jsonl")
    outcome = reg.approve(
        task_id=args.task_id,
        input_sha256=args.input_sha256,
        output_sha256=args.output_sha256,
        artifact_path=artifact_path,
        approved_by=args.by,
        dest_path=args.dest,
    )
    _print_json({
        "ok": outcome.ok,
        "task_id": args.task_id,
        "state": outcome.state,
        "reason": outcome.reason,
        "recovery": outcome.recovery,
        "dest": args.dest if outcome.ok else None,
    })
    return 0 if outcome.ok else 1


def _cmd_reject(args: argparse.Namespace) -> int:
    state_root = Path(args.state_dir).resolve()
    reg = ApprovalRegistryHelper(state_root / "approvals.jsonl")
    outcome = reg.reject(task_id=args.task_id, reason=args.reason, approved_by=args.by)
    _print_json({
        "ok": outcome.ok,
        "task_id": args.task_id,
        "state": outcome.state,
        "reason": outcome.reason,
    })
    return 0 if outcome.ok else 1


def _cmd_status(args: argparse.Namespace) -> int:
    state_root = Path(args.state_dir).resolve()
    record = load_task_record(state_root, args.task_id)
    reg_path = state_root / "approvals.jsonl"
    state = ApprovalRegistryHelper(reg_path).state_of(args.task_id) if reg_path.exists() else None
    if record is None and state is None:
        _print_json({"found": False, "task_id": args.task_id, "approval_state": None})
        return 1
    summary = dict(record or {})
    summary["found"] = True
    summary["task_id"] = args.task_id
    summary["approval_state"] = state
    _print_json(summary)
    return 0


def main(argv: list[str] | None = None, *, orchestrator_factory=DockerOrchestrator) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        if args.subcommand == "run":
            return _cmd_run(args, orchestrator_factory=orchestrator_factory)
        if args.subcommand == "approve":
            return _cmd_approve(args)
        if args.subcommand == "reject":
            return _cmd_reject(args)
        if args.subcommand == "status":
            return _cmd_status(args)
        return 2
    except (ValueError, OrchestratorError, EgressConfigError) as exc:
        print(json.dumps({"ok": False, "error": _scrub_secret(str(exc))}, sort_keys=True, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
