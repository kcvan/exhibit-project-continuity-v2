"""Self-contained cold transfer via Git bundles, detached handoff digests, and empty-receiver verification.

Enforces §10 of Kite's build brief + Hearth-Mica's C08/C09 review notes:
- Exports self-contained `git bundle` files for all 3 repos including ALL custom refs
  (`refs/proposals/*`, `refs/tasks/*`, `refs/attempts/*`, `refs/evidence/*`, `refs/requests/*`,
  `refs/authority/*`, `refs/bootstrap/*`, `refs/crown/current`).
- Packages exact runner & court source closure (`runner_closure.tar.gz`) deterministically.
- Writes `transfer_manifest.json` carrying payload digests ONLY (never self-referencing the enclosing archive!).
- Computes detached archive SHA-256 (`transfer_package.tar.gz.sha256`) as the external handoff value.
- Empty receiver verifies detached archive SHA-256, unpacks safely (rejecting traversal/symlinks),
  imports explicit refs into fresh empty bare sha256 repos, checks cold hygiene (`git fsck`, zero alternates,
  zero shallow/promisor/remotes, `st_nlink == 1`), verifies EVERY item in an independent expected-population
  checklist (never relying on `git fsck` alone!), and audits inherited FDs (`/dev/fd`).
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import COURT_HARNESS_VERSION, MATERIALIZER_VERSION, RUNNER_VERSION
from .object_store import BareRepo
from .publication import ContinuityCustody, utc_now_iso
from .records import (
    CANONICAL_SERIALIZATION_ID,
    RecordValidationError,
    canonical_json_bytes,
    parse_canonical_json_bytes,
    sha256_bytes,
    sha256_file,
)
from .runner import DEFAULT_SANDBOX_EXEC, build_seatbelt_write_confined_profile, collect_toolchain_inventory
from .toolchain import continuity_search_path


def _write_deterministic_tar_gz(target_tar: Path, files: Sequence[Tuple[str, bytes, int]]) -> str:
    target_tar.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target_tar, mode="w:gz", format=tarfile.PAX_FORMAT) as tf:
        for arcname, data, mode in sorted(files, key=lambda x: x[0]):
            info = tarfile.TarInfo(name=arcname)
            info.size = len(data)
            info.mode = mode
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = "fixture"
            info.gname = "fixture"
            tf.addfile(info, io.BytesIO(data))
    return sha256_file(target_tar)


def _safe_extract_tar_gz(archive_path: Path, dest_dir: Path) -> List[str]:
    dest_real = dest_dir.resolve()
    dest_real.mkdir(parents=True, exist_ok=True)
    extracted: List[str] = []
    with tarfile.open(archive_path, mode="r:gz") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk() or not member.isfile():
                raise RecordValidationError(
                    "REFUSE_UNSAFE_TAR_MEMBER",
                    f"Unsupported non-regular tar member in transfer package: {member.name!r}",
                )
            if member.name.startswith("/") or ".." in Path(member.name).parts:
                raise RecordValidationError("REFUSE_TAR_PATH_TRAVERSAL", f"Unsafe tar path: {member.name!r}")
            out_path = (dest_real / member.name).resolve()
            if not str(out_path).startswith(str(dest_real) + os.sep):
                raise RecordValidationError("REFUSE_TAR_PATH_TRAVERSAL", f"Tar path escapes receiver dir: {member.name!r}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            src_fh = tf.extractfile(member)
            assert src_fh is not None
            out_path.write_bytes(src_fh.read())
            os.chmod(out_path, 0o755 if (member.mode & 0o111) else 0o644)
            extracted.append(member.name)
    return sorted(extracted)


def export_transfer_package(
    custody: ContinuityCustody,
    export_dir: Path,
    *,
    intended_cold_grade: str = "C1",
    expected_population_refs: Optional[Mapping[str, Sequence[str]]] = None,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Export self-contained bundles + pinned runner closure + TransferManifest + detached archive SHA-256."""
    ts = timestamp or utc_now_iso()
    export_dir = Path(export_dir).resolve()
    stage_dir = export_dir / "_stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    toolchain = collect_toolchain_inventory()
    repo_entries: List[Dict[str, Any]] = []
    tar_payloads: List[Tuple[str, bytes, int]] = []

    for repo_id, repo in sorted(custody.all_repos().items()):
        refs_map = repo.list_refs("refs/")
        if not refs_map:
            raise RecordValidationError("REFUSE_EMPTY_REPO_EXPORT", f"Repo {repo_id} has zero refs to export")
        bundle_rel = f"bundles/{repo_id}.bundle"
        bundle_path = stage_dir / bundle_rel
        b_meta = repo.create_bundle(bundle_path, sorted(refs_map.keys()))
        if not b_meta["self_verify_ok"]:
            raise RecordValidationError("REFUSE_BUNDLE_VERIFY_FAILED", f"Bundle self-verify failed for {repo_id}")
        bundle_bytes = bundle_path.read_bytes()
        tar_payloads.append((bundle_rel, bundle_bytes, 0o644))
        repo_entries.append({
            "repo_id": repo_id,
            "object_format": repo.detected_object_format(),
            "bundle_file": bundle_rel,
            "bundle_bytes": str(len(bundle_bytes)),
            "bundle_sha256": sha256_bytes(bundle_bytes),
            "expected_refs": dict(sorted(refs_map.items())),
        })

    # Package exact runner & court source closure so receiver does not guess or "install latest"
    pkg_root = Path(__file__).resolve().parent
    runner_files: List[Tuple[str, bytes, int]] = []
    runner_inventory: Dict[str, str] = {}
    for py_path in sorted(pkg_root.glob("*.py")):
        rel = f"continuity/{py_path.name}"
        raw = py_path.read_bytes()
        runner_files.append((rel, raw, 0o644))
        runner_inventory[rel] = sha256_bytes(raw)
    runner_tar = stage_dir / "runner_closure.tar.gz"
    runner_tar_sha = _write_deterministic_tar_gz(runner_tar, runner_files)
    runner_tar_bytes = runner_tar.read_bytes()
    tar_payloads.append(("runner_closure.tar.gz", runner_tar_bytes, 0o644))

    manifest = {
        "schema": "transfer-manifest.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "exported_at": ts,
        "intended_cold_grade": intended_cold_grade,
        "producer_isolation_requirement": (
            "Producer execution directories deleted; producer bare object stores inaccessible or denied via OS confinement; "
            "receiver starts from empty bare sha256 repos with close_fds=True and no network."
        ),
        "runner_version": RUNNER_VERSION,
        "materializer_version": MATERIALIZER_VERSION,
        "court_harness_version": COURT_HARNESS_VERSION,
        "supported_file_modes": ["100644", "100755"],
        "unsupported_file_types": ["120000 (symlink)", "160000 (submodule/gitlink)", "git-lfs", "clean/smudge filters"],
        "secrets_exported": False,
        "credentials_exported": False,
        "repositories": repo_entries,
        "runner_closure": {
            "archive_file": "runner_closure.tar.gz",
            "bytes": str(len(runner_tar_bytes)),
            "sha256": runner_tar_sha,
            "files": runner_inventory,
        },
        "expected_population_refs": {
            k: sorted(v) for k, v in (expected_population_refs or {}).items()
        },
        "declared_toolchain_bootstrap": toolchain,
        "unresolved_transfer_claims": [
            "origin_cryptographic_signature (detached SHA-256 relies on trusted handoff channel)",
            "C2_isolated_container (UNRESOLVED unless executed inside isolated container)",
            "C3_independent_host (UNRESOLVED unless replayed on an independent machine)",
        ],
    }

    manifest_bytes = canonical_json_bytes(manifest)
    tar_payloads.append(("transfer_manifest.json", manifest_bytes, 0o644))

    archive_path = export_dir / "transfer_package.tar.gz"
    detached_sha = _write_deterministic_tar_gz(archive_path, tar_payloads)
    (export_dir / "transfer_package.tar.gz.sha256").write_text(
        f"{detached_sha}  transfer_package.tar.gz\n", encoding="utf-8"
    )
    (export_dir / "transfer_manifest.json").write_bytes(manifest_bytes)
    shutil.rmtree(stage_dir)

    return {
        "archive_path": str(archive_path),
        "detached_archive_sha256": detached_sha,
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "manifest": manifest,
    }


