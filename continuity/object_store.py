"""Pure bare-Git sha256 object store plumbing (ZERO Git worktrees, ZERO persistent task checkouts).

Implements:
- Bare repository initialization with explicit object_format ('sha256', 64-hex OIDs)
- Deterministic blob / recursive tree / commit-tree construction directly in bare ODB
- Strict absence-checked ref creation (update-ref <ref> <oid> 0*64) and CAS updates
- Full tree inventory listing (exposing symlinks/submodules explicitly so materializer never silently drops them)
- Destructive fixture-only effective GC pruning (clears reflogs, runs gc --prune=now + prune --expire=now)
- Cold-receiver hygiene checks (zero alternates, shallow, promisor, producer remotes, or multi-link hardlinks)
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .records import (
    ALLOWED_FILE_MODES,
    RecordValidationError,
    canonical_json_bytes,
    parse_canonical_json_bytes,
    validate_oid,
    zero_oid,
)
from .toolchain import continuity_search_path, resolve_git_bin

DEFAULT_GIT_BIN = resolve_git_bin()


def _clean_git_env(extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    env = {
        "PATH": continuity_search_path(),
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }
    if extra:
        env.update(extra)
    return env


def validate_rel_path(rel_path: str) -> str:
    if type(rel_path) is not str or not rel_path:
        raise RecordValidationError("REFUSE_INVALID_PATH", f"Empty relative path: {rel_path!r}")
    if rel_path.startswith("/") or "\\" in rel_path or "\x00" in rel_path:
        raise RecordValidationError("REFUSE_UNSAFE_PATH", f"Unsafe path: {rel_path!r}")
    parts = rel_path.split("/")
    for part in parts:
        if part in ("", ".", "..", ".git"):
            raise RecordValidationError("REFUSE_UNSAFE_PATH", f"Disallowed path component in {rel_path!r}")
    return rel_path


def validate_ref_name(ref: str) -> str:
    if type(ref) is not str or not ref.startswith("refs/"):
        raise RecordValidationError("REFUSE_INVALID_REF", f"Ref must start with refs/: {ref!r}")
    if ".." in ref or "//" in ref or ref.endswith("/") or ref.endswith(".lock") or "@{" in ref:
        raise RecordValidationError("REFUSE_INVALID_REF", f"Malformed ref name: {ref!r}")
    if any(ch.isspace() or ord(ch) < 32 or ch in "~^:?*[\\" for ch in ref):
        raise RecordValidationError("REFUSE_INVALID_REF", f"Disallowed character in ref name: {ref!r}")
    return ref


@dataclass(frozen=True)
class TreeEntry:
    mode: str
    obj_type: str
    oid: str
    path: str


class BareRepo:
    """Thin, zero-worktree wrapper around a bare Git object store."""

    def __init__(
        self,
        path: Path,
        repo_id: str,
        *,
        object_format: str = "sha256",
        git_bin: str = DEFAULT_GIT_BIN,
    ) -> None:
        self.path = Path(path).resolve()
        self.repo_id = repo_id
        self.object_format = object_format
        self.git_bin = git_bin

    def _run(
        self,
        args: Sequence[str],
        *,
        input_bytes: Optional[bytes] = None,
        extra_env: Optional[Mapping[str, str]] = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        cmd = [self.git_bin, "-C", str(self.path), *args]
        return subprocess.run(
            cmd,
            input=input_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_clean_git_env(extra_env),
            check=check,
        )

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                self.git_bin,
                "init",
                "--bare",
                f"--object-format={self.object_format}",
                "--initial-branch=main",
                str(self.path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_clean_git_env(),
            check=True,
        )
        # Ensure reflogs stay disabled in bare custody stores so GC pruning tests real reachability
        self._run(["config", "core.logAllRefUpdates", "false"])
        self._run(["config", "gc.auto", "0"])

    def detected_object_format(self) -> str:
        res = self._run(["rev-parse", "--show-object-format"])
        return res.stdout.decode("utf-8").strip()

    def write_blob(self, data: bytes) -> str:
        res = self._run(["hash-object", "-w", "--stdin"], input_bytes=data)
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "blob_oid")

    def write_json_blob(self, obj: Any) -> str:
        return self.write_blob(canonical_json_bytes(obj))

    def read_blob(self, oid: str) -> bytes:
        validate_oid(oid, self.object_format, "blob_oid")
        res = self._run(["cat-file", "blob", oid])
        return res.stdout

    def read_json_blob(self, oid: str, *, require_exact_canonical: bool = True) -> Any:
        return parse_canonical_json_bytes(self.read_blob(oid), require_exact_canonical=require_exact_canonical)

    def cat_file_exists(self, oid: str) -> bool:
        validate_oid(oid, self.object_format, "oid")
        res = self._run(["cat-file", "-e", oid], check=False)
        return res.returncode == 0

    def write_tree(self, files: Mapping[str, Tuple[bytes, str]]) -> str:
        """Build nested Git tree directly in ODB from {rel_path: (bytes, mode)} without any worktree."""
        root: Dict[str, Any] = {}
        for rel_path, (content, mode) in files.items():
            clean = validate_rel_path(rel_path)
            if mode not in ALLOWED_FILE_MODES:
                raise RecordValidationError("REFUSE_UNSUPPORTED_MODE", f"Unsupported mode {mode!r} for {clean}")
            parts = clean.split("/")
            cur = root
            for part in parts[:-1]:
                nxt = cur.setdefault(part, {})
                if not isinstance(nxt, dict):
                    raise RecordValidationError("REFUSE_PATH_CONFLICT", f"File/dir conflict at {clean}")
                cur = nxt
            leaf = parts[-1]
            if leaf in cur:
                raise RecordValidationError("REFUSE_PATH_CONFLICT", f"Duplicate/conflicting entry at {clean}")
            cur[leaf] = (content, mode)
        return self._write_dir_node(root)

    def write_tree_with_raw_entries(
        self,
        files: Mapping[str, Tuple[bytes, str]],
        extra_raw_entries: Sequence[Tuple[str, str, str, str]] = (),
    ) -> str:
        """Build a tree optionally including unsupported Git modes (e.g. 120000 symlink) strictly for negative tests."""
        root: Dict[str, Any] = {}
        for rel_path, (content, mode) in files.items():
            clean = validate_rel_path(rel_path)
            parts = clean.split("/")
            cur = root
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = ("file", content, mode)
        for mode, obj_type, oid, rel_path in extra_raw_entries:
            clean = validate_rel_path(rel_path)
            parts = clean.split("/")
            cur = root
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = ("raw", mode, obj_type, oid)
        return self._write_mixed_node(root)

    def _write_mixed_node(self, node: Dict[str, Any]) -> str:
        lines: List[bytes] = []
        for name in sorted(node.keys()):
            val = node[name]
            if isinstance(val, dict):
                sub_oid = self._write_mixed_node(val)
                lines.append(f"040000 tree {sub_oid}\t{name}\n".encode("utf-8"))
            elif val[0] == "file":
                _, content, mode = val
                blob_oid = self.write_blob(content)
                lines.append(f"{mode} blob {blob_oid}\t{name}\n".encode("utf-8"))
            else:
                _, mode, obj_type, oid = val
                lines.append(f"{mode} {obj_type} {oid}\t{name}\n".encode("utf-8"))
        res = self._run(["mktree"], input_bytes=b"".join(lines))
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "tree_oid")

    def _write_dir_node(self, node: Dict[str, Any]) -> str:
        lines: List[bytes] = []
        for name in sorted(node.keys()):
            val = node[name]
            if isinstance(val, dict):
                sub_oid = self._write_dir_node(val)
                lines.append(f"040000 tree {sub_oid}\t{name}\n".encode("utf-8"))
            else:
                content, mode = val
                blob_oid = self.write_blob(content)
                lines.append(f"{mode} blob {blob_oid}\t{name}\n".encode("utf-8"))
        res = self._run(["mktree"], input_bytes=b"".join(lines))
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "tree_oid")

    def commit_tree(
        self,
        tree_oid: str,
        message: str,
        *,
        parents: Sequence[str] = (),
        author_name: str = "Synthetic Fixture",
        author_email: str = "fixture@continuity.local",
        timestamp: str = "2026-12-06T22:00:00Z",
    ) -> str:
        validate_oid(tree_oid, self.object_format, "tree_oid")
        args = ["commit-tree", tree_oid]
        for p in parents:
            validate_oid(p, self.object_format, "parent_oid")
            args.extend(["-p", p])
        args.extend(["-m", message])
        res = self._run(
            args,
            extra_env={
                "GIT_AUTHOR_NAME": author_name,
                "GIT_AUTHOR_EMAIL": author_email,
                "GIT_AUTHOR_DATE": timestamp,
                "GIT_COMMITTER_NAME": author_name,
                "GIT_COMMITTER_EMAIL": author_email,
                "GIT_COMMITTER_DATE": timestamp,
            },
        )
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "commit_oid")

    def commit_files(
        self,
        files: Mapping[str, Tuple[bytes, str]],
        message: str,
        *,
        parents: Sequence[str] = (),
        author_name: str = "Synthetic Fixture",
        author_email: str = "fixture@continuity.local",
        timestamp: str = "2026-12-06T22:00:00Z",
    ) -> Tuple[str, str]:
        tree_oid = self.write_tree(files)
        commit_oid = self.commit_tree(
            tree_oid,
            message,
            parents=parents,
            author_name=author_name,
            author_email=author_email,
            timestamp=timestamp,
        )
        return commit_oid, tree_oid

    def read_commit_tree(self, commit_oid: str) -> str:
        validate_oid(commit_oid, self.object_format, "commit_oid")
        res = self._run(["rev-parse", f"{commit_oid}^{{tree}}"])
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "tree_oid")

    def read_commit_parents(self, commit_oid: str) -> List[str]:
        validate_oid(commit_oid, self.object_format, "commit_oid")
        res = self._run(["rev-list", "--parents", "-n", "1", commit_oid])
        parts = res.stdout.decode("utf-8").strip().split()
        return [validate_oid(p, self.object_format, "parent_oid") for p in parts[1:]]

    def list_tree_entries(self, tree_or_commit_oid: str) -> List[TreeEntry]:
        validate_oid(tree_or_commit_oid, self.object_format, "oid")
        res = self._run(["ls-tree", "-r", "--full-tree", "-z", tree_or_commit_oid])
        entries: List[TreeEntry] = []
        raw = res.stdout
        if not raw:
            return entries
        for rec in raw.split(b"\x00"):
            if not rec:
                continue
            meta, path_b = rec.split(b"\t", 1)
            mode, obj_type, oid = meta.decode("utf-8").split(" ", 2)
            entries.append(TreeEntry(mode=mode, obj_type=obj_type, oid=oid, path=path_b.decode("utf-8")))
        return entries

    def read_file_from_commit(self, commit_oid: str, rel_path: str) -> bytes:
        validate_oid(commit_oid, self.object_format, "commit_oid")
        clean = validate_rel_path(rel_path)
        res = self._run(["cat-file", "blob", f"{commit_oid}:{clean}"])
        return res.stdout

    def read_json_from_commit(self, commit_oid: str, rel_path: str, *, require_exact_canonical: bool = True) -> Any:
        return parse_canonical_json_bytes(
            self.read_file_from_commit(commit_oid, rel_path),
            require_exact_canonical=require_exact_canonical,
        )

    def resolve_ref(self, ref: str) -> Optional[str]:
        validate_ref_name(ref)
        res = self._run(["rev-parse", "--verify", "--quiet", ref], check=False)
        if res.returncode != 0:
            return None
        return validate_oid(res.stdout.decode("utf-8").strip(), self.object_format, "ref_oid")

    def create_ref_absent(self, ref: str, oid: str) -> Tuple[bool, str]:
        validate_ref_name(ref)
        validate_oid(oid, self.object_format, "ref_oid")
        res = self._run(["update-ref", ref, oid, zero_oid(self.object_format)], check=False)
        return res.returncode == 0, res.stderr.decode("utf-8", errors="replace").strip()

    def cas_update_ref(self, ref: str, new_oid: str, expected_old_oid: str) -> Tuple[bool, str]:
        validate_ref_name(ref)
        validate_oid(new_oid, self.object_format, "new_oid")
        validate_oid(expected_old_oid, self.object_format, "expected_old_oid")
        res = self._run(["update-ref", ref, new_oid, expected_old_oid], check=False)
        return res.returncode == 0, res.stderr.decode("utf-8", errors="replace").strip()

    def list_refs(self, prefix: str = "refs/") -> Dict[str, str]:
        res = self._run(["for-each-ref", "--format=%(refname) %(objectname)", prefix])
        out: Dict[str, str] = {}
        for line in res.stdout.decode("utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            ref, oid = line.split(" ", 1)
            out[ref] = validate_oid(oid, self.object_format, "ref_oid")
        return out

    def walk_first_parent_chain(self, start_commit_oid: str) -> List[str]:
        validate_oid(start_commit_oid, self.object_format, "start_commit_oid")
        res = self._run(["rev-list", "--first-parent", start_commit_oid])
        return [
            validate_oid(line.strip(), self.object_format, "commit_oid")
            for line in res.stdout.decode("utf-8").splitlines()
            if line.strip()
        ]

    def diff_commits_unified(self, base_commit: str, target_commit: str) -> str:
        validate_oid(base_commit, self.object_format, "base_commit")
        validate_oid(target_commit, self.object_format, "target_commit")
        res = self._run(["diff", "--no-color", base_commit, target_commit])
        return res.stdout.decode("utf-8", errors="replace")

    def fsck_strict(self) -> Tuple[bool, str]:
        res = self._run(["fsck", "--full", "--strict", "--no-dangling"], check=False)
        msg = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="replace").strip()
        return res.returncode == 0, msg

    def run_effective_gc_prune(self) -> Dict[str, Any]:
        """Destructive fixture-only maintenance: clear reflogs and prune all unreachable objects immediately."""
        logs_dir = self.path / "logs"
        if logs_dir.exists():
            shutil.rmtree(logs_dir)
        self._run(["config", "core.logAllRefUpdates", "false"])
        self._run(["config", "gc.pruneExpire", "now"])
        self._run(["reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all"])
        gc_res = self._run(["gc", "--prune=now", "--quiet"])
        prune_res = self._run(["prune", "--expire=now"])
        return {
            "repo_id": self.repo_id,
            "gc_rc": gc_res.returncode,
            "prune_rc": prune_res.returncode,
            "procedure": [
                "remove logs/",
                "git config core.logAllRefUpdates false",
                "git config gc.pruneExpire now",
                "git reflog expire --expire=now --expire-unreachable=now --all",
                "git gc --prune=now --quiet",
                "git prune --expire=now",
            ],
        }

    def check_cold_hygiene(self) -> Dict[str, Any]:
        """Verify zero alternates, shallow, promisor, producer remotes, worktrees, or hardlinked ODB files."""
        alternates = self.path / "objects" / "info" / "alternates"
        shallow = self.path / "shallow"
        worktrees = self.path / "worktrees"
        remotes_res = self._run(["remote"], check=False)
        remotes = [r.strip() for r in remotes_res.stdout.decode("utf-8").splitlines() if r.strip()]
        cfg_res = self._run(["config", "--list"], check=False)
        cfg_lines = cfg_res.stdout.decode("utf-8", errors="replace").splitlines()
        promisor_lines = [ln for ln in cfg_lines if "promisor" in ln.lower() or "partialclone" in ln.lower()]

        multi_hardlinks: List[str] = []
        obj_dir = self.path / "objects"
        if obj_dir.exists():
            for p in obj_dir.rglob("*"):
                if p.is_file():
                    st = os.lstat(p)
                    if st.st_nlink > 1:
                        multi_hardlinks.append(str(p.relative_to(self.path)))

        fsck_ok, fsck_msg = self.fsck_strict()
        return {
            "repo_id": self.repo_id,
            "object_format": self.detected_object_format(),
            "has_alternates": alternates.exists(),
            "has_shallow": shallow.exists(),
            "has_worktrees": worktrees.exists() and any(worktrees.iterdir()),
            "remotes": remotes,
            "promisor_config": promisor_lines,
            "multi_hardlinks": multi_hardlinks,
            "fsck_ok": fsck_ok,
            "fsck_msg": fsck_msg,
            "clean": (
                not alternates.exists()
                and not shallow.exists()
                and not (worktrees.exists() and any(worktrees.iterdir()))
                and len(remotes) == 0
                and len(promisor_lines) == 0
                and len(multi_hardlinks) == 0
                and fsck_ok
            ),
        }

    def create_bundle(self, bundle_path: Path, refs: Sequence[str]) -> Dict[str, Any]:
        if not refs:
            raise RecordValidationError("REFUSE_EMPTY_BUNDLE", f"Cannot bundle 0 refs from {self.repo_id}")
        clean_refs = [validate_ref_name(r) for r in refs]
        bundle_path.parent.mkdir(parents=True, exist_ok=True)
        self._run(["bundle", "create", str(bundle_path), *clean_refs])
        verify_res = self._run(["bundle", "verify", str(bundle_path)], check=False)
        heads_res = self._run(["bundle", "list-heads", str(bundle_path)])
        heads: Dict[str, str] = {}
        for line in heads_res.stdout.decode("utf-8").splitlines():
            if not line.strip():
                continue
            oid, ref = line.strip().split(" ", 1)
            heads[ref] = validate_oid(oid, self.object_format, "bundle_head_oid")
        return {
            "repo_id": self.repo_id,
            "bundle_path": str(bundle_path),
            "refs": heads,
            "self_verify_ok": verify_res.returncode == 0,
        }

    def import_bundle_refs(self, bundle_path: Path, expected_refs: Mapping[str, str]) -> Dict[str, Any]:
        """Import explicit custom refs from a self-contained bundle into an empty bare repo and verify exact OIDs."""
        refspecs = [f"{validate_ref_name(ref)}:{validate_ref_name(ref)}" for ref in sorted(expected_refs.keys())]
        if not refspecs:
            raise RecordValidationError("REFUSE_EMPTY_REFSPECS", f"No expected refs to import for {self.repo_id}")
        self._run(["fetch", "--no-tags", str(bundle_path), *refspecs])
        actual_refs = self.list_refs("refs/")
        mismatches: List[str] = []
        for ref, exp_oid in sorted(expected_refs.items()):
            got = actual_refs.get(ref)
            if got != exp_oid:
                mismatches.append(f"{ref}: expected={exp_oid} got={got}")
        return {
            "repo_id": self.repo_id,
            "imported_count": len(refspecs),
            "mismatches": mismatches,
            "ok": len(mismatches) == 0,
        }
