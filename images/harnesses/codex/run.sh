#!/bin/sh
# Codex CLI launcher (M3.1). Read-only-rootfs safe: writes nothing outside
# /tmp; the shared launcher validates env, binary and workspace fail-closed
# and emits tagged self-reported diagnostics only (I2, I5). Codex may target
# /v1/responses; the gateway support flag lives in images/harnesses/registry.py.
set -eu
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness codex \
    --binary /usr/local/bin/codex \
    --workspace /workspace \
    -- "$@"
