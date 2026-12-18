#!/bin/sh
set -eu
GOOSE_PATH_ROOT=$(mktemp -d /tmp/goose.XXXXXXXX)
export GOOSE_PATH_ROOT
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness goose \
    --binary /usr/local/bin/goose \
    --workspace /workspace \
    -- "$@"
