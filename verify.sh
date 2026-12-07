#!/usr/bin/env bash
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# Resolve Playwright & Chromium (reuse local sibling installation when env vars unset)
if [ -z "${PLAYWRIGHT_MODULE:-}" ] && [ -f "/Users/kevinvan/Documents/Codex/2026-10-08/task-18/node_modules/playwright/index.mjs" ]; then
  export PLAYWRIGHT_MODULE="/Users/kevinvan/Documents/Codex/2026-10-08/task-18/node_modules/playwright/index.mjs"
fi
if [ -z "${PLAYWRIGHT_CHROMIUM_EXECUTABLE:-}" ] && [ -f "/Users/kevinvan/Library/Caches/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-mac-arm64/chrome-headless-shell" ]; then
  export PLAYWRIGHT_CHROMIUM_EXECUTABLE="/Users/kevinvan/Library/Caches/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-mac-arm64/chrome-headless-shell"
fi

WORK_TMP="$(mktemp -d /tmp/continuity-verify-XXXXXX)"
cleanup() {
  rm -rf "$WORK_TMP"
}
trap cleanup EXIT

echo "=== 1. Court Suite 1: Python C01-C18, Canonical Serialization & CLI Families ==="
python3 -B -m unittest discover -s tests -p "test_*.py" -v

echo "=== 2. Authoritative 18-Court Run + Cold Receiver & Handoff Package Generation ==="
SUITE_RAW="$WORK_TMP/suite_raw.json"
python3 -B -m continuity.cli court run --run-root "$WORK_TMP/court_run" --out "$SUITE_RAW"

mkdir -p "$ROOT/handoff"
cp "$WORK_TMP/court_run/handoff_only/transfer_package.tar.gz" "$ROOT/handoff/transfer_package.tar.gz"
cp "$WORK_TMP/court_run/transfer_package/transfer_package.tar.gz.sha256" "$ROOT/handoff/transfer_package.tar.gz.sha256"
cp "$WORK_TMP/court_run/transfer_package/transfer_manifest.json" "$ROOT/handoff/transfer_manifest.json"
cp "$WORK_TMP/court_run/handoff_only/expected_population.json" "$ROOT/handoff/expected_population.json"
(cd "$ROOT/handoff" && shasum -a 256 -c transfer_package.tar.gz.sha256)

echo "=== 3. Court Suite 2: Live Headless Chromium Morning-After Viewer (C17 + 2-Tab Zero-Bleed + WCAG) ==="
BROWSER_RES="$WORK_TMP/browser_c17.json"
CONTINUITY_RECEIVER_ROOT="$WORK_TMP/court_run/cold_receiver" \
CONTINUITY_SUITE_RECEIPT="$SUITE_RAW" \
CONTINUITY_BROWSER_RESULT_OUT="$BROWSER_RES" \
node tests/test_viewer_playwright.mjs

echo "=== 4. Generate STATUS.md & receipts/run_receipt.json From Observed Evidence ==="
python3 -B scripts/generate_status.py \
  --suite-in "$SUITE_RAW" \
  --browser-in "$BROWSER_RES" \
  --handoff-dir "$ROOT/handoff" \
  --receipt-out "$ROOT/receipts/run_receipt.json" \
  --status-out "$ROOT/STATUS.md"

echo "=== 5. Zero-Bytecode Hygiene Check ==="
PYC_COUNT="$(find "$ROOT" -name '*.pyc' -o -name '__pycache__' | wc -l | tr -d ' ')"
if [ "$PYC_COUNT" != "0" ]; then
  echo "FAIL Found Python bytecode artifacts ($PYC_COUNT)"
  exit 1
fi
echo "PASS Zero Python bytecode artifacts"
echo "ALL EXHIBIT-PROJECT-CONTINUITY COURTS GREEN"
