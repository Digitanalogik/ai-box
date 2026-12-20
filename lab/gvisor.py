"""Target-runtime lab scaffolding for backlog 1.2 and 1.8. Fails closed.

The pinned runsc binary, trusted digest and approved metadata result of
task 0.6 do not exist yet, and the seccheck receiver integration is not
written. Nothing here launches a workload; a partial setup can never pass
as verified (no silent fallback).
"""
import shutil

from tools.runsc_preflight import PINNED, check_binary, load_manifest, PreflightError

# Backlog 1.1 cases that must repeat on the target runtime (1.2, 1.8).
TARGET_CASES = ("visible", "silent", "baseline", "mount-silent", "open-only", "mutate")
# 1.8 additions: a receiver breakage run and natural EROFS observation that
# must come from the registered seccheck points, never from program output.
TARGET_ONLY = ("receiver-break", "natural-erofs")


class Blocked(RuntimeError):
    """A required external capability or integration is missing."""


def requirements(manifest_path=PINNED, which=shutil.which):
    """Return (ok, reasons). ok stays False while task 0.6 is open."""
    reasons = []
    try:
        manifest = load_manifest(manifest_path)
    except (OSError, ValueError) as exc:
        return False, (f"pinned manifest: {exc}",)
    exe = which("runsc")
    if not exe:
        reasons.append("runsc binary missing")
    else:
        try:
            check_binary(exe, manifest["runsc_sha256"])
        except (OSError, PreflightError) as exc:
            reasons.append(f"binary check failed: {exc}")
    return (not reasons), tuple(reasons)


def case_plan():
    """Acceptance matrix for 1.2 and 1.8 on the target runtime.

    Every case needs an external identifying proof; program stdout is never
    a decision input. receiver-break replays the durable queue after a
    simulated crash and must surface the gap as a coverage failure.
    natural-erofs requires the silent EROFS denial to be visible through
    the registered seccheck points of sensor/gvisor/required.json.
    """
    plan = {name: {"family": "fixed-linux-canary", "proof": "external"}
            for name in TARGET_CASES}
    plan["receiver-break"] = {"family": "receiver", "proof": "queue_replay"}
    plan["natural-erofs"] = {"family": "observability", "proof": "seccheck"}
    return plan


def launch(*, manifest_path=PINNED, which=shutil.which):
    """Refuse to run until 0.6 passes and the 1.2/1.8 integration exists."""
    ok, reasons = requirements(manifest_path, which)
    if not ok:
        raise Blocked("gVisor lab blocked: " + "; ".join(reasons))
    raise Blocked("gVisor seccheck integration not implemented; "
                  "see Phase-0 backlog 1.2 and 1.8 in the ai-box-dev repository")
