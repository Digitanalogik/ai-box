#!/bin/sh
# Pi launcher (M3.1). Read-only-rootfs safe: writes nothing outside /tmp;
# the shared launcher validates env, binary and workspace fail-closed and
# emits tagged self-reported diagnostics only (I2, I5).
set -eu
# The gateway address is assigned per run. Pi resolves the literal
# $OPENAI_API_KEY reference at request time. Never persist its value.
PI_CODING_AGENT_DIR=$(mktemp -d /tmp/pi.XXXXXXXX)
export PI_CODING_AGENT_DIR
python3 -B - <<'PY'
import json
import os
from pathlib import Path

directory = Path(os.environ["PI_CODING_AGENT_DIR"])
provider = {
    "api": "openai-completions",
    "baseUrl": os.environ.get("OPENAI_BASE_URL", "").rstrip("/"),
    "apiKey": "$OPENAI_API_KEY",
    "models": [{"id": "coder", "contextWindow": 262144, "maxTokens": 262144}],
}
(directory / "models.json").write_text(json.dumps({"providers": {"sandbox": provider}}))
(directory / "settings.json").write_text('{"compaction":{"enabled":false}}')
PY
set -- --provider sandbox --model coder --no-session --no-approve --no-mcp \
    --no-extensions --no-skills --no-context-files --tools read,bash,edit,write "$@"
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness pi \
    --binary /usr/local/bin/pi \
    --workspace /workspace \
    -- "$@"
