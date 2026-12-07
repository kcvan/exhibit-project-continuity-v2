#!/usr/bin/env bash
# Bootstrap the self-encapsulated macOS host toolchain for exhibit-project-continuity-v2.
# Idempotent: safe to re-run after OS, Xcode, Homebrew, or rustup updates.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TOOLCHAIN_DIR="$REPO_ROOT/.toolchain"
TOOLCHAIN_BIN="$TOOLCHAIN_DIR/bin"
mkdir -p "$TOOLCHAIN_BIN"

log() { printf 'bootstrap: %s\n' "$*"; }
fail() { printf 'bootstrap: ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "this bootstrap is macOS-specific; on Linux install Python 3.11+, Git 2.38+, and rustc 1.96.1, then run the documented commands"

cd "$REPO_ROOT"

find_brew() {
  if command -v brew >/dev/null 2>&1; then
    command -v brew
  elif [ -x /opt/homebrew/bin/brew ]; then
    printf '%s\n' /opt/homebrew/bin/brew
  elif [ -x /usr/local/bin/brew ]; then
    printf '%s\n' /usr/local/bin/brew
  else
    return 1
  fi
}

if ! BREW_BIN="$(find_brew)"; then
  log "Homebrew not found; starting the standard noninteractive Homebrew installer"
  NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  BREW_BIN="$(find_brew)" || fail "Homebrew installation completed but brew was not found in a standard prefix"
fi

eval "$("$BREW_BIN" shellenv)"
BREW_PREFIX="$("$BREW_BIN" --prefix)"
export PATH="$BREW_PREFIX/bin:$PATH"
log "using Homebrew at $BREW_PREFIX"

brew_install_missing() {
  local formula="$1"
  if ! "$BREW_BIN" list --versions "$formula" >/dev/null 2>&1; then
    log "installing Homebrew formula $formula"
    "$BREW_BIN" install "$formula"
  else
    log "Homebrew formula $formula already installed"
  fi
}

brew_install_missing git
brew_install_missing python@3.12
brew_install_missing rustup
brew_install_missing node

GIT_BIN="$BREW_PREFIX/bin/git"
[ -x "$GIT_BIN" ] || fail "real Homebrew git missing at $GIT_BIN"

PY_FORMULA_PREFIX="$("$BREW_BIN" --prefix python@3.12 2>/dev/null || true)"
PYTHON_BIN=""
for candidate in "$PY_FORMULA_PREFIX/bin/python3.12" "$BREW_PREFIX/bin/python3.12"; do
  if [ -x "$candidate" ]; then
    PYTHON_BIN="$candidate"
    break
  fi
done
[ -n "$PYTHON_BIN" ] || fail "python3.12 missing after installing python@3.12"
"$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || fail "python at $PYTHON_BIN is older than 3.11"

# Xcode or the Command Line Tools are required for the linker.  xcrun -f returns
# the real clang binary, not the /usr/bin/cc xcode-select trampoline.
if ! CLANG_BIN="$(xcrun -f clang 2>/dev/null)" || [ ! -x "$CLANG_BIN" ]; then
  log "no usable clang found; requesting Apple's Command Line Tools installer"
  xcode-select --install >/dev/null 2>&1 || true
  for _ in $(seq 1 180); do
    if CLANG_BIN="$(xcrun -f clang 2>/dev/null)" && [ -x "$CLANG_BIN" ]; then
      break
    fi
    sleep 10
  done
fi
[ -n "${CLANG_BIN:-}" ] && [ -x "$CLANG_BIN" ] || fail "clang is still unavailable; finish the Apple developer-tools installer and re-run this script"

SDK_PATH="$(xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)"
[ -n "$SDK_PATH" ] && [ -d "$SDK_PATH" ] || fail "macOS SDK path unavailable through xcrun"

RUSTUP_BIN="$BREW_PREFIX/bin/rustup"
[ -x "$RUSTUP_BIN" ] || RUSTUP_BIN="$(command -v rustup || true)"
[ -n "$RUSTUP_BIN" ] || fail "rustup missing after installing rustup"

case "$(uname -m)" in
  arm64) RUST_HOST="aarch64-apple-darwin" ;;
  x86_64) RUST_HOST="x86_64-apple-darwin" ;;
  *) fail "unsupported macOS architecture $(uname -m)" ;;
esac
RUST_TOOLCHAIN="1.96.1-$RUST_HOST"
if ! "$RUSTUP_BIN" toolchain list | grep -q "^$RUST_TOOLCHAIN"; then
  log "installing pinned Rust toolchain $RUST_TOOLCHAIN"
  "$RUSTUP_BIN" toolchain install 1.96.1 --profile minimal
else
  log "pinned Rust toolchain $RUST_TOOLCHAIN already installed"
fi
RUSTC_BIN="$("$RUSTUP_BIN" which --toolchain 1.96.1 rustc 2>/dev/null || true)"
[ -n "$RUSTC_BIN" ] && [ -x "$RUSTC_BIN" ] || fail "real rustc missing for pinned toolchain $RUST_TOOLCHAIN"

log "linking repo-local toolchain shims in .toolchain/bin"
rm -f "$TOOLCHAIN_BIN/git" "$TOOLCHAIN_BIN/python3" "$TOOLCHAIN_BIN/python3.12" "$TOOLCHAIN_BIN/rustc" "$TOOLCHAIN_BIN/clang" "$TOOLCHAIN_BIN/cc"
ln -s "$GIT_BIN" "$TOOLCHAIN_BIN/git"
ln -s "$PYTHON_BIN" "$TOOLCHAIN_BIN/python3"
ln -s "$PYTHON_BIN" "$TOOLCHAIN_BIN/python3.12"
ln -s "$RUSTC_BIN" "$TOOLCHAIN_BIN/rustc"
ln -s "$CLANG_BIN" "$TOOLCHAIN_BIN/clang"
ln -s "$CLANG_BIN" "$TOOLCHAIN_BIN/cc"

