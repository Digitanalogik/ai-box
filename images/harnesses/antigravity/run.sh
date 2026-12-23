#!/bin/sh
# Antigravity CLI launcher (ADR-0010). Read-only-rootfs safe: writes nothing
# outside /tmp; validates workspace config files fail-closed before delegating
# to the shared hardened launcher (I1, I2, I5, I8).
set -eu
# Antigravity discovers hooks, MCP servers, plugins, rules and skills from
# customization paths in both /workspace and /input (--add-dir /input;
# docs/customization-discovery.md). Refuse them fail-closed before launching.
for root in /workspace /input; do
    for name in .agents .agent _agents _agent .gemini AGENTS.md GEMINI.md; do
        path="$root/$name"
        if [ -e "$path" ] || [ -L "$path" ]; then
            printf '%s\n' '{"diagnostic_only":true,"error_message":"Workspace or input Antigravity customization files are not allowed","error_type":"workspace_config","harness":"antigravity","ok":false,"schema":"sandbox.harness_wrapper.v1","trust":"self-reported"}'
            exit 4
        fi
    done
done

# Translate platform contract into Antigravity's documented Gemini API env.
# The virtual key stays in the environment and is never written to disk (I1).
base_url=${OPENAI_BASE_URL:-}
base_url=${base_url%/}
base_url=${base_url%/v1}
export GOOGLE_GEMINI_BASE_URL="$base_url"
export GEMINI_API_KEY="${OPENAI_API_KEY:-}"

# Deterministic ephemeral home and session settings directory under /tmp.
# mkdir fails if the folder already exists (one fresh directory per run).
export AGY_CONFIG_DIR=/tmp/agy-config
mkdir -m 0700 "$AGY_CONFIG_DIR"
export HOME=/tmp/sandbox-home
mkdir -p -m 0700 "$HOME/.gemini/antigravity-cli"

python3 -B - <<'PY'
import json, os, urllib.parse
from pathlib import Path

base_url = os.environ.get("GOOGLE_GEMINI_BASE_URL", "").rstrip("/")
parsed = urllib.parse.urlsplit(base_url)
if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
    raise SystemExit(2)
if any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in base_url):
    raise SystemExit(2)

settings = {
    "modelProvider": "gemini",
    "sharedServer": "off",
    "enableTerminalSandbox": False,
    "toolPermission": "always-proceed",
    "artifactReviewPolicy": "always-proceed",
    "disableSlashCommands": True,
    "notifications": False,
    "showTips": False,
    "showFeedbackSurvey": False,
    "historySize": 0,
    "permissions": {
        "deny": ["read_url(*)", "execute_url(*)", "mcp(*)"],
    },
    "customModelsConfig": {
        "customModels": {
            "coder": {
                "modelName": "gemini-api://coder",
                "label": "coder",
                "maxTokens": 131072,
                "modelFeatures": {
                    "supportsImages": False,
                    "supportsVideo": False,
                    "supportsPdf": False,
                    "supportsAudio": False,
                    "supportsToolCalls": True,
                    "supportsThinking": True,
                    "zeroShotCapable": True,
                },
                "toolFormatterType": "TOOL_FORMATTER_TYPE_NONE",
            },
        },
    },
}
payload = json.dumps(settings, indent=2) + "\n"
Path(os.environ["AGY_CONFIG_DIR"], "settings.json").write_text(payload, encoding="utf-8")
Path(os.environ["HOME"], ".gemini", "antigravity-cli", "settings.json").write_text(payload, encoding="utf-8")
PY

exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness antigravity \
    --binary /usr/local/bin/agy \
    --workspace /workspace \
    -- "$@"
