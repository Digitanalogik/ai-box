#!/bin/sh
set -eu
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness opencode \
    --binary /usr/local/bin/opencode \
    --workspace /workspace \
    -- "$@"
