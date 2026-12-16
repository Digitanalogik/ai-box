#!/usr/bin/env bash
# Read-only evidence refresh for docs/audit. Prints pinned facts to stdout; writes nothing.
# Run from anywhere inside the repo: bash docs/audit/tools/refresh_evidence.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
echo "== SHAs =="
git rev-parse HEAD master
for b in feat/m4-stage2-gateway feat/m3-benchmark-runner; do
  if git rev-parse --verify -q "$b" >/dev/null; then git rev-parse "$b"; else echo "$b: (merged/deleted)"; fi
done
echo "== Tier-1 (expect OK, 548 tests / 8 skipped on master) =="
python3 -B -m unittest discover -s tests 2>&1 | tail -3
echo "== Gated Tier-2 targets (NOT run here) =="
grep -n 'SANDBOX_RUN_DOCKER_TESTS' Makefile
grep -n 'M41_TEST_DSN' tests/test_postgres_store.py | head -2
echo "== Preflight (expect blocked, exit 2) =="
python3 -B -m tools.runsc_preflight 2>&1 | tail -2 || true
echo "== Pin file (expect empty version/sha = fail closed) =="
cat sensor/gvisor/pinned.json
echo "== 3-dot diffs vs master =="
for b in feat/m4-stage2-gateway feat/m3-benchmark-runner; do
  if git rev-parse --verify -q "$b" >/dev/null; then
    echo "-- $b"
    git --no-pager diff --stat "master...$b" | tail -1
  fi
done
echo "== Dependencies =="
cat requirements.txt
