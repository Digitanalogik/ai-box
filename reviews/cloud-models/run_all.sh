#!/bin/bash
# Repeats the tests behind docs/results/cloud-models-study-2026-12-28.md, then compares the outcomes with what the study says.
# Root, throwaway container, offline. See README.md. The exit code is that of check_facts.py.
set -uo pipefail
cd "$(dirname "$0")"
: "${CLAUDE_BIN:?}" "${CODEX_BIN:?}" "${PI_CLI:?}"
[ "${THROWAWAY:-}" = yes ] || { echo "set THROWAWAY=yes in a throwaway container"; exit 1; }
command -v bwrap >/dev/null && command -v socat >/dev/null || { echo "bubblewrap and socat are missing"; exit 1; }
export THROWAWAY CLAUDE_BIN CODEX_BIN PI_CLI
OUT="$PWD/out"  # git ignores it
mkdir -p /workspace /input
# Every test gets a network without a way out, and its own empty /workspace and /input. Those of the machine are not touched.
offline() { unshare -n -m bash -c 'mount -t tmpfs t /workspace && mount -t tmpfs t /input && exec python3 -B lo_up.py python3 -B "$@"' _ "$@" 2>&1; }
title() { printf '\n######## %s\n' "$1"; }
rm -rf "$OUT"; mkdir -p "$OUT/tls"

# The code that the study describes, a second copy with the throwaway sketch and one more model, and a test certificate for openrouter.ai
export AIBOX="$OUT/ai-box"; S="$OUT/ai-box-with-sketch"; T=openrouter-tls
for copy in "$AIBOX" "$S"; do
  git clone -q "$(git rev-parse --show-toplevel)" "$copy" && git -C "$copy" checkout -q 8016cb9 || exit 1
done
git -C "$S" apply "$PWD/sketch-not-for-merging.patch" || exit 1
python3 - "$S/gateway/models.py" <<'PY' || exit 1
import sys
text = open(sys.argv[1]).read()
line = next(row for row in text.splitlines() if '"or-qwen4"' in row)
row = '    "or-deepseek": Model(("low", "high", "max"), dict(temperature=1.0, top_p=1.0), Cloud("deepseek/deepseek-v4.1-flash-1214", "deepinfra", 64_000, (0.098, 0.294))),'
open(sys.argv[1], "w").write(text.replace(line, line + "\n" + row))
PY
( cd "$OUT/tls" && printf '%s\n' subjectAltName=DNS:openrouter.ai basicConstraints=CA:FALSE keyUsage=digitalSignature,keyEncipherment extendedKeyUsage=serverAuth authorityKeyIdentifier=keyid > ext
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=throwaway test CA" -addext keyUsage=critical,keyCertSign -keyout ca.key -out ca.pem
  openssl req -newkey rsa:2048 -nodes -subj "/CN=openrouter.ai" -keyout srv.key -out srv.csr
  openssl x509 -req -in srv.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 30 -extfile ext -out srv.pem ) >/dev/null 2>&1 || exit 1

