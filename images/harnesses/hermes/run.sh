#!/bin/sh
# Hermes launcher (M3.1). Read-only-rootfs safe: writes nothing outside /tmp;
# the shared launcher validates env, binary and workspace fail-closed and
# emits tagged self-reported diagnostics only (I2, I5).
set -eu
# Hermes 0.19 reads its endpoint only from config.yaml and ignores
# OPENAI_BASE_URL. The gateway address is assigned per run. Hermes expands
# the literal ${OPENAI_API_KEY} reference when it loads the config, so the
# value is never written to disk. Settings match Pi's wrapper where the
# harnesses overlap: one sandbox model, output capped at 64,000 tokens, no
# compaction, no memory, skills or background calls. Hermes refuses a
# declared context below 64K tokens.
HERMES_HOME=$(mktemp -d /tmp/hermes.XXXXXXXX)
export HERMES_HOME
python3 -B - <<'PY'
import json
import os
from pathlib import Path

config = {
    "_config_version": 33,
    "model": {
        "provider": "custom",
        "default": "coder",
        "base_url": os.environ.get("OPENAI_BASE_URL", "").rstrip("/"),
        "api_key": "${OPENAI_API_KEY}",
        "context_length": 262144,
        "max_tokens": 64000,
    },
    "toolsets": ["terminal", "file"],
    "compression": {"enabled": False},
    "memory": {"memory_enabled": False, "user_profile_enabled": False, "nudge_interval": 0},
    "skills": {"creation_nudge_interval": 0},
    "curator": {"enabled": False},
    "auxiliary": {"title_generation": {"enabled": False}},
}
# JSON is valid YAML, so Hermes reads this file as its config.yaml.
(Path(os.environ["HERMES_HOME"]) / "config.yaml").write_text(json.dumps(config, indent=1))
PY
# The task arguments start with the chat subcommand, so the fixed flags
# follow them. --yolo skips approval prompts that have no TTY here, as Pi's
# --no-approve does; Hermes keeps its hard deny list. --max-turns is the
# largest --max-calls, so only the host's call limit can stop a task.
set -- "$@" --toolsets terminal,file --yolo --ignore-rules --max-turns 1000 --quiet
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness hermes \
    --binary /usr/local/bin/hermes \
    --workspace /workspace \
    -- "$@"
