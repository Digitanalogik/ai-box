#!/bin/sh
# VM root, no model and no network: M3.4 checks of the pinned dsh image under the hardening flags
# of the held container (read-only rootfs, noexec /tmp, no capabilities, nproc 32, 512 MiB).
# Usage from the checkout root in the VM: sh reviews/m34-02bf138/dsh_startup.sh [image] [runtime]
# The virtual key is random, reaches only the loopback stub inside the sandbox and is never printed.
set -u
img=${1:-agent-sandbox/harness-deepseek:dev}
rt=${2:-runsc}
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d /root/m34-out.XXXXXXXX)
chown 10001:10001 "$out"
key="sk-sbx-$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"

probe() {
    docker run --rm --runtime="$rt" --network none --ipc=none --user 10001:10001 --cap-drop=ALL \
        --security-opt=no-new-privileges:true --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m \
        --tmpfs /workspace:rw,nosuid,nodev,size=16m,uid=10001,gid=10001 --pids-limit 128 \
        --ulimit nproc=32:32 --memory 512m --cpus 2 -e HOME=/tmp/sandbox-home -e OPENAI_API_KEY="$key" \
        -v "$here:/m34:ro" -v "$out:/out" --entrypoint python3 "$img" -I -B /m34/startup_probe.py "$1" /out
}

echo "== image ($rt)"
docker image inspect -f '{{.Id}} size={{.Size}}' "$img"
docker run --rm --network none --entrypoint sh "$img" -c 'dsh --version; /opt/node/bin/node --version
du -sm /opt/dsh | cut -f1; find /opt/dsh -name package.json -path "*/node_modules/*" | wc -l
find /opt/dsh -path "*/@vscode/ripgrep-linux-x64/bin/rg" -type f
find /opt/dsh -path "*/@earendil-works/pi-ai/package.json" -exec grep -m1 "\"version\"" {} +
find /opt/dsh -name .package-lock.json -exec sha256sum {} +'

echo "== composed configuration"
probe dump
grep -n -A3 -E "id: (llm-pi-ai|agent-default-model|compaction-basic|agent-instructions|session-title-llm|tool-web|llm-deepseek|llm-deepseek-account|session-log-deepseek|plugin-package-inventory-deepseek|session-telemetry-otel|sandbox-policy|approval)$" "$out/dump.yml"

echo "== startup until the first model request"
probe run

echo "== gateway rebuild of the captured request (dev-strict cap 4096)"
cd "$here/../.." && python3 -B - "$out/request-1.json" <<'PY'
import json, sys
from gateway.server import rebuild_openai, scan_and_redact_body, strict_json_loads
try:
    request = strict_json_loads(open(sys.argv[1], "rb").read())
    body, cap = rebuild_openai(request, {"max_tokens_cap": 4096, "default_max_tokens": 1024})
    findings = scan_and_redact_body(body)[1]
    print(json.dumps({"allowed": True, "fields": sorted(request), "max_tokens": cap, "dlp_findings": len(findings)}))
except Exception as exc:
    print(json.dumps({"allowed": False, "error": type(exc).__name__, "detail": str(exc)[:300]}))
PY

echo "== workspace .env refusal"
probe dotenv
echo "evidence: $out"
