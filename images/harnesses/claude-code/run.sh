#!/bin/sh
# Claude Code launcher (M3.9). Read-only-rootfs safe: writes nothing outside
# /tmp; the shared launcher validates env, binary and workspace fail-closed
# and emits tagged self-reported diagnostics only (I2, I5).
set -eu
# Claude Code has its own variable names and appends /v1/messages to the base
# URL, so the platform's /v1 comes off here. The launcher then checks the
# original values. The virtual key stays in the environment and is never
# written to disk (I1).
base_url=${OPENAI_BASE_URL:-}
base_url=${base_url%/}
export ANTHROPIC_BASE_URL="${base_url%/v1}"
export ANTHROPIC_AUTH_TOKEN="${OPENAI_API_KEY:-}"
# Settings, state and history of this run only. Normal mode tells the model
# this path, so a random name would make every prompt different. mkdir ends
# the run if the folder already exists.
export CLAUDE_CONFIG_DIR=/tmp/claude-config
mkdir -m 0700 "$CLAUDE_CONFIG_DIR"
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness claude-code \
    --binary /usr/local/bin/claude \
    --workspace /workspace \
    -- "$@"
