#!/bin/sh
# Grok Build CLI launcher (ADR-0011, ADR-0013, ADR-0014). Read-only-rootfs safe: writes nothing outside /tmp. The pins in
# /etc/grok/requirements.toml outrank the environment, flags, this configuration and every file in the workspace.
# Never pass --trust: it lets a repository's hooks, MCP servers and rules in.
set -eu
export HOME=/tmp/sandbox-home
mkdir -p -m 0700 "$HOME/.grok"

python3 -B - <<'PY'
import json, os, urllib.parse
from pathlib import Path

base_url = os.environ.get("OPENAI_BASE_URL", "").rstrip("/")
parsed = urllib.parse.urlsplit(base_url)
if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
    raise SystemExit(2)
if any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in base_url):
    raise SystemExit(2)
# The virtual key stays in the environment. The file names only the variable. Without supports_reasoning_text_replay, which
# needs the Responses API, the model never sees its earlier thinking again. Without max_retries the client repeats a refused
# call for minutes. 100 percent turns automatic summaries off.
Path(os.environ["HOME"], ".grok", "config.toml").write_text(f"""[models]
default = "coder"

[model.coder]
model = "coder"
base_url = {json.dumps(base_url)}
env_key = "OPENAI_API_KEY"
api_backend = "responses"
supports_reasoning_text_replay = true
context_window = 262144
max_completion_tokens = 64000
max_retries = 3

[session]
auto_compact_threshold_percent = 100
""", encoding="utf-8")
PY

exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness grok-build \
    --binary /usr/local/bin/grok \
    --workspace /workspace \
    -- "$@"
