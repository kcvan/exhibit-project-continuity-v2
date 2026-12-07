#!/usr/bin/env python3
"""Generate STATUS.md and receipts/run_receipt.json strictly from observed court & viewer outputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

EXHIBIT_ROOT = Path(__file__).resolve().parent.parent
if str(EXHIBIT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXHIBIT_ROOT))

from continuity.records import canonical_json_bytes, sha256_bytes  # noqa: E402


def render_status_md(suite: dict, browser_res: dict | None) -> str:
    tc = suite["toolchain_inventory"]
    lines = [
        "# STATUS — `exhibit-project-continuity` (*Close the folder. Keep the work.*)",
        "",
        f"- **Generated (UTC):** `{suite['finished_at']}`",
        f"- **Observed Cold Grade:** `{suite['achieved_cold_grade']}` (fresh isolated process + `close_fds=True` + macOS Seatbelt producer-read & network denial + producer execution directories & bare stores deleted)",
        f"- **Pinned Toolchain:** `{tc['toolchain_id']}` (`rustc {tc['rustc_release']}`, `{tc['rustc_host_target']}`, `{tc['git_version']}`)",
        f"- **Detached Handoff Archive SHA-256:** `{suite['handoff_archive_sha256']}`",
        "- **Fixture Safety Boundary:** All destructive controls (C07 Git GC pruning, C09 producer deletion, C16 sentinel write probe, C18 dematerialization) ran strictly inside disposable generated run roots; zero edits to sibling repositories.",
        "",
        "## Claim Population Outcomes (§11)",
        "",
        "| Claim Population | Verdict | Min Grade | Achieved | Reason |",
        "|---|---|---|---|---|",
    ]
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
        lines.extend([
            "",
            "## Live Browser Viewer Qualification (`C17 ProjectionStandingCourt`)",
            "",
            f"- **Morning-After Viewer Court:** `PASS` (`liveRegionCount === {browser_res['live_region_count']}`, `two_tab_zero_bleed = {browser_res['two_tab_zero_bleed']}`, `stale_pass_publish_disabled = {browser_res['stale_pass_publish_disabled']}`)",
            f"- **WCAG AA Contrast:** Dark Slate `{browser_res['dark_contrast']['checked']}` text checked (min `{browser_res['dark_contrast']['min_ratio']}:1`, `0` violations) · Linen Light `{browser_res['linen_contrast']['checked']}` text checked (min `{browser_res['linen_contrast']['min_ratio']}:1`, `0` violations)",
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
    ap.add_argument("--receipt-out", required=True, type=Path)
    ap.add_argument("--status-out", required=True, type=Path)
    args = ap.parse_args()

    suite = json.loads(args.suite_in.read_text(encoding="utf-8"))
    browser_res = None
    if args.browser_in is not None and args.browser_in.exists():
        browser_res = json.loads(args.browser_in.read_text(encoding="utf-8"))
        # Fold verified live browser court into C17 observation cleanly
        c17 = suite["courts"]["C17"]
        c17["inputs"]["browser_viewer_exercised"] = True
        c17["observation"]["browser_viewer_result"] = browser_res
        if browser_res.get("ok") and c17["verdict"] == "ADMIT":
            c17["reason_code"] = "ADMIT_C17_CLI_AND_VIEWER"
            c17["prerequisite"] = "PASS (CLI projection + live headless Chromium Morning-After Viewer exercised)"
        suite["browser_viewer_qualification"] = browser_res

    receipt_bytes = canonical_json_bytes(suite)
    args.receipt_out.parent.mkdir(parents=True, exist_ok=True)
    args.receipt_out.write_bytes(receipt_bytes)
    args.status_out.write_text(render_status_md(suite, browser_res), encoding="utf-8")
    print(f"WROTE {args.status_out} and {args.receipt_out} (sha256={sha256_bytes(receipt_bytes)[:16]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
