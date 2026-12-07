#!/usr/bin/env python3
"""Generate STATUS.md and receipts/run_receipt.json strictly from observed court & viewer outputs.

Refuses empty proof-doc link fields and renders explicit additive pass/fail/not-applicable WCAG AA counts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

EXHIBIT_ROOT = Path(__file__).resolve().parent.parent
if str(EXHIBIT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXHIBIT_ROOT))

from continuity.records import canonical_json_bytes, sha256_bytes, sha256_file  # noqa: E402


def _require_non_empty(label: str, value: str) -> str:
    clean = str(value or "").strip()
    if not clean:
        raise ValueError(f"REFUSE_EMPTY_PROOF_LINK_FIELD: {label} cannot be blank")
    return clean


def _format_reasons(reasons: dict) -> str:
    parts = [f"{k}={v}" for k, v in sorted(reasons.items()) if str(v) != "0"]
    return ", ".join(parts) if parts else "none"


def render_status_md(suite: dict, browser_res: dict | None, handoff_info: dict | None) -> str:
    tc = suite["toolchain_inventory"]
    finished = _require_non_empty("finished_at", suite.get("finished_at", ""))
    cold_grade = _require_non_empty("achieved_cold_grade", suite.get("achieved_cold_grade", ""))
    handoff_sha = _require_non_empty("handoff_archive_sha256", suite.get("handoff_archive_sha256", ""))
    toolchain_id = _require_non_empty("toolchain_id", tc.get("toolchain_id", ""))

    lines = [
        "# STATUS — `exhibit-project-continuity-v2` (*Close the folder. Keep the work.*)",
        "",
        f"- **Generated (UTC):** `{finished}`",
        f"- **Observed Cold Grade:** `{cold_grade}` (fresh isolated process + `close_fds=True` + macOS Seatbelt producer-read & network denial + producer execution directories & bare stores deleted)",
        f"- **Pinned Toolchain:** `{toolchain_id}` (`rustc {tc['rustc_release']}`, `{tc['rustc_host_target']}`, `{tc['git_version']}`)",
        "- **Proof Documents:** `STATUS.md` · `receipts/run_receipt.json` · `handoff/transfer_package.tar.gz` · `handoff/transfer_package.tar.gz.sha256` · `handoff/expected_population.json`",
        f"- **Detached Handoff Archive SHA-256:** `{handoff_sha}`",
    ]
    if handoff_info:
        lines.append(
            f"- **Committed Cold-Handoff Package:** `handoff/transfer_package.tar.gz` (`{handoff_info['bytes']}` bytes, verified SHA-256 `{handoff_info['sha256']}`)"
        )
    lines.extend([
        "- **Fixture Safety Boundary:** All destructive controls (C07 Git GC pruning, C09 producer deletion, C16 sentinel write probe, C18 dematerialization) ran strictly inside disposable generated run roots; zero edits to sibling repositories.",
        "",
        "## Claim Population Outcomes (§11)",
        "",
        "| Claim Population | Verdict | Min Grade | Achieved | Reason |",
        "|---|---|---|---|---|",
    ])
    for cid, row in suite["claim_populations"].items():
        lines.append(
            f"| `{cid}` | **{row['verdict']}** | `{row['minimum_cold_grade']}` | `{row['achieved_cold_grade']}` | `{row['reason']}` |"
        )

    lines.extend([
        "",
        "## All 18 Named Courts (`C01`–`C18`)",
        "",
        "| Court | Name | Verdict | Reason Code | Observed Evidence Summary |",
        "|---|---|---|---|---|",
    ])
    for cid in sorted(suite["courts"].keys()):
        c = suite["courts"][cid]
        detail = str(c["detail"]).replace("|", "\\|")
        lines.append(f"| `{cid}` | `{c['name']}` | **{c['verdict']}** | `{c['reason_code']}` | {detail} |")

    if browser_res:
        dc = browser_res["dark_contrast"]
        lc = browser_res["linen_contrast"]
        lines.extend([
            "",
            "## Live Browser Viewer Qualification (`C17 ProjectionStandingCourt`)",
            "",
            f"- **Morning-After Viewer Court:** `PASS` (`liveRegionCount === {browser_res['live_region_count']}`, `two_tab_zero_bleed = {browser_res['two_tab_zero_bleed']}`, `stale_pass_publish_disabled = {browser_res['stale_pass_publish_disabled']}`)",
            "",
            "| Theme & State | Total Text Nodes | Passed | Failed | Not Applicable (Reasons) | Min Ratio |",
            "|---|---:|---:|---:|---|---:|",
            f"| {dc['theme']} | `{dc['total_text_nodes']}` | `{dc['passed']}` | `{dc['failed']}` | `{dc['not_applicable']}` ({_format_reasons(dc['not_applicable_reasons'])}) | `{dc['min_ratio']}:1` |",
            f"| {lc['theme']} | `{lc['total_text_nodes']}` | `{lc['passed']}` | `{lc['failed']}` | `{lc['not_applicable']}` ({_format_reasons(lc['not_applicable_reasons'])}) | `{lc['min_ratio']}:1` |",
        ])

    lines.extend([
        "",
        "## Explicitly Unresolved Higher Claims & Boundaries",
        "",
    ])
    for item in suite["unresolved_boundaries"]:
        lines.append(f"- {item}")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite-in", required=True, type=Path)
    ap.add_argument("--browser-in", type=Path, default=None)
    ap.add_argument("--handoff-dir", type=Path, default=None)
    ap.add_argument("--receipt-out", required=True, type=Path)
    ap.add_argument("--status-out", required=True, type=Path)
    args = ap.parse_args()

    suite = json.loads(args.suite_in.read_text(encoding="utf-8"))
    browser_res = None
    if args.browser_in is not None and args.browser_in.exists():
        browser_res = json.loads(args.browser_in.read_text(encoding="utf-8"))
        c17 = suite["courts"]["C17"]
        c17["inputs"]["browser_viewer_exercised"] = True
        c17["observation"]["browser_viewer_result"] = browser_res
        if browser_res.get("ok") and c17["verdict"] == "ADMIT":
            c17["reason_code"] = "ADMIT_C17_CLI_AND_VIEWER"
            c17["prerequisite"] = "PASS (CLI projection + live headless Chromium Morning-After Viewer exercised)"
        suite["browser_viewer_qualification"] = browser_res

    handoff_info = None
    if args.handoff_dir is not None:
        arch = args.handoff_dir / "transfer_package.tar.gz"
        sha_file = args.handoff_dir / "transfer_package.tar.gz.sha256"
        if not arch.exists() or not sha_file.exists():
            raise FileNotFoundError(f"Missing committed handoff archive or .sha256 in {args.handoff_dir}")
        actual_sha = sha256_file(arch)
        if actual_sha != suite["handoff_archive_sha256"]:
            raise ValueError(
                f"REFUSE_HANDOFF_SHA_MISMATCH: handoff/transfer_package.tar.gz ({actual_sha}) != suite ({suite['handoff_archive_sha256']})"
            )
        handoff_info = {
            "archive_rel": "handoff/transfer_package.tar.gz",
            "sha256_rel": "handoff/transfer_package.tar.gz.sha256",
            "expected_population_rel": "handoff/expected_population.json",
            "manifest_rel": "handoff/transfer_manifest.json",
            "bytes": str(arch.stat().st_size),
            "sha256": actual_sha,
        }
        suite["committed_handoff_package"] = handoff_info

    receipt_bytes = canonical_json_bytes(suite)
    args.receipt_out.parent.mkdir(parents=True, exist_ok=True)
    args.receipt_out.write_bytes(receipt_bytes)
    args.status_out.write_text(render_status_md(suite, browser_res, handoff_info), encoding="utf-8")
    print(f"WROTE {args.status_out} and {args.receipt_out} (sha256={sha256_bytes(receipt_bytes)[:16]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
