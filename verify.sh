#!/usr/bin/env bash
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

if [ -n "${CONTINUITY_PYTHON:-}" ]; then
  PYTHON_BIN="$CONTINUITY_PYTHON"
elif [ -x "$ROOT/.toolchain/bin/python3" ]; then
  PYTHON_BIN="$ROOT/.toolchain/bin/python3"
elif command -v python3.12 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.12)"
elif command -v python3.11 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.11)"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  fail "Python 3.11+ not found. On macOS run ./scripts/bootstrap_macos.sh first."
fi

"$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
  || fail "Python 3.11+ required; $PYTHON_BIN is too old. On macOS run ./scripts/bootstrap_macos.sh first."
export CONTINUITY_PYTHON="$PYTHON_BIN"

if [ -d "$ROOT/.toolchain/ms-playwright" ] && [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  export PLAYWRIGHT_BROWSERS_PATH="$ROOT/.toolchain/ms-playwright"
fi
if [ ! -d "$ROOT/node_modules/playwright" ] && [ -z "${PLAYWRIGHT_MODULE:-}" ]; then
  fail "Playwright is not installed. On macOS run ./scripts/bootstrap_macos.sh first; elsewhere run npm ci and npx playwright install chromium."
fi
command -v node >/dev/null 2>&1 || fail "node is required for the C17 browser court. On macOS run ./scripts/bootstrap_macos.sh first."

WORK_TMP="$(mktemp -d /tmp/continuity-verify-XXXXXX)"
cleanup() {
  rm -rf "$WORK_TMP"
}
trap cleanup EXIT

echo "=== 1. Court Suite 1: Python C01-C18, Canonical Serialization & CLI Families ==="
"$PYTHON_BIN" -B -m unittest discover -s tests -p "test_*.py" -v

echo "=== 2. Authoritative 18-Court Run + Cold Receiver & Handoff Package Generation ==="
SUITE_RAW="$WORK_TMP/suite_raw.json"
"$PYTHON_BIN" -B -m continuity.cli court run --run-root "$WORK_TMP/court_run" --out "$SUITE_RAW"

mkdir -p "$ROOT/handoff"
cp "$WORK_TMP/court_run/handoff_only/transfer_package.tar.gz" "$ROOT/handoff/transfer_package.tar.gz"
cp "$WORK_TMP/court_run/transfer_package/transfer_package.tar.gz.sha256" "$ROOT/handoff/transfer_package.tar.gz.sha256"
cp "$WORK_TMP/court_run/transfer_package/transfer_manifest.json" "$ROOT/handoff/transfer_manifest.json"
cp "$WORK_TMP/court_run/handoff_only/expected_population.json" "$ROOT/handoff/expected_population.json"
if command -v shasum >/dev/null 2>&1; then
  (cd "$ROOT/handoff" && shasum -a 256 -c transfer_package.tar.gz.sha256)
else
  (cd "$ROOT/handoff" && sha256sum -c transfer_package.tar.gz.sha256)
fi

echo "=== 3. Court Suite 2: Live Headless Chromium Morning-After Viewer (C17 + 2-Tab Zero-Bleed + WCAG) ==="
BROWSER_RES="$WORK_TMP/browser_c17.json"
CONTINUITY_RECEIVER_ROOT="$WORK_TMP/court_run/cold_receiver" \
CONTINUITY_SUITE_RECEIPT="$SUITE_RAW" \
CONTINUITY_BROWSER_RESULT_OUT="$BROWSER_RES" \
node tests/test_viewer_playwright.mjs

echo "=== 4. Generate STATUS.md & receipts/run_receipt.json From Observed Evidence ==="
"$PYTHON_BIN" -B scripts/generate_status.py \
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
if [ -x /usr/bin/sandbox-exec ]; then
  echo "ALL EXHIBIT-PROJECT-CONTINUITY-V2 COURTS GREEN"
else
  echo "NON-MACOS VERIFICATION COMPLETE: C01-C15/C17-C18 ran; C16 and qualified confinement remain honestly UNRESOLVED without macOS Seatbelt"
fi