def inspect_open_fds() -> List[int]:
    """Audit open file descriptors inside the cold receiver process (Hearth-Mica C08/C09 note)."""
    fd_dir = Path("/dev/fd")
    if not fd_dir.exists():
        return []
    fds: List[int] = []
    for entry in fd_dir.iterdir():
        if entry.name.isdigit():
            fds.append(int(entry.name))
    return sorted(fds)


def import_transfer_package(
    *,
    archive_path: Path,
    expected_archive_sha256: str,
    receiver_root: Path,
    independent_expected_refs: Optional[Mapping[str, Sequence[str]]] = None,
    assessment_basis: str = "imported-control-K1 (live authority not contacted)",
) -> Tuple[ContinuityCustody, Dict[str, Any]]:
    """Verify detached digest, unpack safely, import bundles into EMPTY bare sha256 repos & check closure."""
    archive_path = Path(archive_path).resolve()
    receiver_root = Path(receiver_root).resolve()

    if not archive_path.exists():
        raise RecordValidationError("UNRESOLVED_TRANSFER_ARCHIVE_MISSING", f"Transfer archive missing: {archive_path}")

    actual_archive_sha = sha256_file(archive_path)
    if actual_archive_sha != expected_archive_sha256:
        raise RecordValidationError(
            "REFUSE_ARCHIVE_DIGEST_MISMATCH",
            f"Detached archive SHA-256 mismatch: actual={actual_archive_sha} != expected={expected_archive_sha256}",
        )

    unpack_dir = receiver_root / "unpacked"
    repos_dir = receiver_root / "repos"
    if unpack_dir.exists():
        shutil.rmtree(unpack_dir)
    if repos_dir.exists():
        shutil.rmtree(repos_dir)
    unpack_dir.mkdir(parents=True, exist_ok=True)
    repos_dir.mkdir(parents=True, exist_ok=True)

    extracted_files = _safe_extract_tar_gz(archive_path, unpack_dir)
    manifest_path = unpack_dir / "transfer_manifest.json"
    if not manifest_path.exists():
        raise RecordValidationError("REFUSE_MISSING_TRANSFER_MANIFEST", "transfer_manifest.json absent in archive")

    manifest = parse_canonical_json_bytes(manifest_path.read_bytes(), require_exact_canonical=True)

    # Verify runner closure tarball digest
    rc_spec = manifest["runner_closure"]
    rc_path = unpack_dir / rc_spec["archive_file"]
    if not rc_path.exists() or sha256_file(rc_path) != rc_spec["sha256"]:
        raise RecordValidationError("REFUSE_RUNNER_CLOSURE_MISMATCH", "Pinned runner closure tarball missing or digest mismatch")

    # Initialize empty bare repos & import explicit custom refs from each bundle
    repos_by_id: Dict[str, BareRepo] = {}
    import_reports: Dict[str, Any] = {}
    hygiene_reports: Dict[str, Any] = {}

    for rspec in manifest["repositories"]:
        rid = str(rspec["repo_id"])
        fmt = str(rspec["object_format"])
        bpath = unpack_dir / str(rspec["bundle_file"])
        if not bpath.exists():
            raise RecordValidationError("REFUSE_MISSING_BUNDLE", f"Missing required bundle {rspec['bundle_file']}")
        actual_bsha = sha256_file(bpath)
        if actual_bsha != str(rspec["bundle_sha256"]):
            raise RecordValidationError(
                "REFUSE_BUNDLE_DIGEST_MISMATCH",
                f"Bundle {rid} SHA-256 {actual_bsha} != manifest {rspec['bundle_sha256']}",
            )
        repo = BareRepo(repos_dir / f"{rid}.git", rid, object_format=fmt)
        repo.init()
        imp = repo.import_bundle_refs(bpath, rspec["expected_refs"])
        if not imp["ok"]:
            raise RecordValidationError("REFUSE_REF_IMPORT_MISMATCH", f"Ref import mismatch for {rid}: {imp['mismatches']}")
        hyg = repo.check_cold_hygiene()
        if not hyg["clean"]:
            raise RecordValidationError("REFUSE_COLD_HYGIENE_FAILED", f"Cold hygiene failed for {rid}: {hyg}")
        repos_by_id[rid] = repo
        import_reports[rid] = imp
        hygiene_reports[rid] = hyg

    for required_id in ("fixture-carrier", "fixture-consumer", "fixture-coordination"):
        if required_id not in repos_by_id:
            raise RecordValidationError("REFUSE_MISSING_REQUIRED_REPO", f"Required repository {required_id} absent from transfer")

    # Hearth-Mica C08/C09 note: verify independent expected population (git fsck alone cannot catch omitted proposals!)
    missing_expected: List[str] = []
    combined_expected = dict(manifest.get("expected_population_refs") or {})
    if independent_expected_refs:
        for rid, refs in independent_expected_refs.items():
            combined_expected[rid] = sorted(set(combined_expected.get(rid, [])) | set(refs))

    for rid, req_refs in sorted(combined_expected.items()):
        repo = repos_by_id.get(rid)
        if repo is None:
            missing_expected.append(f"{rid}:<missing-repo>")
            continue
        live_refs = repo.list_refs("refs/")
        for ref in req_refs:
            if ref not in live_refs:
                missing_expected.append(f"{rid}:{ref}")

    if missing_expected:
        raise RecordValidationError(
            "REFUSE_EXPECTED_POPULATION_INCOMPLETE",
            f"Missing required retained refs (beyond git fsck): {missing_expected}",
        )

    # Verify toolchain presence & compatibility with declared bootstrap
    local_toolchain = collect_toolchain_inventory()
    declared_tc = manifest["declared_toolchain_bootstrap"]
    toolchain_match = (
        local_toolchain["rustc_binary_sha256"] == declared_tc["rustc_binary_sha256"]
        and local_toolchain["rustc_host_target"] == declared_tc["rustc_host_target"]
    )

    custody = ContinuityCustody(
        carrier_repo=repos_by_id["fixture-carrier"],
        consumer_repo=repos_by_id["fixture-consumer"],
        coord_repo=repos_by_id["fixture-coordination"],
        assessment_basis=assessment_basis,
    )

    report = {
        "ok": True,
        "archive_sha256_verified": actual_archive_sha,
        "extracted_files": extracted_files,
        "import_reports": import_reports,
        "hygiene_reports": hygiene_reports,
        "expected_population_verified": combined_expected,
        "missing_expected_refs": missing_expected,
        "toolchain_exact_binary_match": toolchain_match,
        "local_toolchain_id": local_toolchain["toolchain_id"],
        "declared_toolchain_id": declared_tc["toolchain_id"],
        "open_fds_observed": inspect_open_fds(),
        "manifest": manifest,
    }
    return custody, report


