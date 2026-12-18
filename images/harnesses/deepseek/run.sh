#!/bin/sh
# DeepSeek Harness launcher (M3.4). Read-only-rootfs safe: writes nothing
# outside /tmp; the shared launcher validates env, binary and workspace
# fail-closed and emits tagged self-reported diagnostics only (I2, I5).
set -eu
# dsh adds the invoking directory's .env to its environment at startup, so
# a workspace that carries one could change the harness configuration.
if [ -e /workspace/.env ] || [ -L /workspace/.env ]; then
    printf '%s\n' '{"diagnostic_only": true, "error_message": "/workspace/.env is not allowed for this harness", "error_type": "workspace_dotenv", "harness": "deepseek", "ok": false, "schema": "sandbox.harness_wrapper.v1", "trust": "self-reported"}'
    exit 4
fi
# A fresh private home per run keeps the profile, sessions and the
# anonymous id under /tmp and out of other tasks.
DSH_HOME=$(mktemp -d /tmp/dsh.XXXXXXXX)
export DSH_HOME
# Launcher flags come first. The headless app parses the rest, and "--"
# keeps the task text positional. danger-full-access skips the dsh sandbox
# and its approvals; the container is the boundary, as for Pi and Hermes.
set -- --profile headless --patch /opt/sandbox/harnesses/deepseek/sandbox.cordis.yml \
    --permission-mode danger-full-access --approval-policy never -- "$@"
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness deepseek \
    --binary /usr/local/bin/dsh \
    --workspace /workspace \
    -- "$@"
