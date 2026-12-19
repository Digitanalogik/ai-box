#!/bin/sh
# Cline CLI launcher (M3.15). Read-only-rootfs safe: writes nothing outside
# /tmp; the shared launcher validates env, binary and workspace fail-closed
# and emits tagged self-reported diagnostics only (I2, I5).
set -eu
# The gateway address is assigned per run. Cline reads the provider settings
# from CLINE_PROVIDER_SETTINGS_PATH and the global settings from
# CLINE_GLOBAL_SETTINGS_PATH (both verified in 3.0.77), so the per-run files
# hold the virtual key and stay out of the image and any shared home; the
# screening study allows the key in the private per-run directory. Never
# persist it elsewhere. Telemetry stays off through the registry env and the
# per-run settings; auto-update and compaction are off there too.
CLINE_DIR=$(mktemp -d /tmp/cline.XXXXXXXX)
export CLINE_DIR
export CLINE_PROVIDER_SETTINGS_PATH="$CLINE_DIR/settings/providers.json"
export CLINE_GLOBAL_SETTINGS_PATH="$CLINE_DIR/settings/global-settings.json"
python3 -B - <<'PY'
import json
import os
from pathlib import Path

settings = Path(os.environ["CLINE_DIR"]) / "settings"
settings.mkdir(parents=True, exist_ok=True)
# The openai-compatible provider speaks Chat Completions against the gateway.
# The caps match every other Chat client: 2,048 output tokens in a declared
# 131,072-token context (owner decision 2026-12-19). NOTE: with Cline 3.0.77
# these fields are declarative only — the CLI ignores settings.maxTokens on
# the wire (flat 32,000 default budget) — see protocol study §6; wire
# enforcement is blocked pending an owner contract decision. The file shape
# mirrors what `cline auth -p openai-compatible -k ... -m ... -b ...` writes.
providers = {
    "version": 1,
    "lastUsedProvider": "openai-compatible",
    "modes": {},
    "providers": {
        "openai-compatible": {
            "settings": {
                "provider": "openai-compatible",
                "apiKey": os.environ["OPENAI_API_KEY"],
                "model": "coder",
                "baseUrl": os.environ.get("OPENAI_BASE_URL", "").rstrip("/"),
                "maxTokens": 2048,
                "contextWindow": 131072,
            },
            "updatedAt": "2026-12-19T12:35:37.339Z",
            "tokenSource": "manual",
        }
    },
}
(settings / "providers.json").write_text(json.dumps(providers, indent=1))
(settings / "global-settings.json").write_text(json.dumps(
    {"telemetryOptOut": True, "autoUpdateEnabled": False,
     "compactionStrategy": "off"}))
PY
exec python3 -B /opt/sandbox/harnesses/launcher.py \
    --harness cline \
    --binary /usr/local/bin/cline \
    --workspace /workspace \
    -- "$@"
