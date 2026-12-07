#!/usr/bin/env bash
# Grade C2 isolated container cold-replay runner (requires Docker daemon running).
# Mounts ONLY the exported handoff archive (+ optional expected_population.json) read-only,
# runs with --network=none, and writes the C2 report.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <path/to/transfer_package.tar.gz> <expected_archive_sha256> [expected_population.json] [out_dir]" >&2
  exit 1
fi

ARCHIVE_PATH="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
ARCHIVE_SHA="$2"
EXP_POP_ARG="${3:-}"
OUT_DIR="${4:-$(mktemp -d /tmp/continuity-c2-XXXXXX)}"
mkdir -p "$OUT_DIR"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

EXTRA_MOUNTS=()
EXTRA_ARGS=()
if [ -n "$EXP_POP_ARG" ] && [ -f "$EXP_POP_ARG" ]; then
  EXP_POP_ABS="$(cd "$(dirname "$EXP_POP_ARG")" && pwd)/$(basename "$EXP_POP_ARG")"
  EXTRA_MOUNTS+=(-v "$EXP_POP_ABS:/handoff/expected_population.json:ro")
  EXTRA_ARGS+=(--expected-population /handoff/expected_population.json)
fi

docker build -t exhibit-project-continuity-v2-c2:latest "$REPO_ROOT"
docker run --rm \
  --network=none \
  -v "$ARCHIVE_PATH:/handoff/transfer_package.tar.gz:ro" \
  "${EXTRA_MOUNTS[@]}" \
  -v "$OUT_DIR:/out:rw" \
  exhibit-project-continuity-v2-c2:latest \
  _cold-worker \
  --archive /handoff/transfer_package.tar.gz \
  --archive-sha256 "$ARCHIVE_SHA" \
  "${EXTRA_ARGS[@]}" \
  --receiver-root /tmp/c2_receiver \
  --report-out /out/c2_cold_report.json \
  --cold-grade C2

echo "C2 isolated container cold replay finished: $OUT_DIR/c2_cold_report.json"
