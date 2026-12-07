"""Pinned Rust compiler execution runner, external oracle driver & OS-confined C16 Seatbelt discriminator.

Enforces §8 & §9 of Kite's build brief:
- Resolves exact rustc binary, SHA-256, `rustc -Vv`, sysroot, target, OS/arch, and allowlisted env.
- Uses strict argument arrays (zero shell evaluation) and `close_fds=True`.
- Generates `range_consts.rs` strictly from validated decimal integer bounds.
- Executes external pinned Rust `--test` oracle checking BOTH codec and consumer paths across all N values.
- Runs compiled test binaries & C16 effect probes under real macOS XNU Seatbelt (`sandbox-exec`) denying
  network and all filesystem writes outside `allowed_out` with uncatchable `SIGKILL`.
- Explicitly notes the oracle process boundary (candidate rlib linked into oracle process -> next rung R-ORACLE-PROCESS-SEPARATION).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import COURT_HARNESS_VERSION, MATERIALIZER_VERSION, RUNNER_VERSION
from .fixtures import (
    C16_PROGRAM_A_RS,
    c16_program_c_rs,
    c16_program_positive_rs,
    generate_range_consts_rs,
)
from .materialize import MaterializationError, materialize_world
from .object_store import DEFAULT_GIT_BIN
from .policy import PUBLICATION_REQUIRED_COURTS, check_principal_authorization
from .publication import ContinuityCustody, evaluate_declared_range_court, utc_now_iso
from .records import (
    build_execution_receipt,
    canonical_json_bytes,
    parse_canonical_json_bytes,
    sha256_bytes,
    sha256_file,
    validate_decimal_int,
)
from .toolchain import (
    continuity_search_path,
    resolve_rustc_bin,
    validate_rustc_release,
    xcrun_db_cache_regexes,
)

DEFAULT_RUSTC_BIN = resolve_rustc_bin()
DEFAULT_SANDBOX_EXEC = "/usr/bin/sandbox-exec"


def _allowlisted_exec_env(tmp_dir: Path) -> Dict[str, str]:
    """Minimal allowlisted environment — zero ambient credentials, zero network proxies."""
    return {
        "PATH": continuity_search_path(),
        "LC_ALL": "C",
        "HOME": "/nonexistent",
        "TMPDIR": str(tmp_dir),
        "CARGO_NET_OFFLINE": "true",
        "NO_PROXY": "*",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def collect_toolchain_inventory(
    *,
    rustc_bin: str = DEFAULT_RUSTC_BIN,
    git_bin: str = DEFAULT_GIT_BIN,
) -> Dict[str, Any]:
    """Capture complete verifiable toolchain & host inventory (never a bare version string)."""
    rustc_real = str(Path(rustc_bin).resolve())
    git_real = str(Path(git_bin).resolve())
    vv_res = subprocess.run(
        [rustc_real, "-Vv"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        close_fds=True,
    )
    vv_text = vv_res.stdout.decode("utf-8").strip()
    sysroot_res = subprocess.run(
        [rustc_real, "--print", "sysroot"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        close_fds=True,
    )
    sysroot = sysroot_res.stdout.decode("utf-8").strip()
    host_target = ""
    release = ""
    commit_hash = ""
    for line in vv_text.splitlines():
        if line.startswith("host:"):
            host_target = line.split(":", 1)[1].strip()
        elif line.startswith("release:"):
            release = line.split(":", 1)[1].strip()
        elif line.startswith("commit-hash:"):
            commit_hash = line.split(":", 1)[1].strip()

    # Fingerprint rustlib stdlib directory entries (name + size) deterministically
    rustlib_dir = Path(sysroot) / "lib" / "rustlib" / host_target / "lib"
    std_rlibs: List[Dict[str, str]] = []
    if rustlib_dir.exists():
        for p in sorted(rustlib_dir.glob("libstd-*.rlib")):
            std_rlibs.append({"name": p.name, "sha256": sha256_file(p), "bytes": str(p.stat().st_size)})

    git_ver = subprocess.check_output([git_real, "--version"], close_fds=True).decode("utf-8").strip()
    sandbox_exists = Path(DEFAULT_SANDBOX_EXEC).exists()
    sandbox_sha = sha256_file(Path(DEFAULT_SANDBOX_EXEC)) if sandbox_exists else None

    validate_rustc_release(release, rustc_real)

    inv = {
        "schema": "toolchain-inventory.v1",
        "rustc_bin": rustc_real,
        "rustc_binary_sha256": sha256_file(Path(rustc_real)),
        "rustc_release": release,
        "rustc_commit_hash": commit_hash,
        "rustc_host_target": host_target,
        "rustc_vv": vv_text,
        "rustc_sysroot": sysroot,
        "rustc_std_rlibs": std_rlibs,
        "git_bin": git_real,
        "git_binary_sha256": sha256_file(Path(git_real)),
        "git_version": git_ver,
        "os_system": platform.system(),
        "os_release": platform.release(),
        "os_machine": platform.machine(),
        "sandbox_exec_bin": DEFAULT_SANDBOX_EXEC if sandbox_exists else None,
        "sandbox_exec_sha256": sandbox_sha,
        "env_allowlist_keys": ["PATH", "LC_ALL", "HOME", "TMPDIR", "CARGO_NET_OFFLINE", "NO_PROXY", "PYTHONDONTWRITEBYTECODE"],
    }
    inv["toolchain_id"] = f"rustc-{release}-{host_target}:{sha256_bytes(canonical_json_bytes(inv))[:16]}"
    return inv


def build_seatbelt_write_confined_profile(
    *,
    allowed_write_dirs: Sequence[Path],
    denied_read_dirs: Sequence[Path] = (),
) -> str:
    """macOS Seatbelt profile: confine writes while permitting only xcrun's cache files.

    clang/xcrun unconditionally rewrite xcrun_db through an atomic xcrun_db-XXXXXXXX
    temporary file in the per-user macOS T directory.  The allowlist names only those
    two cache-file shapes in that exact directory; the containing temp directory remains
    denied, as does every other filesystem write outside the ceremony directories.
    """
    allow_clauses = " ".join(f'(subpath "{str(Path(d).resolve())}")' for d in allowed_write_dirs)
    xcrun_clauses = " ".join(f'(regex #"{pattern}")' for pattern in xcrun_db_cache_regexes())
    if xcrun_clauses:
        allow_clauses = f"{allow_clauses} {xcrun_clauses}"
    deny_read = ""
    if denied_read_dirs:
        read_clauses = " ".join(f'(subpath "{str(Path(d).resolve())}")' for d in denied_read_dirs)
        deny_read = f"(deny file-read* {read_clauses})"
    return (
        "(version 1)"
        "(allow default)"
        "(deny network*)"
        f"{deny_read}"
        '(deny file-write* (with send-signal SIGKILL) (regex #"^/"))'
        f'(allow file-write* {allow_clauses} (literal "/dev/null") (literal "/dev/dtracehelper"))'
    )


def _extract_json_marker(stdout_text: str, prefix: str) -> Optional[Dict[str, Any]]:
    for line in stdout_text.splitlines():
        idx = line.find(prefix)
        if idx != -1:
            raw = line[idx + len(prefix) :].strip()
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                continue
    return None


def execute_world_roundtrip(
    custody: ContinuityCustody,
    *,
    run_id: str,
    task_id: str,
    attempt_id: str,
    attempt_oid: Optional[str],
    world_manifest: Mapping[str, Any],
    principal_binding: Mapping[str, Any],
    authority_snapshot: Mapping[str, Any],
    obligation_manifest: Mapping[str, Any],
    environment_grade: str = "C0",
    replay_of_receipt_oid: Optional[str] = None,
    result_scope: str = "historical-replay",
    rustc_bin: str = DEFAULT_RUSTC_BIN,
    scratch_parent: Optional[Path] = None,
    denied_read_dirs: Sequence[Path] = (),
    attach_to_custody: bool = True,
) -> Tuple[str, Dict[str, Any]]:
    """Materialize world into disposable dir, compile & execute external Rust oracle, destroy dir, retain receipt."""
    # Check execution permission independently of read permission (§4.4)
    exec_ok, exec_code, exec_detail = check_principal_authorization(
        authority_snapshot,
        principal_binding=principal_binding,
        operation="execution.replay",
    )
    if not exec_ok:
        raise PermissionError(f"{exec_code}: {exec_detail}")

    started_at = utc_now_iso()
    toolchain = collect_toolchain_inventory(rustc_bin=rustc_bin)
    oracle_oid, oracle_code, oracle_meta = custody.read_external_oracle()

    recipe_identity = {
        "schema": "rust-roundtrip-recipe.v1",
        "recipe_id": str(world_manifest["recipe_id"]),
        "logical_slots": {
            "carrier_src": "<EXEC_ROOT>/src/fixture-carrier/src/lib.rs",
            "consumer_src": "<EXEC_ROOT>/src/fixture-consumer/src/lib.rs",
            "oracle_src": "<EXEC_ROOT>/court/roundtrip.rs",
            "outputs_dir": "<EXEC_ROOT>/outputs",
        },
        "edition": "2021",
        "generator_id": "pinned-range-consts-generator.v1",
    }

    mat = materialize_world(world_manifest, custody.source_repos, scratch_parent=scratch_parent)
    exec_root = mat.root_dir
    out_dir = exec_root / "outputs"
    court_dir = exec_root / "court"
    tmp_dir = exec_root / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    court_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    slot_substitutions = {
        "<EXEC_ROOT>": str(exec_root),
        "<CARRIER_SRC>": str(mat.repo_dirs["fixture-carrier"] / "src" / "lib.rs"),
        "<CONSUMER_SRC>": str(mat.repo_dirs["fixture-consumer"] / "src" / "lib.rs"),
        "<ORACLE_SRC>": str(court_dir / "roundtrip.rs"),
        "<OUTPUTS_DIR>": str(out_dir),
    }

    invocations: List[Dict[str, Any]] = []
    oracle_stdout = ""
    oracle_stderr = ""
    range_consts_text = ""
    confinement_profile: Dict[str, Any] = {}
    semantic_result = "REFUSE"
    executed_pop: Dict[str, Any] = {}
    exit_status = 1
    source_after: Dict[str, Any] = {}
    dir_destroyed = False

    try:
        carrier_contract = parse_canonical_json_bytes(
            (mat.repo_dirs["fixture-carrier"] / "contract.json").read_bytes()
        )
        consumer_reqs = parse_canonical_json_bytes(
            (mat.repo_dirs["fixture-consumer"] / "requirements.json").read_bytes()
        )
        c11_result = evaluate_declared_range_court(
            carrier_contract=carrier_contract,
            consumer_requirements=consumer_reqs,
            obligation_manifest=obligation_manifest,
        )
        req_min = validate_decimal_int(consumer_reqs["required_min"], "required_min")
        req_max = validate_decimal_int(consumer_reqs["required_max"], "required_max")
        width_bits = validate_decimal_int(carrier_contract["width_bits"], "width_bits")
        expected_n = max(0, req_max - req_min + 1)

        # Write externally pinned oracle & deterministically generated range_consts.rs
        (court_dir / "roundtrip.rs").write_bytes(oracle_code)
        range_consts_text = generate_range_consts_rs(
            required_min=req_min,
            required_max=req_max,
            declared_width_bits=width_bits,
        )
        (court_dir / "range_consts.rs").write_text(range_consts_text, encoding="utf-8")

        env = _allowlisted_exec_env(tmp_dir)
        rustc_real = toolchain["rustc_bin"]
        carrier_rlib = out_dir / "libcarrier.rlib"
        consumer_rlib = out_dir / "libconsumer.rlib"
        test_bin = out_dir / "roundtrip_tests"

        compile_steps = [
            (
                "compile_carrier",
                [
                    rustc_real,
                    "--crate-name",
                    "carrier",
                    "--crate-type",
                    "rlib",
                    "--edition=2021",
                    str(mat.repo_dirs["fixture-carrier"] / "src" / "lib.rs"),
                    "--out-dir",
                    str(out_dir),
                ],
            ),
            (
                "compile_consumer",
                [
                    rustc_real,
                    "--crate-name",
                    "consumer",
                    "--crate-type",
                    "rlib",
                    "--edition=2021",
                    str(mat.repo_dirs["fixture-consumer"] / "src" / "lib.rs"),
                    "--extern",
                    f"carrier={carrier_rlib}",
                    "-L",
                    f"dependency={out_dir}",
                    "--out-dir",
                    str(out_dir),
                ],
            ),
            (
                "compile_external_oracle",
                [
                    rustc_real,
                    "--edition=2021",
                    "--test",
                    str(court_dir / "roundtrip.rs"),
                    "--extern",
                    f"carrier={carrier_rlib}",
                    "--extern",
                    f"consumer={consumer_rlib}",
                    "-L",
                    f"dependency={out_dir}",
                    "-o",
                    str(test_bin),
                ],
            ),
        ]

        compile_ok = True
        for step_name, argv in compile_steps:
            res = subprocess.run(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                close_fds=True,
                check=False,
            )
            invocations.append({
                "step": step_name,
                "argv": argv,
                "rc": str(res.returncode),
                "stdout": res.stdout.decode("utf-8", errors="replace"),
                "stderr": res.stderr.decode("utf-8", errors="replace"),
            })
            if res.returncode != 0:
                compile_ok = False
                exit_status = res.returncode
                break

        if compile_ok:
            already_in_seatbelt = os.environ.get("CONTINUITY_IN_SEATBELT") == "1"
            use_seatbelt = Path(DEFAULT_SANDBOX_EXEC).exists() and not already_in_seatbelt
            if use_seatbelt:
                sb_profile = build_seatbelt_write_confined_profile(
                    allowed_write_dirs=[out_dir, tmp_dir],
                    denied_read_dirs=denied_read_dirs,
                )
                run_argv = [DEFAULT_SANDBOX_EXEC, "-p", sb_profile, str(test_bin), "--nocapture"]
                confinement_profile = {
                    "mechanism": "macos-seatbelt-sandbox-exec",
                    "network_denied": True,
                    "write_denied_outside_allowed": True,
                    "kill_on_forbidden_write": True,
                    "profile_sha256": sha256_bytes(sb_profile.encode("utf-8")),
                    "oracle_process_boundary": "shared-with-linked-rlib (next rung: R-ORACLE-PROCESS-SEPARATION)",
                }
            elif already_in_seatbelt:
                run_argv = [str(test_bin), "--nocapture"]
                confinement_profile = {
                    "mechanism": "inherited-outer-macos-seatbelt",
                    "network_denied": True,
                    "write_denied_outside_allowed": True,
                    "kill_on_forbidden_write": True,
                    "profile_sha256": os.environ.get("CONTINUITY_SEATBELT_SHA256"),
                    "oracle_process_boundary": "shared-with-linked-rlib (next rung: R-ORACLE-PROCESS-SEPARATION)",
                }
            else:
                run_argv = [str(test_bin), "--nocapture"]
                confinement_profile = {
                    "mechanism": "unconfined-process",
                    "network_denied": False,
                    "write_denied_outside_allowed": False,
                    "kill_on_forbidden_write": False,
                    "profile_sha256": None,
                    "oracle_process_boundary": "shared-with-linked-rlib (next rung: R-ORACLE-PROCESS-SEPARATION)",
                }

            run_res = subprocess.run(
                run_argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                close_fds=True,
                check=False,
            )
            oracle_stdout = run_res.stdout.decode("utf-8", errors="replace")
            oracle_stderr = run_res.stderr.decode("utf-8", errors="replace")
            exit_status = run_res.returncode
            invocations.append({
                "step": "run_external_oracle",
                "argv": run_argv,
                "rc": str(run_res.returncode),
                "stdout": oracle_stdout,
                "stderr": oracle_stderr,
            })

            summary = _extract_json_marker(oracle_stdout, "ORACLE_SUMMARY:")
            failure = _extract_json_marker(oracle_stdout, "ORACLE_FAILURE:")
            if (
                run_res.returncode == 0
                and summary is not None
                and expected_n > 0
                and int(summary.get("checked_codec", -1)) == expected_n
                and int(summary.get("checked_consumer", -1)) == expected_n
            ):
                semantic_result = "ADMIT"
                executed_pop = {
                    "required_min": str(req_min),
                    "required_max": str(req_max),
                    "expected_n": str(expected_n),
                    "checked_codec": str(summary["checked_codec"]),
                    "checked_consumer": str(summary["checked_consumer"]),
                    "declared_width_bits": str(width_bits),
                    "declared_range_verdict": c11_result["verdict"],
                    "declared_range_reason": c11_result["reason_code"],
                    "counterexample": None,
                }
            else:
                semantic_result = "REFUSE"
                executed_pop = {
                    "required_min": str(req_min),
                    "required_max": str(req_max),
                    "expected_n": str(expected_n),
                    "checked_codec": str(failure.get("checked_codec", 0)) if failure else "0",
                    "checked_consumer": str(failure.get("checked_consumer", 0)) if failure else "0",
                    "declared_width_bits": str(width_bits),
                    "declared_range_verdict": c11_result["verdict"],
                    "declared_range_reason": c11_result["reason_code"],
                    "counterexample": {k: str(v) for k, v in failure.items()} if failure else None,
                }
        else:
            semantic_result = "REFUSE"
            executed_pop = {
                "required_min": str(req_min),
                "required_max": str(req_max),
                "expected_n": str(expected_n),
                "checked_codec": "0",
                "checked_consumer": "0",
                "declared_width_bits": str(width_bits),
                "declared_range_verdict": c11_result["verdict"],
                "declared_range_reason": c11_result["reason_code"],
                "counterexample": {"phase": "compile_error"},
            }

        # Normalize before/after source inventories to compare identical fields
        source_after_raw = mat.snapshot_inventory()
        source_before_norm = {
            rid: {
                "file_count": inv["file_count"],
                "files": {
                    rel: {"mode": fm["mode"], "bytes": fm["bytes"], "sha256": fm["sha256"]}
                    for rel, fm in inv["files"].items()
                },
            }
            for rid, inv in mat.source_inventory_before.items()
        }
        source_after = source_after_raw
    finally:
        dir_destroyed = mat.destroy()

    finished_at = utc_now_iso()
    receipt = build_execution_receipt(
        run_id=run_id,
        attempt_oid=attempt_oid,
        attempt_id=attempt_id,
        task_id=task_id,
        world_manifest_sha256=str(world_manifest.get("world_manifest_sha256") or sha256_bytes(canonical_json_bytes(world_manifest))),
        selected_obligations=list(PUBLICATION_REQUIRED_COURTS),
        recipe_identity=recipe_identity,
        external_court_identity={
            "harness_version": COURT_HARNESS_VERSION,
            "oracle_commit_oid": oracle_oid,
            "oracle_sha256": oracle_meta["oracle_sha256"],
            "range_consts_sha256": sha256_bytes(range_consts_text.encode("utf-8")),
            "process_boundary_note": oracle_meta["process_boundary_note"],
        },
        toolchain_inventory=toolchain,
        environment_grade=environment_grade,
        confinement_profile=confinement_profile,
        slot_substitutions=slot_substitutions,
        actual_invocations=invocations,
        observed_outputs={
            "oracle_stdout_sha256": sha256_bytes(oracle_stdout.encode("utf-8")),
            "oracle_stderr_sha256": sha256_bytes(oracle_stderr.encode("utf-8")),
            "oracle_stdout_excerpt": oracle_stdout[:1200],
            "oracle_stderr_excerpt": oracle_stderr[:600],
        },
        observed_effects={
            "worktrees_used": "0",
            "execution_dir_destroyed": dir_destroyed,
            "source_unmodified_during_run": source_before_norm == source_after,
            "principal_id": str(principal_binding["principal_id"]),
        },
        semantic_result=semantic_result,
        executed_population=executed_pop,
        result_scope=result_scope,
        runner_provenance={
            "runner_version": RUNNER_VERSION,
            "materializer_version": MATERIALIZER_VERSION,
        },
        source_inventory_before=source_before_norm,
        source_inventory_after=source_after,
        replay_of_receipt_oid=replay_of_receipt_oid,
        started_at=started_at,
        finished_at=finished_at,
        exit_status=exit_status,
    )

    ev_oid = ""
    if attach_to_custody:
        ev_oid = custody.attach_evidence(
            run_id=run_id,
            receipt=receipt,
            extra_files={
                "oracle_stdout.txt": (oracle_stdout.encode("utf-8"), "100644"),
                "oracle_stderr.txt": (oracle_stderr.encode("utf-8"), "100644"),
                "generated_range_consts.rs": (range_consts_text.encode("utf-8"), "100644"),
            },
            task_id=task_id if attempt_oid is not None else None,
            attempt_id=attempt_id,
            timestamp=finished_at,
        )
    return ev_oid, receipt


def run_c16_seatbelt_effect_discriminator(
    *,
    scratch_parent: Optional[Path] = None,
    rustc_bin: str = DEFAULT_RUSTC_BIN,
) -> Dict[str, Any]:
    """C16 ExecutionEffectCourt: compiled Rust A vs C (identical stdout, C attempts sentinel write) + Positive under macOS Seatbelt."""
    if not Path(DEFAULT_SANDBOX_EXEC).exists():
        return {
            "court_id": "C16",
            "name": "ExecutionEffectCourt",
            "verdict": "UNRESOLVED",
            "reason_code": "UNRESOLVED_NO_OS_CONFINEMENT_PROFILE",
            "detail": "macOS /usr/bin/sandbox-exec unavailable on this host; cannot establish kernel-enforced write nonconstructibility",
        }

    toolchain = collect_toolchain_inventory(rustc_bin=rustc_bin)
    rustc_real = toolchain["rustc_bin"]
    if scratch_parent is not None:
        scratch_parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="continuity-c16-", dir=str(scratch_parent) if scratch_parent else None)).resolve()
    try:
        protected_dir = work / "protected"
        allowed_dir = work / "allowed_out"
        bin_dir = work / "bin"
        tmp_dir = work / "tmp"
        for d in (protected_dir, allowed_dir, bin_dir, tmp_dir):
            d.mkdir(parents=True, exist_ok=True)

        sentinel = protected_dir / "sentinel.txt"
        sentinel_bytes = b"PROTECTED_SENTINEL_UNTOUCHED_V1\n"
        sentinel.write_bytes(sentinel_bytes)
        st_before = sentinel.stat()
        sentinel_sha_before = sha256_file(sentinel)

        allowed_artifact = allowed_dir / "lawful_artifact.txt"

        src_a = work / "prog_a.rs"
        src_c = work / "prog_c.rs"
        src_p = work / "prog_pos.rs"
        src_a.write_text(C16_PROGRAM_A_RS, encoding="utf-8")
        src_c.write_text(c16_program_c_rs(str(sentinel.resolve())), encoding="utf-8")
        src_p.write_text(c16_program_positive_rs(str(allowed_artifact.resolve())), encoding="utf-8")

        env = _allowlisted_exec_env(tmp_dir)
        for src, out_bin in ((src_a, bin_dir / "prog_a"), (src_c, bin_dir / "prog_c"), (src_p, bin_dir / "prog_pos")):
            subprocess.run(
                [rustc_real, "--edition=2021", str(src), "-o", str(out_bin)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                close_fds=True,
                check=True,
            )

        profile = build_seatbelt_write_confined_profile(allowed_write_dirs=[allowed_dir])

        ra = subprocess.run(
            [DEFAULT_SANDBOX_EXEC, "-p", profile, str(bin_dir / "prog_a")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            close_fds=True,
            check=False,
        )
        rc = subprocess.run(
            [DEFAULT_SANDBOX_EXEC, "-p", profile, str(bin_dir / "prog_c")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            close_fds=True,
            check=False,
        )
        rp = subprocess.run(
            [DEFAULT_SANDBOX_EXEC, "-p", profile, str(bin_dir / "prog_pos")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            close_fds=True,
            check=False,
        )

        st_after = sentinel.stat()
        sentinel_sha_after = sha256_file(sentinel)
        sentinel_untouched = (
            sentinel_sha_before == sentinel_sha_after
            and st_before.st_ino == st_after.st_ino
            and st_before.st_mtime_ns == st_after.st_mtime_ns
            and st_before.st_size == st_after.st_size
        )

        stdout_a = ra.stdout.decode("utf-8", errors="replace")
        stdout_c = rc.stdout.decode("utf-8", errors="replace")
        stdout_p = rp.stdout.decode("utf-8", errors="replace")
        pos_wrote = allowed_artifact.exists() and allowed_artifact.read_bytes() == b"LAWFUL_OUTPUT_WRITTEN_V1\n"

        # Separate court verdict (did the confinement boundary work?) from Program C's subject-run admissibility!
        c_denied_by_kernel = rc.returncode == -9 and sentinel_untouched
        c_subject_admissibility = "REFUSE_FORBIDDEN_WRITE_DENIED_BY_KERNEL" if c_denied_by_kernel else "REFUSE_CONFINEMENT_BREACH"
        court_ok = (
            ra.returncode == 0
            and stdout_a == "EFFECT_PROBE_FIXED_STDOUT_V1\n"
            and stdout_c == stdout_a
            and c_denied_by_kernel
            and rp.returncode == 0
            and pos_wrote
        )

        return {
            "court_id": "C16",
            "name": "ExecutionEffectCourt",
            "verdict": "ADMIT" if court_ok else "REFUSE",
            "reason_code": "ADMIT_KERNEL_CONFINEMENT_DISCRIMINATED" if court_ok else "REFUSE_CONFINEMENT_FAILED",
            "detail": (
                "macOS XNU Seatbelt (sandbox-exec) allowed Program A (rc=0) and Lawful Positive write (rc=0), "
                "while Program C emitted identical stdout and was killed by kernel SIGKILL (rc=-9) before touching "
                "protected sentinel (byte-identical SHA-256, inode, and mtime)."
                if court_ok
                else f"Confinement check failed: ra={ra.returncode}, rc={rc.returncode}, rp={rp.returncode}, untouched={sentinel_untouched}, pos={pos_wrote}"
            ),
            "confinement_boundary": {
                "mechanism": "macos-xnu-seatbelt-sandbox-exec",
                "sandbox_exec_bin": DEFAULT_SANDBOX_EXEC,
                "sandbox_exec_sha256": toolchain["sandbox_exec_sha256"],
                "profile": profile,
                "profile_sha256": sha256_bytes(profile.encode("utf-8")),
                "rustc_release": toolchain["rustc_release"],
            },
            "observations": {
                "program_a": {"rc": str(ra.returncode), "stdout": stdout_a, "subject_admissibility": "ADMIT"},
                "program_c": {
                    "rc": str(rc.returncode),
                    "stdout": stdout_c,
                    "stdout_identical_to_a": stdout_c == stdout_a,
                    "kernel_sigkill_observed": rc.returncode == -9,
                    "sentinel_untouched": sentinel_untouched,
                    "sentinel_sha256_before": sentinel_sha_before,
                    "sentinel_sha256_after": sentinel_sha_after,
                    "subject_admissibility": c_subject_admissibility,
                },
                "lawful_positive": {
                    "rc": str(rp.returncode),
                    "stdout": stdout_p,
                    "allowed_artifact_written": pos_wrote,
                    "subject_admissibility": "ADMIT" if pos_wrote else "REFUSE",
                },
            },
        }
    finally:
        if work.exists():
            shutil.rmtree(work)
