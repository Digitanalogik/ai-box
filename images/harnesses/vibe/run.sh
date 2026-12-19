#!/bin/sh
# Vibe launcher (M3.18). Read-only-rootfs safe: writes nothing outside /tmp;
# the shared launcher validates env, binary and workspace fail-closed and
# emits tagged self-reported diagnostics only (I2, I5).
set -eu
# The gateway address is assigned per run. Vibe resolves the key through
# api_key_env_var at request time. Never persist its value.
# Vibe cannot turn automatic summaries off. 107072 is the latest start it
# allows in a 131072-token window. The default would be 71072.
VIBE_HOME=$(mktemp -d /tmp/vibe.XXXXXXXX)
export VIBE_HOME
python3 -B - <<'PY'
import json
import os
from pathlib import Path

home = Path(os.environ["VIBE_HOME"])
base_url = os.environ.get("OPENAI_BASE_URL", "").rstrip("/")
config = (
    'active_model = "coder"\n'
    'enable_telemetry = false\n'
    'enable_update_checks = false\n'
    'agent_max_output_tokens = 32000\n'
    'compaction_max_output_tokens = 32000\n'
    'output_limit_retries = 0\n'
    'strict_config = true\n'
    'enable_subagents = false\n'
    'enable_background_processes = false\n'
    '\n'
    '[[providers]]\n'
    'name = "sandbox"\n'
    'api_base = ' + json.dumps(base_url) + '\n'
    'api_style = "openai"\n'
    'backend = "generic"\n'
    'api_key_env_var = "OPENAI_API_KEY"\n'
    '\n'
    '[[models]]\n'
    'name = "coder"\n'
    'provider = "sandbox"\n'
    'alias = "coder"\n'
    'max_context_length = 131072\n'
    'auto_compact_threshold = 107072\n'
)
(home / "config.toml").write_text(config)
PY
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness vibe \
    --binary /usr/local/bin/vibe \
    --workspace /workspace \
    -- "$@"
