"""Disposable filesystem materializer (zero Git worktrees, zero .git metadata, strict file-type guard).

Rules (§9 of Kite's build brief):
- Reads pinned commit/tree objects directly from bare repos and validates exact tree OID equality.
- Supports regular (100644) and executable (100755) files ONLY.
- Rejects unsafe relative paths and explicitly returns UNRESOLVED_UNSUPPORTED_FILE_TYPE for symlinks (120000)
  or submodules/gitlinks (160000) — never silently omits them.
- Refuses uncaptured dirty inputs explicitly with UNRESOLVED_UNCAPTURED_INPUT.
- Produces complete before/after file inventories (rel_path, mode, size, sha256) and cleanly destroys directories.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any, Dict, Mapping, Optional

from .object_store import BareRepo, validate_rel_path
from .records import ALLOWED_FILE_MODES, sha256_bytes, sha256_file


class MaterializationError(RuntimeError):
    """Structured failure distinguishing REFUSE vs UNRESOLVED during materialization."""

    def __init__(self, verdict: str, code: str, message: str) -> None:
        super().__init__(f"{verdict}:{code}: {message}")
        self.verdict = verdict
        self.code = code
        self.message = message


@dataclass
class MaterializedWorld:
    root_dir: Path
    repo_dirs: Dict[str, Path]
    source_inventory_before: Dict[str, Dict[str, Any]]
    worktrees_used: int = 0

    def snapshot_inventory(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for repo_id, rdir in sorted(self.repo_dirs.items()):
            out[repo_id] = inventory_directory(rdir)
        return out

    def destroy(self) -> bool:
        if self.root_dir.exists():
            shutil.rmtree(self.root_dir)
        return not self.root_dir.exists()


def inventory_directory(base_dir: Path) -> Dict[str, Any]:
    files: Dict[str, Dict[str, Any]] = {}
    if base_dir.exists():
        for p in sorted(base_dir.rglob("*")):
            if p.is_symlink():
                raise MaterializationError(
                    "UNRESOLVED",
                    "UNRESOLVED_UNSUPPORTED_FILE_TYPE",
                    f"Symlink encountered in materialized directory: {p}",
                )
            if p.is_file():
                rel = p.relative_to(base_dir).as_posix()
                st = p.stat()
                mode = "100755" if (st.st_mode & 0o111) else "100644"
                files[rel] = {
                    "mode": mode,
                    "bytes": str(st.st_size),
                    "sha256": sha256_file(p),
                }
    return {
        "file_count": str(len(files)),
        "files": files,
    }


def materialize_repo_commit(
    repo: BareRepo,
    *,
    commit_oid: str,
    expected_tree_oid: str,
    target_dir: Path,
) -> Dict[str, Any]:
    if not repo.cat_file_exists(commit_oid):
        raise MaterializationError(
            "UNRESOLVED",
            "UNRESOLVED_MISSING_SOURCE_OBJECT",
            f"Commit {commit_oid} not present in bare store {repo.repo_id}",
        )
    actual_tree = repo.read_commit_tree(commit_oid)
    if actual_tree != expected_tree_oid:
        raise MaterializationError(
            "REFUSE",
            "REFUSE_TREE_OID_MISMATCH",
            f"Repo {repo.repo_id} commit {commit_oid} tree {actual_tree} != expected {expected_tree_oid}",
        )

    entries = repo.list_tree_entries(actual_tree)
    target_dir.mkdir(parents=True, exist_ok=True)
    files_meta: Dict[str, Dict[str, Any]] = {}

    for entry in entries:
        if entry.mode == "120000":
            raise MaterializationError(
                "UNRESOLVED",
                "UNRESOLVED_UNSUPPORTED_FILE_TYPE",
                f"Symlink entry {entry.path!r} (mode 120000) in {repo.repo_id} is unsupported in R1-R4",
            )
        if entry.mode == "160000" or entry.obj_type == "commit":
            raise MaterializationError(
                "UNRESOLVED",
                "UNRESOLVED_UNSUPPORTED_FILE_TYPE",
                f"Submodule/gitlink entry {entry.path!r} (mode {entry.mode}) in {repo.repo_id} is unsupported in R1-R4",
            )
        if entry.obj_type != "blob" or entry.mode not in ALLOWED_FILE_MODES:
            raise MaterializationError(
                "UNRESOLVED",
                "UNRESOLVED_UNSUPPORTED_FILE_TYPE",
                f"Unsupported Git entry {entry.path!r} (mode={entry.mode}, type={entry.obj_type})",
            )

        clean_rel = validate_rel_path(entry.path)
        dest = (target_dir / clean_rel).resolve()
        if not str(dest).startswith(str(target_dir.resolve()) + os.sep):
            raise MaterializationError("REFUSE", "REFUSE_UNSAFE_PATH", f"Path escapes target dir: {entry.path!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        blob = repo.read_blob(entry.oid)
        dest.write_bytes(blob)
        os.chmod(dest, 0o755 if entry.mode == "100755" else 0o644)
        files_meta[clean_rel] = {
            "mode": entry.mode,
            "git_blob_oid": entry.oid,
            "bytes": str(len(blob)),
            "sha256": sha256_bytes(blob),
        }

    # Explicitly confirm zero .git directory inside disposable embodiment
    if (target_dir / ".git").exists():
        raise MaterializationError("REFUSE", "REFUSE_UNEXPECTED_GIT_DIR", f".git present in {target_dir}")

    return {
        "repo_id": repo.repo_id,
        "commit_oid": commit_oid,
        "tree_oid": actual_tree,
        "file_count": str(len(files_meta)),
        "files": files_meta,
    }


def materialize_world(
    world_manifest: Mapping[str, Any],
    repo_registry: Mapping[str, BareRepo],
    *,
    scratch_parent: Optional[Path] = None,
    dirty_uncaptured_inputs: Optional[Mapping[str, Any]] = None,
) -> MaterializedWorld:
    """Materialize every pinned repository in WorldManifest into a fresh disposable directory."""
    if dirty_uncaptured_inputs:
        raise MaterializationError(
            "UNRESOLVED",
            "UNRESOLVED_UNCAPTURED_INPUT",
            f"Uncaptured dirty inputs cannot be materialized without exact captured Git objects: {sorted(dirty_uncaptured_inputs.keys())}",
        )

    if scratch_parent is not None:
        scratch_parent.mkdir(parents=True, exist_ok=True)
    root_dir = Path(tempfile.mkdtemp(prefix="continuity-exec-", dir=str(scratch_parent) if scratch_parent else None)).resolve()

    repo_dirs: Dict[str, Path] = {}
    inventories: Dict[str, Dict[str, Any]] = {}
    try:
        for repo_spec in world_manifest["repositories"]:
            rid = str(repo_spec["repo_id"])
            repo = repo_registry.get(rid)
            if repo is None:
                raise MaterializationError(
                    "UNRESOLVED",
                    "UNRESOLVED_MISSING_REPO_STORE",
                    f"Logical repo_id {rid!r} is not registered in receiver custody",
                )
            if repo.detected_object_format() != str(repo_spec["object_format"]):
                raise MaterializationError(
                    "REFUSE",
                    "REFUSE_OBJECT_FORMAT_MISMATCH",
                    f"Repo {rid} format {repo.detected_object_format()} != manifest {repo_spec['object_format']}",
                )
            rdir = root_dir / "src" / rid
            inv = materialize_repo_commit(
                repo,
                commit_oid=str(repo_spec["commit_oid"]),
                expected_tree_oid=str(repo_spec["tree_oid"]),
                target_dir=rdir,
            )
            repo_dirs[rid] = rdir
            inventories[rid] = inv
    except Exception:
        if root_dir.exists():
            shutil.rmtree(root_dir)
        raise

    return MaterializedWorld(
        root_dir=root_dir,
        repo_dirs=repo_dirs,
        source_inventory_before=inventories,
        worktrees_used=0,
    )
