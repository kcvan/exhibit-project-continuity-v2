#!/usr/bin/env bash
# Grade C2 isolated container cold-replay runner (requires Docker daemon running).
# Mounts ONLY the exported handoff archive read-only, runs with --network=none, and writes the C2 report.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <path/to/transfer_package.tar.gz> <expected_archive_sha256> [out_dir]" >&2
  exit 1
fi

ARCHIVE_PATH="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
ARCHIVE_SHA="$2"
OUT_DIR="${3:-$(mktemp -d /tmp/continuity-c2-XXXXXX)}"
mkdir -p "$OUT_DIR"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

docker build -t exhibit-project-continuity-c2:latest "$REPO_ROOT"
docker run --rm \
  --network=none \
  -v "$ARCHIVE_PATH:/handoff/transfer_package.tar.gz:ro" \
  -v "$OUT_DIR:/out:rw" \
  exhibit-project-continuity-c2:latest \
  _cold-worker \
  --archive /handoff/transfer_package.tar.gz \
  --archive-sha256 "$ARCHIVE_SHA" \
  --receiver-root /tmp/c2_receiver \
  --report-out /out/c2_cold_report.json \
  --cold-grade C2

echo "C2 isolated container cold replay finished: $OUT_DIR/c2_cold_report.json"