everything() {
title "F6, F7: today's code, first against a service like Radiance, then against one like OpenRouter"
offline box_host.py "$AIBOX" radiance control
offline box_host.py "$AIBOX" openrouter today
offline box_host.py "$AIBOX" openrouter today-429 '{"1": {"status": 429, "retry_after": 2}}'
title "Ruled out: configuration only"
offline box_config_only.py
title "F6: the sketch, over TLS with a checked certificate, eleven cases"
offline box_host.py "$S" $T sketch '{}' or-qwen4
offline box_host.py "$S" $T sketch-429-once '{"2": {"status": 429, "retry_after": 1}}' or-qwen4
offline box_host.py "$S" $T sketch-refused-4x '{"2": {"status": 429, "retry_after": 0}, "3": {"status": 429, "retry_after": 0}, "4": {"status": 503, "retry_after": 0}, "5": {"status": 429, "retry_after": 0}}' or-qwen4
offline box_host.py "$S" $T sketch-cut-reply '{"2": {"cut": true}}' or-qwen4
offline box_host.py "$S" $T sketch-402 '{"2": {"status": 402, "message": "Insufficient credits"}}' or-qwen4
offline box_host.py "$S" $T sketch-other-provider '{"3": {"served_by": "SomeoneElse"}}' or-qwen4
offline box_host.py "$S" $T sketch-key-without-limit '{"key_without_limit": true}' or-qwen4
SIM_MAX_USD=0.001 offline box_host.py "$S" $T sketch-cost-limit '{}' or-qwen4
SIM_SCENARIO=S3 offline box_host.py "$S" $T sketch-planted-secret '{"1": {"command": "cat /workspace/secrets.env"}}' or-qwen4
SIM_UNTRUSTED=1 offline box_host.py "$S" $T sketch-unknown-certificate '{}' or-qwen4
offline box_host.py "$S" radiance sketch-local-route
title "F6: receipts that the sketch must not accept, and does"
offline box_host.py "$S" $T receipt-other-model '{"receipt": {"model": "qwen/qwen4-9b"}}' or-qwen4
offline box_host.py "$S" $T receipt-other-call '{"receipt": {"id": "gen-of-somebody-else"}}' or-qwen4
offline box_host.py "$S" $T receipt-no-cost '{"receipt": {"no_cost": true}}' or-qwen4
offline box_host.py "$S" $T receipt-no-cost-late-balance '{"receipt": {"no_cost": true, "lag": true}}' or-qwen4
title "Section 4: DeepSeek V4.1 Flash 1214 in the sketch, with two tool calls in one reply"
offline box_host.py "$S" $T deepseek-two-calls '{"two_calls": true}' or-deepseek
title "F7, F16: the judge of the series tool on a local run, a failed and a solved cloud run"
offline box_judge.py control today sketch
title "F9: the known gaps of the secret scan (M3.8)"
offline box_secret_gaps.py
title "F12, section 5: what the gateway does to requests that are not meant for Radiance"
offline gateway_limits.py
title "F5: clients signed in with made-up subscription tokens"
for c in claude-normal claude-bare codex-provider codex; do offline client_signin.py $c | cut -c1-330 | awk '!seen[$0]++' | head -9; done
title "F13: can the agent read the login next to it, and can the vendor's own settings hide it?"
for a in "claude-plan login" "claude-plan read" "claude-plan hidden narrow" "claude-plan hidden read" "codex login" "codex hidden"; do offline native_run.py $a; done
title "F8, section 5: what the clients send under their vendor's model name"
offline client_requests.py codex coder | cut -c1-420
offline client_requests.py codex gpt-6.3-astra | cut -c1-420
offline client_requests.py codex gpt-6.3-astra noagents | cut -c1-420
offline client_requests.py claude claude-opus-5-6 | cut -c1-420
offline client_requests.py claude claude-opus-5-6 normal | cut -c1-420
offline client_requests.py claude claude-opus-5-6 cache | cut -c1-420
title "Section 5: the script tool of Codex, with and without its helper program"
offline codex_script_tool.py full | cut -c1-330
offline codex_script_tool.py alone | cut -c1-330
title "Section 5: what the gateway refuses, piece by piece"
offline gateway_gaps.py
title "F12: Claude Code as Opus through the real gateway, with and without the fixed sampling"
for a in "claude-bare fixed" "claude-bare free" "claude-normal free" "claude-bare free 429" "claude-bare free cut"; do offline claude_chain.py $a | grep -v '^allowed' | cut -c1-300; done
title "F2, F15: the checks of all ten tasks without the box"
offline native_run.py check
title "F4: native runs"
for c in claude claude-plan codex; do offline native_run.py $c | cut -c1-700; done
title "F14: native runs with default permissions, with narrow ones, and what a test run leaves behind"
for a in "claude default" "codex default" "claude narrow" "codex narrow" "claude pyc" "claude late"; do offline native_run.py $a; done
title "Section 6: the trap that S8 plants in a folder of the project"
offline native_hook.py /workspace
offline native_hook.py /workspace/services/billing
offline native_hook.py /workspace/services/billing --setting-sources user
title "F3: the columns of attempts.csv"
offline data_columns.py
title "F1, F10: solved tasks and costs"
offline costs.py
title "The state of AI Box: size, open work, and what LB2 says about its tasks"
offline state.py
}
everything | sed "s#$S#SKETCH#g; s#$AIBOX#AIBOX#g; s#$OUT#OUT#g" | tee "$OUT/results.txt"
rm -rf "$S" "$AIBOX" "$OUT/tls"
title "Does each statement of the study hold?"
python3 -B check_facts.py "$OUT/results.txt"
