#!/bin/sh
# Codex CLI launcher (M3.7). Read-only-rootfs safe: writes nothing outside
# /tmp; the shared launcher validates env, binary and workspace fail-closed
# and emits tagged self-reported diagnostics only (I2, I5). Codex 0.179 speaks
# only the OpenAI Responses wire, so the per-run config.toml pins the gateway
# provider (base_url keeps the /v1 the orchestrator assigns and Codex appends
# /responses), the logical model and a non-interactive policy. The attested
# container is the isolation boundary (I3): Codex runs without its own sandbox
# because its bwrap/Landlock layer cannot start under gVisor with dropped
# capabilities, and a scripted run has no approver. Telemetry, update checks,
# web search, analytics, feedback, session history and OTLP export stay off.
# The virtual key is read from the environment by Codex itself (env_key) and
# is never written to disk or into this config.
set -eu
CODEX_HOME=$(mktemp -d /tmp/codex.XXXXXXXX)/home
export CODEX_HOME
mkdir -p "$CODEX_HOME"
python3 -B - <<'PY'
import os
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
base_url = os.environ.get("OPENAI_BASE_URL", "").rstrip("/")
# The URL is interpolated into a TOML basic string, so refuse the characters that
# would end or escape it, plus any control character. Fail closed and silently:
# no config means no provider, and a non-zero exit stops the run before the
# harness starts. The launcher re-validates the same value for its tagged
# diagnostic channel in the normal case (I1, I5, D10).
if not base_url or any(c in base_url for c in '"\\') or any(ord(c) < 0x20 or ord(c) == 0x7F for c in base_url):
    raise SystemExit(2)
# Keys verified against the pinned Codex config reference. `web_search` must be
# named explicitly: under a full-access sandbox setting Codex defaults it to
# "live". Codex 0.179 has no per-call output-token setting, so the gateway pins
# max_output_tokens from the shared limits (ADR-0005); the declared context
# matches every other client and the compaction threshold leaves room for one
# 32,000-token reply, like Vibe.
config = f"""model = "coder"
model_provider = "sandbox"
model_context_window = 131072
model_auto_compact_token_limit = 99072
approval_policy = "never"
sandbox_mode = "danger-full-access"
web_search = "disabled"
check_for_update_on_startup = false
analytics.enabled = false
feedback.enabled = false
history.persistence = "none"
otel.exporter = "none"
otel.trace_exporter = "none"
otel.metrics_exporter = "none"
# Tool surface (review C1): multi-agent collaboration, persisted goals with
# automatic continuation, the remote plugin catalog, app connectors and lifecycle
# hooks are all off, so Codex cannot spawn a sub-agent, fetch a catalog or
# continue a goal on its own — either of which would add dispatches the
# measurement must not have. What remains is NOT shell-only: a real 0.179 run
# offered exec_command, write_stdin and message_user (review round 2). No operator
# sits behind message_user in a scripted run, so a turn that ends on it instead of
# a tool result is a failed attempt to record, never a completion.
features.multi_agent = false
features.goals = false
features.remote_plugin = false
features.apps = false
features.hooks = false
features.view_image = false

[model_providers.sandbox]
name = "Sandbox gateway"
base_url = "{base_url}"
env_key = "OPENAI_API_KEY"
wire_api = "responses"
"""
(home / "config.toml").write_text(config)
PY
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness codex \
    --binary /usr/local/bin/codex \
    --workspace /workspace \
    -- "$@"
