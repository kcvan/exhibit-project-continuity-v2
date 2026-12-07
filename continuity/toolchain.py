"""Self-encapsulated host toolchain resolution for the continuity ceremony.

The cold worker intentionally starts with a tiny allowlisted environment.  These
helpers make the required tools explicit instead of depending on whichever git,
rustc, or cc shim happens to be visible on a stock macOS host.
"""

from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from typing import Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_TOOLCHAIN_BIN = REPO_ROOT / ".toolchain" / "bin"
REQUIRED_RUSTC_RELEASE = "1.96.1"
BOOTSTRAP_HINT = "Run ./scripts/bootstrap_macos.sh from the repository root, then retry."


def _executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def continuity_search_path() -> str:
    """Deterministic PATH used inside confined and clean worker processes."""
    entries = []
    for entry in (
        str(REPO_TOOLCHAIN_BIN),
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ):
        if entry not in entries:
            entries.append(entry)
    return ":".join(entries)


def _candidate_paths(name: str, extra: Sequence[Path] = ()) -> list[Path]:
    candidates: list[Path] = []
    for path in (
        REPO_TOOLCHAIN_BIN / name,
        *extra,
        Path("/opt/homebrew/bin") / name,
        Path("/usr/local/bin") / name,
    ):
        if path not in candidates:
            candidates.append(path)
    found = shutil.which(name)
    if found:
        found_path = Path(found)
        if found_path not in candidates:
            candidates.append(found_path)
    return candidates


def _resolve_executable(path: Path) -> Optional[str]:
    if not _executable_file(path):
        return None
    try:
        return str(path.resolve())
    except OSError:
        return str(path)


def is_macos_git_shim(path: Path) -> bool:
    """True for the /usr/bin/git xcode-select trampoline (not a usable cold git)."""
    if platform.system() != "Darwin":
        return False
    try:
        return path.resolve() == Path("/usr/bin/git").resolve()
    except OSError:
        return str(path) == "/usr/bin/git"


def resolve_git_bin() -> str:
    """Resolve a real Git binary, refusing macOS's xcode-select trampoline."""
    saw_shim = False
    for candidate in _candidate_paths("git"):
        resolved = _resolve_executable(candidate)
        if resolved is None:
            continue
        if is_macos_git_shim(Path(resolved)):
            saw_shim = True
            continue
        return resolved
    if saw_shim:
        raise RuntimeError(
            "Only the /usr/bin/git xcode-select trampoline was found. That shim invokes xcodebuild "
            "and is killed inside the ceremony's Seatbelt confinement. " + BOOTSTRAP_HINT
        )
    raise RuntimeError("No usable git executable found. " + BOOTSTRAP_HINT)


def _same_file(left: Path, right: Path) -> bool:
    try:
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def is_rustup_proxy(path: Path) -> bool:
    """Detect rustup proxy hardlinks/copies without executing them in confinement."""
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    resolved_text = str(resolved)
    if "/.rustup/toolchains/" in resolved_text:
        return False
    if "/.cargo/bin/" in resolved_text:
        return True

    rustup_candidates = [Path.home() / ".cargo" / "bin" / "rustup"]
    rustup_on_path = shutil.which("rustup")
    if rustup_on_path:
        rustup_candidates.append(Path(rustup_on_path))
    return any(_same_file(resolved, rustup) for rustup in rustup_candidates)


def _rustup_toolchain_rustcs() -> Tuple[Path, ...]:
    rustup_homes = []
    env_home = os.environ.get("RUSTUP_HOME")
    for home in (
        Path.home() / ".rustup",
        Path(env_home) if env_home else None,
        Path("/usr/local/rustup"),
    ):
        if home is not None and home not in rustup_homes:
            rustup_homes.append(home)

    candidates = []
    for home in rustup_homes:
        toolchains = home / "toolchains"
        candidates.extend(sorted(toolchains.glob(f"{REQUIRED_RUSTC_RELEASE}-*/bin/rustc")))
    return tuple(candidates)


def resolve_rustc_bin() -> str:
    """Resolve a real rustc binary, refusing rustup proxies inside confined execution."""
    saw_proxy = False
    for candidate in _candidate_paths("rustc", extra=_rustup_toolchain_rustcs()):
        resolved = _resolve_executable(candidate)
        if resolved is None:
            continue
        if is_rustup_proxy(Path(resolved)):
            saw_proxy = True
            continue
        return resolved
    if saw_proxy:
        raise RuntimeError(
            "Only a rustup rustc proxy was found. The proxy touches ~/.rustup and is killed inside "
            "Seatbelt confinement; the ceremony needs the real toolchain binary. " + BOOTSTRAP_HINT
        )
    raise RuntimeError("No usable rustc executable found. " + BOOTSTRAP_HINT)


def validate_rustc_release(release: str, rustc_bin: str) -> None:
    if release != REQUIRED_RUSTC_RELEASE:
        raise RuntimeError(
            f"Pinned rustc mismatch: required {REQUIRED_RUSTC_RELEASE}, observed {release} at {rustc_bin}. "
            + BOOTSTRAP_HINT
        )


def darwin_user_temp_dir() -> Optional[Path]:
    """Return the canonical per-user macOS T directory without trusting TMPDIR."""
    if platform.system() != "Darwin":
        return None
    res = subprocess.run(
        ["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        close_fds=True,
        check=False,
    )
    if res.returncode == 0:
        raw = res.stdout.decode("utf-8", errors="replace").strip()
        if raw:
            path = Path(raw).resolve()
            if path.name == "T" and path.exists():
                return path

    fallback = Path(tempfile.gettempdir()).resolve()
    if fallback.name == "T" and str(fallback).startswith("/private/var/folders/"):
        return fallback
    raise RuntimeError(
        "Could not determine the canonical per-user macOS temp directory needed for the narrow "
        "xcrun_db Seatbelt allowlist. " + BOOTSTRAP_HINT
    )


def xcrun_db_cache_regexes() -> Tuple[str, ...]:
    """Narrow write allowlist for xcrun_db and its atomic xcrun_db-XXXXXXXX temp files."""
    temp_dir = darwin_user_temp_dir()
    if temp_dir is None:
        return ()
    base = re.escape(str(temp_dir))
    # Seatbelt regexes do not support interval quantifiers such as {8}.
    eight_alnum = "[A-Za-z0-9]" * 8
    return (
        rf"^{base}/xcrun_db$",
        rf"^{base}/xcrun_db-{eight_alnum}$",
    )