def run_isolated_cold_subprocess(
    *,
    archive_path: Path,
    expected_archive_sha256: str,
    receiver_root: Path,
    report_out_path: Path,
    producer_root_to_deny: Optional[Path] = None,
    expected_population_json: Optional[Path] = None,
    cold_grade: str = "C1",
) -> Dict[str, Any]:
    """Launch cold-replay ceremony in a fresh Python child process with close_fds=True & optional Seatbelt producer denial."""
    project_root = Path(__file__).resolve().parent.parent
    receiver_root = Path(receiver_root).resolve()
    receiver_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = receiver_root / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    py_argv = [
        sys.executable,
        "-B",
        "-m",
        "continuity.cli",
        "_cold-worker",
        "--archive",
        str(Path(archive_path).resolve()),
        "--archive-sha256",
        expected_archive_sha256,
        "--receiver-root",
        str(receiver_root),
        "--report-out",
        str(Path(report_out_path).resolve()),
        "--cold-grade",
        cold_grade,
    ]
    if expected_population_json is not None:
        py_argv.extend(["--expected-population", str(Path(expected_population_json).resolve())])

    clean_env = {
        "PATH": continuity_search_path(),
        "LC_ALL": "C",
        "HOME": "/nonexistent",
        "TMPDIR": str(tmp_dir),
        "PYTHONPATH": str(project_root),
        "PYTHONDONTWRITEBYTECODE": "1",
        "NO_PROXY": "*",
        "CARGO_NET_OFFLINE": "true",
    }

    isolation_boundary: Dict[str, Any] = {
        "cold_grade": cold_grade,
        "fresh_process": True,
        "close_fds": True,
        "clean_allowlisted_env": True,
        "producer_denied_by_seatbelt": False,
        "network_denied_by_seatbelt": False,
    }

    if Path(DEFAULT_SANDBOX_EXEC).exists():
        denied_reads = [producer_root_to_deny] if producer_root_to_deny is not None else []
        sb_profile = build_seatbelt_write_confined_profile(
            allowed_write_dirs=[receiver_root, Path(report_out_path).resolve().parent],
            denied_read_dirs=denied_reads,
        )
        sb_sha = sha256_bytes(sb_profile.encode("utf-8"))
        clean_env["CONTINUITY_IN_SEATBELT"] = "1"
        clean_env["CONTINUITY_SEATBELT_SHA256"] = sb_sha
        argv = [DEFAULT_SANDBOX_EXEC, "-p", sb_profile, *py_argv]
        isolation_boundary["producer_denied_by_seatbelt"] = producer_root_to_deny is not None
        isolation_boundary["network_denied_by_seatbelt"] = True
        isolation_boundary["seatbelt_profile_sha256"] = sb_sha
    else:
        argv = py_argv

    res = subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=clean_env,
        close_fds=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Cold worker exited {res.returncode}\nSTDOUT:\n{res.stdout.decode('utf-8', errors='replace')}\n"
            f"STDERR:\n{res.stderr.decode('utf-8', errors='replace')}"
        )

    report = parse_canonical_json_bytes(Path(report_out_path).read_bytes(), require_exact_canonical=False)
    report["isolation_boundary"] = isolation_boundary
    return report
