#!/bin/sh
# AIMO-Orchestrator launcher (M3.1). Read-only-rootfs safe: writes nothing
# outside /tmp; the shared launcher validates env, binary and workspace
# fail-closed and emits tagged self-reported diagnostics only (I2, I5).
set -eu
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness aimo \
    --binary /usr/local/bin/aimo-orchestrator \
    --workspace /workspace \
    -- "$@"
