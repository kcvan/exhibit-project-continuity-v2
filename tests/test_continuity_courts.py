#!/usr/bin/env python3
"""Court Suite 1 — Python Acceptance Tests for C01-C18, Canonical Serialization & CLI Families."""

from __future__ import annotations

import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

EXHIBIT_ROOT = Path(__file__).resolve().parent.parent
if str(EXHIBIT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXHIBIT_ROOT))

from continuity.courts import run_all_18_courts  # noqa: E402
from continuity.runner import build_seatbelt_write_confined_profile  # noqa: E402
from continuity.toolchain import (  # noqa: E402
    darwin_user_temp_dir,
    is_macos_git_shim,
    is_rustup_proxy,
    resolve_git_bin,
    resolve_rustc_bin,
    xcrun_db_cache_regexes,
)
from continuity.records import (  # noqa: E402
    RecordValidationError,
    canonical_json_bytes,
    parse_canonical_json_bytes,
    validate_decimal_int,
    validate_ref_segment,
)


class TestContinuitySpecimen(unittest.TestCase):
    def test_01_canonical_serialization_and_strict_validators(self) -> None:
        # Duplicate JSON key MUST be rejected
        with self.assertRaises(RecordValidationError) as ctx_dup:
            parse_canonical_json_bytes(b'{"a":"1","a":"2"}')
        self.assertEqual(ctx_dup.exception.code, "REFUSE_DUPLICATE_JSON_KEY")

        # Non-canonical whitespace rejected when exact canonical required
        with self.assertRaises(RecordValidationError) as ctx_ws:
            parse_canonical_json_bytes(b'{"a": "1"}', require_exact_canonical=True)
        self.assertEqual(ctx_ws.exception.code, "REFUSE_NON_CANONICAL_BYTES")

        # Floating point disallowed in canonical records
        with self.assertRaises(RecordValidationError) as ctx_flt:
            canonical_json_bytes({"bad": 1.5})
        self.assertEqual(ctx_flt.exception.code, "REFUSE_NON_CANONICAL_FLOAT")

        # Decimal string integer validation rejects leading zero / raw int
        self.assertEqual(validate_decimal_int("0"), 0)
        self.assertEqual(validate_decimal_int("1000"), 1000)
        for bad in ("01", "+5", "1.0", 100, True):
            with self.assertRaises(RecordValidationError):
                validate_decimal_int(bad)

        # Bounded ref segment rejects traversal & lock suffix
        self.assertEqual(validate_ref_segment("attempt-wick-b"), "attempt-wick-b")
        for bad_seg in ("../evil", "a/b", "foo.lock", ".hidden", "UPPER"):
            with self.assertRaises(RecordValidationError):
                validate_ref_segment(bad_seg)

    def test_02_toolchain_shims_and_narrow_xcrun_allowlist(self) -> None:
        if platform.system() == "Darwin":
            self.assertTrue(is_macos_git_shim(Path("/usr/bin/git")))
            self.assertFalse(is_macos_git_shim(Path("/opt/homebrew/bin/git")))
            temp_dir = darwin_user_temp_dir()
            self.assertIsNotNone(temp_dir)
            patterns = xcrun_db_cache_regexes()
            self.assertEqual(len(patterns), 2)
            base = str(temp_dir)
            self.assertTrue(re.match(patterns[0], f"{base}/xcrun_db"))
            self.assertTrue(re.match(patterns[1], f"{base}/xcrun_db-SOg3Xl57"))
            self.assertFalse(re.match(patterns[1], f"{base}/xcrun_db-SOg3Xl5"))
            self.assertFalse(re.match(patterns[1], f"{base}/xcrun_db-SOg3Xl57x"))
            self.assertFalse(re.match(patterns[1], f"{base}/xcrun_db-SOg3Xl57/evil"))
            self.assertFalse(re.match(patterns[1], f"{base}/other-file"))

            profile = build_seatbelt_write_confined_profile(allowed_write_dirs=[Path("/tmp/continuity-test-allow")])
            self.assertIn("xcrun_db$", profile)
            self.assertIn("xcrun_db-" + "[A-Za-z0-9]" * 8 + "$", profile)
            self.assertNotIn(f'(subpath "{base}")', profile)
            self.assertIn('(deny file-write* (with send-signal SIGKILL) (regex #"^/"))', profile)

            probe_suffix = uuid.uuid4().hex[:8]
            probe_cases = (
                (probe_suffix, True),
                (probe_suffix[:7], False),
                (probe_suffix + "x", False),
            )
            for suffix, expected_allowed in probe_cases:
                probe = temp_dir / f"xcrun_db-{suffix}"
                if probe.exists():
                    probe.unlink()
                res = subprocess.run(
                    ["/usr/bin/sandbox-exec", "-p", profile, "/usr/bin/touch", str(probe)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    close_fds=True,
                    check=False,
                )
                self.assertEqual(res.returncode == 0, expected_allowed, f"unexpected Seatbelt result for {probe.name}")
                if probe.exists():
                    probe.unlink()

        self.assertTrue(is_rustup_proxy(Path("/tmp/example-home/.cargo/bin/rustc")))
        self.assertFalse(is_rustup_proxy(Path("/tmp/example-home/.rustup/toolchains/1.96.1-aarch64-apple-darwin/bin/rustc")))

        if platform.system() == "Darwin":
            with mock.patch("continuity.toolchain._candidate_paths", return_value=[Path("/usr/bin/git")]):
                with self.assertRaisesRegex(RuntimeError, "xcode-select trampoline.*bootstrap_macos"):
                    resolve_git_bin()

        with tempfile.TemporaryDirectory(prefix="test-rustup-proxy-") as td:
            proxy = Path(td) / ".cargo" / "bin" / "rustc"
            proxy.parent.mkdir(parents=True)
            proxy.write_text("#!/bin/sh\n", encoding="utf-8")
            proxy.chmod(0o755)
            with mock.patch("continuity.toolchain._candidate_paths", return_value=[proxy]):
                with self.assertRaisesRegex(RuntimeError, "rustup rustc proxy.*bootstrap_macos"):
                    resolve_rustc_bin()

    def test_03_all_18_courts_and_honest_claim_populations(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test-c18-") as td:
            suite = run_all_18_courts(Path(td))
            courts = suite["courts"]
            seatbelt_available = Path("/usr/bin/sandbox-exec").exists()
            self.assertEqual(len(courts), 18)
            for idx in range(1, 19):
                cid = f"C{idx:02d}"
                self.assertIn(cid, courts)
                expected = "ADMIT"
                if cid == "C16" and not seatbelt_available:
                    expected = "UNRESOLVED"
                self.assertEqual(
                    courts[cid]["verdict"],
                    expected,
                    f"{cid} ({courts[cid]['name']}) failed: {courts[cid]['reason_code']} — {courts[cid]['detail']}",
                )

            claims = suite["claim_populations"]
            self.assertEqual(claims["trusted_host_continuity"]["verdict"], "ADMIT")
            self.assertEqual(claims["readable_recovered_work"]["verdict"], "ADMIT")
            if seatbelt_available:
                self.assertEqual(claims["qualified_execution_confinement"]["verdict"], "ADMIT")
            else:
                self.assertEqual(claims["qualified_execution_confinement"]["verdict"], "UNRESOLVED")
                self.assertIn("C16", claims["qualified_execution_confinement"]["reason"])
            # Honesty checks: C3 independent host & production Crown conformance MUST stay UNRESOLVED!
            self.assertEqual(claims["independent_machine_recovery"]["verdict"], "UNRESOLVED")
            self.assertIn("achieved C1", claims["independent_machine_recovery"]["reason"])
            self.assertEqual(claims["production_crown_conformance"]["verdict"], "UNRESOLVED")

            # Specific key witnesses
            self.assertEqual(courts["C07"]["observation"]["orphan_carrier_pruned"], True)
            self.assertEqual(courts["C07"]["observation"]["orphan_coord_pruned"], True)
            self.assertEqual(courts["C12"]["observation"]["counterexample"]["witness"], "256")
            if seatbelt_available:
                self.assertEqual(courts["C16"]["observation"]["program_c"]["kernel_sigkill_observed"], True)
                self.assertEqual(courts["C16"]["observation"]["program_c"]["sentinel_untouched"], True)

    def test_04_cli_families_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test-cli-") as td:
            root = Path(td)
            prod_root = root / "prod"
            export_dir = root / "export"
            recv_root = root / "recv"
            report_out = root / "cold_report.json"

            def _cli(*args: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [sys.executable, "-B", "-m", "continuity.cli", *args],
                    cwd=str(EXHIBIT_ROOT),
                    capture_output=True,
                    text=True,
                    check=True,
                )

            r_prod = _cli("demo", "produce", "--root", str(prod_root), "--export-dir", str(export_dir))
            prod_data = json.loads(r_prod.stdout)
            archive = prod_data["transfer"]["archive_path"]
            archive_sha = prod_data["transfer"]["detached_archive_sha256"]

            # Inspect Wick's alternative via human-readable CLI card
            r_insp = _cli("proposal", "inspect", "--root", str(prod_root), "--attempt", "attempt-wick-b")
            self.assertIn("Wick's alternative", r_insp.stdout)
            self.assertIn("1000", r_insp.stdout)

            # Verify retention via CLI
            r_ret = _cli("retention", "verify", "--root", str(prod_root), "--attempt", "attempt-wick-b")
            ret_data = json.loads(r_ret.stdout)
            self.assertEqual(ret_data["retention"]["posture"], "admitted")

            # Run isolated cold-replay via CLI
            r_cold = _cli(
                "demo",
                "cold-replay",
                "--archive",
                archive,
                "--archive-sha256",
                archive_sha,
                "--receiver-root",
                str(recv_root),
                "--report-out",
                str(report_out),
                "--producer-deny-root",
                str(prod_root),
            )
            cold_data = json.loads(r_cold.stdout)
            self.assertTrue(cold_data["ok"])
            self.assertEqual(cold_data["cold_grade_achieved"], "C1")

            # Replay via CLI inside cold receiver
            r_rep = _cli(
                "execution",
                "replay",
                "--root",
                str(recv_root),
                "--attempt",
                "attempt-wick-b",
                "--principal",
                "fixture:reader",
                "--run-id",
                "run-cli-extra-replay",
            )
            rep_data = json.loads(r_rep.stdout)
            self.assertEqual(rep_data["receipt"]["semantic_result"], "ADMIT")
            self.assertEqual(rep_data["receipt"]["executed_population"]["checked_codec"], "101")


if __name__ == "__main__":
    unittest.main()
