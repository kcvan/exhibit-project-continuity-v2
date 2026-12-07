"""Command-line interface for exhibit-project-continuity (§12.1 of Kite's build brief).

Supports all 9 specified CLI families:
  demo produce / demo cold-replay
  proposal inspect / proposal derive
  execution replay
  publication request
  retention verify
  transfer export / transfer import
  court run
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

from .courts import run_all_18_courts
from .demo import (
    DEFAULT_TASK_ID,
    RECIPE_ID,
    WICK_OPEN_QUESTION,
    inspect_proposal_view,
    make_world_manifest,
    open_custody,
    produce_storyboard,
    run_cold_receiver_ceremony,
)
from .fixtures import carrier_pocket_successor_files
from .policy import FIXTURE_PRINCIPALS
from .publication import attempt_ref, proposal_ref
from .records import canonical_json_bytes, parse_canonical_json_bytes
from .runner import collect_toolchain_inventory, execute_world_roundtrip
from .transfer import export_transfer_package, import_transfer_package, run_isolated_cold_subprocess


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False))


def _format_human_proposal_card(view: Dict[str, Any]) -> str:
    dims = view["standing_dimensions"]
    q = view["five_questions"]
    lines = [
        "=" * 74,
        f"{view['title']} — {dims['retention']['state']}",
        f"Attribution: {view['attribution']['display_name']} [{view['attribution']['principal_id']}]",
        f"Notice: {view['synthetic_fixture_notice']}",
        "-" * 74,
        f"1. Intent: {q['q1_intent_and_behavior']['intent']}",
        f"   Preserve: {q['q1_intent_and_behavior']['behavior_to_preserve']}",
        f"2. Exact edits: {q['q2_exact_edits']['change_description']}",
        f"3. Historical result: {dims['historical_evidence']['state']}",
        f"   Replay here:       {dims['new_replay']['state']}",
        f"4. Assessment basis:  {view['assessment_basis']}",
        f"   Publication:       {dims['current_publication']['state']}",
        f"   Current join:      {q['q4_why_unchanged_publication_blocked']['current_combination_range_court']['detail']}",
        f"5. Lineage:           {dims['lineage']['state']}",
    ]
    for oq in q["q5_open_questions_and_successors"]["open_questions"]:
        lines.append(f"   Open question:     {oq}")
    lines.append("=" * 74)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="continuity",
        description="Close the folder. Keep the work. Durable task records, Rust courts, and cold recovery.",
    )
    sub = p.add_subparsers(dest="family", required=True)

    # demo
    p_demo = sub.add_parser("demo", help="Storyboard producer and cold receiver ceremonies")
    sub_demo = p_demo.add_subparsers(dest="cmd", required=True)
    p_dp = sub_demo.add_parser("produce", help="Create isolated fixture repos, A/B race, and cold transfer bundle")
    p_dp.add_argument("--root", required=True, type=Path)
    p_dp.add_argument("--export-dir", type=Path, default=None)

    p_dc = sub_demo.add_parser("cold-replay", help="Execute fresh-process cold receiver ceremony")
    p_dc.add_argument("--archive", required=True, type=Path)
    p_dc.add_argument("--archive-sha256", required=True)
    p_dc.add_argument("--receiver-root", required=True, type=Path)
    p_dc.add_argument("--report-out", required=True, type=Path)
    p_dc.add_argument("--producer-deny-root", type=Path, default=None)
    p_dc.add_argument("--expected-population", type=Path, default=None)
    p_dc.add_argument("--cold-grade", default="C1")

    # proposal
    p_prop = sub.add_parser("proposal", help="Inspect retained proposals and derive attributed successors")
    sub_prop = p_prop.add_subparsers(dest="cmd", required=True)
    p_pi = sub_prop.add_parser("inspect", help="Render 5 questions + 5 standing dimensions for an attempt")
    p_pi.add_argument("--root", required=True, type=Path)
    p_pi.add_argument("--task", default=DEFAULT_TASK_ID)
    p_pi.add_argument("--attempt", required=True)
    p_pi.add_argument("--json", action="store_true")

    p_pd = sub_prop.add_parser("derive", help="Derive a separately attributed 16-bit successor from a predecessor attempt")
    p_pd.add_argument("--root", required=True, type=Path)
    p_pd.add_argument("--task", default=DEFAULT_TASK_ID)
    p_pd.add_argument("--predecessor", required=True)
    p_pd.add_argument("--attempt", required=True)
    p_pd.add_argument("--principal", default="fixture:pocket")

    # execution
    p_exec = sub.add_parser("execution", help="Replay pinned historical world through real rustc + external oracle")
    sub_exec = p_exec.add_subparsers(dest="cmd", required=True)
    p_er = sub_exec.add_parser("replay")
    p_er.add_argument("--root", required=True, type=Path)
    p_er.add_argument("--task", default=DEFAULT_TASK_ID)
    p_er.add_argument("--attempt", required=True)
    p_er.add_argument("--principal", default="fixture:reader")
    p_er.add_argument("--run-id", required=True)
    p_er.add_argument("--grade", default="C0")

    # publication
    p_pub = sub.add_parser("publication", help="Submit cut-bound publication request to the sole admitted route")
    sub_pub = p_pub.add_subparsers(dest="cmd", required=True)
    p_pr = sub_pub.add_parser("request")
    p_pr.add_argument("--root", required=True, type=Path)
    p_pr.add_argument("--task", default=DEFAULT_TASK_ID)
    p_pr.add_argument("--attempt", required=True)
    p_pr.add_argument("--expected-control", required=True)
    p_pr.add_argument("--principal", required=True)
    p_pr.add_argument("--request-id", required=True)
    p_pr.add_argument("--evidence", nargs="+", required=True)

    # retention
    p_ret = sub.add_parser("retention", help="Verify explicit retention roots and object closure")
    sub_ret = p_ret.add_subparsers(dest="cmd", required=True)
    p_rv = sub_ret.add_parser("verify")
    p_rv.add_argument("--root", required=True, type=Path)
    p_rv.add_argument("--task", default=DEFAULT_TASK_ID)
    p_rv.add_argument("--attempt", required=True)

    # transfer
    p_tr = sub.add_parser("transfer", help="Export or import self-contained Git bundle transfer packages")
    sub_tr = p_tr.add_subparsers(dest="cmd", required=True)
    p_te = sub_tr.add_parser("export")
    p_te.add_argument("--root", required=True, type=Path)
    p_te.add_argument("--out-dir", required=True, type=Path)
    p_te.add_argument("--cold-grade", default="C1")

    p_ti = sub_tr.add_parser("import")
    p_ti.add_argument("--archive", required=True, type=Path)
    p_ti.add_argument("--archive-sha256", required=True)
    p_ti.add_argument("--receiver-root", required=True, type=Path)

    # court
    p_ct = sub.add_parser("court", help="Execute all 18 named courts (C01-C18) and claim populations")
    sub_ct = p_ct.add_subparsers(dest="cmd", required=True)
    p_cr = sub_ct.add_parser("run")
    p_cr.add_argument("--run-root", required=True, type=Path)
    p_cr.add_argument("--out", required=True, type=Path)

    # internal fresh-process cold worker
    p_cw = sub.add_parser("_cold-worker", help=argparse.SUPPRESS)
    p_cw.add_argument("--archive", required=True, type=Path)
    p_cw.add_argument("--archive-sha256", required=True)
    p_cw.add_argument("--receiver-root", required=True, type=Path)
    p_cw.add_argument("--report-out", required=True, type=Path)
    p_cw.add_argument("--expected-population", type=Path, default=None)
    p_cw.add_argument("--cold-grade", default="C1")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.family == "demo" and args.cmd == "produce":
        res = produce_storyboard(args.root, export_dir=args.export_dir)
        _print_json(res)
        return 0

    if args.family == "demo" and args.cmd == "cold-replay":
        res = run_isolated_cold_subprocess(
            archive_path=args.archive,
            expected_archive_sha256=args.archive_sha256,
            receiver_root=args.receiver_root,
            report_out_path=args.report_out,
            producer_root_to_deny=args.producer_deny_root,
            expected_population_json=args.expected_population,
            cold_grade=args.cold_grade,
        )
        _print_json(res)
        return 0

    if args.family == "_cold-worker":
        exp_pop = None
        if args.expected_population is not None and args.expected_population.exists():
            exp_pop = parse_canonical_json_bytes(args.expected_population.read_bytes(), require_exact_canonical=False)
        res = run_cold_receiver_ceremony(
            archive_path=args.archive,
            expected_archive_sha256=args.archive_sha256,
            receiver_root=args.receiver_root,
            independent_expected_refs=exp_pop,
            cold_grade=args.cold_grade,
        )
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_bytes(canonical_json_bytes(res))
        return 0

    if args.family == "proposal" and args.cmd == "inspect":
        custody = open_custody(args.root)
        view = inspect_proposal_view(custody, task_id=args.task, attempt_id=args.attempt)
        if args.json:
            _print_json(view)
        else:
            print(_format_human_proposal_card(view))
        return 0

    if args.family == "proposal" and args.cmd == "derive":
        custody = open_custody(args.root)
        cur = custody.read_current_control()
        _pred_oid, pred = custody.read_attempt(args.task, args.predecessor)
        principal = FIXTURE_PRINCIPALS[args.principal]
        pred_carrier = next(r["commit_oid"] for r in pred["world_manifest"]["repositories"] if r["repo_id"] == "fixture-carrier")
        cur_consumer = next(r["commit_oid"] for r in cur.envelope["world_manifest"]["repositories"] if r["repo_id"] == "fixture-consumer")
        c_new, _ = custody.carrier_repo.commit_files(
            carrier_pocket_successor_files(),
            message=f"Derived successor {args.attempt} from {args.predecessor}",
            parents=[pred_carrier],
            author_name=principal["display_name"],
            author_email="successor@fixture.local",
        )
        tc = collect_toolchain_inventory()
        w_new = make_world_manifest(
            custody,
            carrier_commit=c_new,
            consumer_commit=cur_consumer,
            obligations_id=cur.authority_snapshot["obligation_population_id"],
            toolchain_id=tc["toolchain_id"],
        )
        oracle_oid, _, _ = custody.read_external_oracle()
        att_oid, att_rec = custody.retain_proposal(
            task_id=args.task,
            attempt_id=args.attempt,
            title=f"Successor of {args.predecessor} ({principal['display_name']})",
            attribution=principal,
            predecessor_attempt_ids=[args.predecessor],
            predecessor_relationship="successor-preserving-refactor",
            expected_control_oid=cur.control_oid,
            world_manifest=w_new,
            intent="Preserve predecessor refactoring while restoring 16-bit capacity for current project range.",
            behavior_to_preserve="Exact round-trip fidelity across current declared interval.",
            change_description="Retained structured CodecError helpers; restored 16-bit carrier contract.",
            obligation_population_id=cur.authority_snapshot["obligation_population_id"],
            recipe_locator={"recipe_id": RECIPE_ID, "oracle_commit_oid": oracle_oid},
            toolchain_locator={"toolchain_id": tc["toolchain_id"]},
            open_questions=[WICK_OPEN_QUESTION],
        )
        _print_json({"attempt_oid": att_oid, "attempt": att_rec})
        return 0

    if args.family == "execution" and args.cmd == "replay":
        custody = open_custody(args.root)
        cur = custody.read_current_control()
        att_oid, att = custody.read_attempt(args.task, args.attempt)
        view = inspect_proposal_view(custody, task_id=args.task, attempt_id=args.attempt)
        hist_oid = view["standing_dimensions"]["historical_evidence"]["receipt_oid"]
        ev_oid, rec = execute_world_roundtrip(
            custody,
            run_id=args.run_id,
            task_id=args.task,
            attempt_id=args.attempt,
            attempt_oid=att_oid,
            world_manifest=att["world_manifest"],
            principal_binding=FIXTURE_PRINCIPALS[args.principal],
            authority_snapshot=cur.authority_snapshot,
            obligation_manifest=cur.obligation_manifest,
            environment_grade=args.grade,
            replay_of_receipt_oid=hist_oid,
            result_scope="cli-historical-replay",
            scratch_parent=args.root / "scratch",
        )
        _print_json({"evidence_oid": ev_oid, "receipt": rec})
        return 0

    if args.family == "publication" and args.cmd == "request":
        custody = open_custody(args.root)
        ev_oid, rec = custody.submit_publication_request(
            request_id=args.request_id,
            task_id=args.task,
            attempt_id=args.attempt,
            expected_control_oid=args.expected_control,
            principal_binding=FIXTURE_PRINCIPALS[args.principal],
            evidence_oids=args.evidence,
        )
        _print_json({"publication_receipt_oid": ev_oid, "receipt": rec})
        return 0 if rec["verdict"] == "ADMIT" else 2

    if args.family == "retention" and args.cmd == "verify":
        custody = open_custody(args.root)
        view = inspect_proposal_view(custody, task_id=args.task, attempt_id=args.attempt)
        hyg = {rid: r.check_cold_hygiene() for rid, r in custody.all_repos().items()}
        out = {
            "attempt_ref": attempt_ref(args.task, args.attempt),
            "proposal_ref": proposal_ref(args.task, args.attempt),
            "retention": view["standing_dimensions"]["retention"],
            "repo_integrity": hyg,
        }
        _print_json(out)
        return 0 if view["standing_dimensions"]["retention"]["posture"] == "admitted" else 1

    if args.family == "transfer" and args.cmd == "export":
        custody = open_custody(args.root)
        out = export_transfer_package(custody, args.out_dir, intended_cold_grade=args.cold_grade)
        _print_json(out)
        return 0

    if args.family == "transfer" and args.cmd == "import":
        _, report = import_transfer_package(
            archive_path=args.archive,
            expected_archive_sha256=args.archive_sha256,
            receiver_root=args.receiver_root,
        )
        _print_json(report)
        return 0

    if args.family == "court" and args.cmd == "run":
        suite = run_all_18_courts(args.run_root)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(canonical_json_bytes(suite))
        summary = {
            "achieved_cold_grade": suite["achieved_cold_grade"],
            "courts": {k: {"verdict": v["verdict"], "reason_code": v["reason_code"]} for k, v in suite["courts"].items()},
            "claim_populations": {k: {"verdict": v["verdict"], "reason": v["reason"]} for k, v in suite["claim_populations"].items()},
        }
        _print_json(summary)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
