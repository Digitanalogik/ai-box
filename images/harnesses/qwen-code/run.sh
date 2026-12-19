#!/bin/sh
set -eu
# Qwen Code loads project settings and dotenv files before the first turn.
for path in /workspace/.qwen /workspace/.env /workspace/.sandbox-no-context; do
    if [ -e "$path" ] || [ -L "$path" ]; then
        printf '%s\n' '{"diagnostic_only":true,"error_message":"Workspace Qwen settings or dotenv are not allowed","error_type":"workspace_config","harness":"qwen-code","ok":false,"schema":"sandbox.harness_wrapper.v1","trust":"self-reported"}'
        exit 4
    fi
done
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness qwen-code \
    --binary /usr/local/bin/qwen \
    --workspace /workspace \
    -- "$@"