# Prime xcrun's per-user cache outside confinement.  The sandbox still narrowly
# permits xcrun_db writes because cache entries can be refreshed during linking,
# but priming means a cold machine does not depend on broader Xcode plug-in cache writes.
log "priming xcrun and clang lookup caches outside the sandbox"
xcrun --sdk macosx --show-sdk-path >/dev/null
xcrun --sdk macosx -f clang >/dev/null
xcrun --sdk "$SDK_PATH" -f clang >/dev/null
env SDKROOT="$SDK_PATH" xcrun -f clang >/dev/null
if [ -x /Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild ]; then
  /Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild -sdk "$SDK_PATH" -find clang >/dev/null 2>&1 || true
fi
PRIME_DIR="$(mktemp -d "$TOOLCHAIN_DIR/prime-cc.XXXXXX")"
printf 'int main(void){return 0;}\n' > "$PRIME_DIR/prime.c"
env SDKROOT="$SDK_PATH" /usr/bin/cc "$PRIME_DIR/prime.c" -o "$PRIME_DIR/prime" >/dev/null 2>&1 || true
rm -rf "$PRIME_DIR"

NODE_BIN="$BREW_PREFIX/bin/node"
NPM_BIN="$BREW_PREFIX/bin/npm"
NPX_BIN="$BREW_PREFIX/bin/npx"
[ -x "$NODE_BIN" ] || fail "node missing after installing node"
[ -x "$NPM_BIN" ] || fail "npm missing after installing node"
[ -x "$NPX_BIN" ] || fail "npx missing after installing node"

export PLAYWRIGHT_BROWSERS_PATH="$TOOLCHAIN_DIR/ms-playwright"
log "installing pinned Playwright package and Chromium into repo-local .toolchain"
"$NPM_BIN" ci
"$NPX_BIN" playwright install chromium

log "running Seatbelt rustc smoke test through the narrow xcrun_db allowlist"
PYTHONPATH="$REPO_ROOT" TOOLCHAIN_BIN_ENV="$TOOLCHAIN_BIN" "$PYTHON_BIN" -B - <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from continuity.runner import build_seatbelt_write_confined_profile
from continuity.toolchain import continuity_search_path, resolve_rustc_bin

work = Path(tempfile.mkdtemp(prefix="continuity-bootstrap-smoke-")).resolve()
(tmp := work / "tmp").mkdir()
(out := work / "out").mkdir()
src = work / "hello.rs"
src.write_text('fn main() { println!("bootstrap-smoke"); }\n', encoding="utf-8")
profile = build_seatbelt_write_confined_profile(allowed_write_dirs=[out, tmp])
env = {
    "PATH": continuity_search_path(),
    "LC_ALL": "C",
    "HOME": "/nonexistent",
    "TMPDIR": str(tmp),
    "CARGO_NET_OFFLINE": "true",
    "NO_PROXY": "*",
}
res = subprocess.run(
    ["/usr/bin/sandbox-exec", "-p", profile, resolve_rustc_bin(), "--edition=2021", str(src), "-o", str(out / "hello")],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    env=env,
    close_fds=True,
    check=False,
)
if res.returncode != 0 or not (out / "hello").exists():
    sys.stderr.write(res.stderr.decode("utf-8", errors="replace"))
    raise SystemExit("sandboxed rustc smoke test failed")
PY

GIT_VERSION="$("$GIT_BIN" --version)"
PYTHON_VERSION="$("$PYTHON_BIN" --version 2>&1)"
RUSTC_VERSION="$("$RUSTC_BIN" --version)"
NODE_VERSION="$("$NODE_BIN" --version)"
cat > "$TOOLCHAIN_DIR/bootstrap_receipt.json" <<EOF
{
  "schema": "continuity-bootstrap-receipt.v1",
  "brew_prefix": "$BREW_PREFIX",
  "git": "$GIT_BIN",
  "git_version": "$GIT_VERSION",
  "python": "$PYTHON_BIN",
  "python_version": "$PYTHON_VERSION",
  "rustc": "$RUSTC_BIN",
  "rustc_version": "$RUSTC_VERSION",
  "clang": "$CLANG_BIN",
  "sdk_path": "$SDK_PATH",
  "node": "$NODE_BIN",
  "node_version": "$NODE_VERSION",
  "playwright_browsers_path": "$PLAYWRIGHT_BROWSERS_PATH"
}
EOF

log "bootstrap complete"
printf '\nNext command (full end-to-end ceremony):\n  cd %s && ./verify.sh\n' "$REPO_ROOT"
printf '\nCold replay only:\n  cd %s && .toolchain/bin/python3 -B -m continuity.cli demo cold-replay \\\n    --archive handoff/transfer_package.tar.gz \\\n    --archive-sha256 "$(awk '\''{print $1}'\'' handoff/transfer_package.tar.gz.sha256)" \\\n    --expected-population handoff/expected_population.json \\\n    --receiver-root /tmp/c3_receiver \\\n    --report-out /tmp/c3_cold_report.json \\\n    --cold-grade C3\n\n' "$REPO_ROOT"
