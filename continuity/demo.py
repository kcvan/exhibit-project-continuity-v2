"""End-to-end 9-step Morning-After Storyboard (producer -> transfer -> cold receiver -> successor)
and readable 5-question / 5-status-dimension proposal projection builder.
"""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .fixtures import (
    carrier_k0_files,
    carrier_pocket_successor_files,
    carrier_wick_b_files,
    consumer_aster_a_files,
    consumer_k0_files,
)
from .object_store import BareRepo
from .policy import FIXTURE_PRINCIPALS, check_principal_authorization
from .publication import (
    CURRENT_CONTROL_REF,
    ORACLE_PIN_REF,
    ContinuityCustody,
    attempt_ref,
    evaluate_declared_range_court,
    evidence_ref,
    proposal_ref,
    utc_now_iso,
)
from .records import build_world_manifest, sha256_canonical
from .runner import collect_toolchain_inventory, execute_world_roundtrip
from .transfer import export_transfer_package, import_transfer_package

DEFAULT_TASK_ID = "task-carrier-evolution"
RECIPE_ID = "rust-roundtrip-recipe.v1"

WICK_OPEN_QUESTION = (
    "Can we recover Wick's compact 8-bit storage benefit using another encoding "
    "(e.g., variable-length encoding with a new contract and court) that still supports the expanded 0-1000 range?"
)


def open_custody(root_dir: Path, *, assessment_basis: str = "live-fixture-authority") -> ContinuityCustody:
    repos_dir = Path(root_dir).resolve() / "repos"
    return ContinuityCustody(
        carrier_repo=BareRepo(repos_dir / "fixture-carrier.git", "fixture-carrier", object_format="sha256"),
        consumer_repo=BareRepo(repos_dir / "fixture-consumer.git", "fixture-consumer", object_format="sha256"),
        coord_repo=BareRepo(repos_dir / "fixture-coordination.git", "fixture-coordination", object_format="sha256"),
        assessment_basis=assessment_basis,
    )


def make_world_manifest(
    custody: ContinuityCustody,
    *,
    carrier_commit: str,
    consumer_commit: str,
    obligations_id: str,
    toolchain_id: str,
) -> Dict[str, Any]:
    carrier_tree = custody.carrier_repo.read_commit_tree(carrier_commit)
    consumer_tree = custody.consumer_repo.read_commit_tree(consumer_commit)
    carrier_contract = custody.carrier_repo.read_json_from_commit(carrier_commit, "contract.json")
    consumer_reqs = custody.consumer_repo.read_json_from_commit(consumer_commit, "requirements.json")
    return build_world_manifest(
        repositories=[
            {
                "repo_id": "fixture-carrier",
                "object_format": "sha256",
                "commit_oid": carrier_commit,
                "tree_oid": carrier_tree,
            },
            {
                "repo_id": "fixture-consumer",
                "object_format": "sha256",
                "commit_oid": consumer_commit,
                "tree_oid": consumer_tree,
            },
        ],
        obligations_id=obligations_id,
        recipe_id=RECIPE_ID,
        toolchain_id=toolchain_id,
        contracts={
            "carrier": carrier_contract,
            "consumer": consumer_reqs,
        },
        required_inputs=[
            {"repo_id": "fixture-carrier", "files": ["contract.json", "src/lib.rs"]},
            {"repo_id": "fixture-consumer", "files": ["requirements.json", "src/lib.rs"]},
        ],
    )


def produce_storyboard(producer_root: Path, *, export_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Execute Steps 1-5 of the storyboard in a fresh isolated producer run root."""
    producer_root = Path(producer_root).resolve()
    if producer_root.exists():
        shutil.rmtree(producer_root)
    producer_root.mkdir(parents=True, exist_ok=True)
    scratch = producer_root / "scratch"
    custody = open_custody(producer_root, assessment_basis="producer-fixture-authority")
    custody.init_all_bare_stores()

    oracle_oid, oracle_meta = custody.pin_external_oracle()
    toolchain = collect_toolchain_inventory()
    toolchain_id = toolchain["toolchain_id"]

    # Step 1: Establish base K0 (0..=100, 16-bit)
    c_k0, _ = custody.carrier_repo.commit_files(
        carrier_k0_files(),
        message="Base K0: 16-bit big-endian unsigned carrier",
        author_name="Fixture Operator (synthetic fixture)",
        author_email="operator@fixture.local",
        timestamp="2026-12-06T22:00:00Z",
    )
    u_k0, _ = custody.consumer_repo.commit_files(
        consumer_k0_files(),
        message="Base K0: consumer requiring 0..=100",
        author_name="Fixture Operator (synthetic fixture)",
        author_email="operator@fixture.local",
        timestamp="2026-12-06T22:00:00Z",
    )
    # Retain base source refs explicitly
    custody.carrier_repo.create_ref_absent(proposal_ref(DEFAULT_TASK_ID, "base-k0"), c_k0)
    custody.consumer_repo.create_ref_absent(proposal_ref(DEFAULT_TASK_ID, "base-k0"), u_k0)

    # Bootstrap temporary policy to get obligations_id & run real rustc on K0
    from .policy import build_authority_snapshot

    snap_k0, ob_k0 = build_authority_snapshot(policy_revision="pol-v1", adopted_at="2026-12-06T22:00:00Z")
    w0 = make_world_manifest(
        custody,
        carrier_commit=c_k0,
        consumer_commit=u_k0,
        obligations_id=snap_k0["obligation_population_id"],
        toolchain_id=toolchain_id,
    )
    k0_ev_oid, k0_receipt = execute_world_roundtrip(
        custody,
        run_id="run-base-k0",
        task_id=DEFAULT_TASK_ID,
        attempt_id="base-k0",
        attempt_oid=None,
        world_manifest=w0,
        principal_binding=FIXTURE_PRINCIPALS["fixture:operator"],
        authority_snapshot=snap_k0,
        obligation_manifest=ob_k0,
        environment_grade="C0",
        result_scope="base-qualification",
        scratch_parent=scratch,
    )
    assert k0_receipt["semantic_result"] == "ADMIT", f"Base K0 failed: {k0_receipt}"

    k0_state = custody.bootstrap_k0(
        world_manifest=w0,
        evidence_oids=[k0_ev_oid],
        policy_revision="pol-v1",
        timestamp="2026-12-06T22:00:00Z",
    )

    # Step 2a: Aster's Proposal A (consumer 0..=1000, carrier 16-bit)
    u_a, _ = custody.consumer_repo.commit_files(
        consumer_aster_a_files(),
        message="Aster A (synthetic fixture): expand consumer requirement to 0..=1000",
        parents=[u_k0],
        author_name=FIXTURE_PRINCIPALS["fixture:aster"]["display_name"],
        author_email="aster@fixture.local",
        timestamp="2026-12-06T22:01:00Z",
    )
    w_a = make_world_manifest(
        custody,
        carrier_commit=c_k0,
        consumer_commit=u_a,
        obligations_id=k0_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain_id,
    )
    a_attempt_oid, a_attempt = custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-aster-a",
        title="Aster's range expansion (0-1000)",
        attribution=FIXTURE_PRINCIPALS["fixture:aster"],
        predecessor_attempt_ids=[],
        predecessor_relationship="origin",
        expected_control_oid=k0_state.control_oid,
        world_manifest=w_a,
        intent="Expand the project's required integer range from 0-100 to 0-1000 for upcoming consumer workloads.",
        behavior_to_preserve="Exact round-trip fidelity across every integer in the declared consumer interval.",
        change_description="Updated fixture-consumer/requirements.json (required_max: 100 -> 1000) and clarified roundtrip_app.",
        obligation_population_id=k0_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID, "oracle_commit_oid": oracle_oid},
        toolchain_locator={"toolchain_id": toolchain_id},
        open_questions=[],
        timestamp="2026-12-06T22:01:00Z",
    )
    a_ev_oid, a_receipt = execute_world_roundtrip(
        custody,
        run_id="run-hist-aster-a",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-aster-a",
        attempt_oid=a_attempt_oid,
        world_manifest=w_a,
        principal_binding=FIXTURE_PRINCIPALS["fixture:aster"],
        authority_snapshot=k0_state.authority_snapshot,
        obligation_manifest=k0_state.obligation_manifest,
        environment_grade="C0",
        result_scope="historical-qualification",
        scratch_parent=scratch,
    )
    assert a_receipt["semantic_result"] == "ADMIT", f"Aster A failed: {a_receipt}"

    # Step 2b: Wick's Proposal B (carrier refactor + 8-bit width against K0's 0..=100)
    c_b, _ = custody.carrier_repo.commit_files(
        carrier_wick_b_files(),
        message="Wick B (synthetic fixture): structured CodecError refactor + compact 8-bit storage",
        parents=[c_k0],
        author_name=FIXTURE_PRINCIPALS["fixture:wick"]["display_name"],
        author_email="wick@fixture.local",
        timestamp="2026-12-06T22:02:00Z",
    )
    w_b = make_world_manifest(
        custody,
        carrier_commit=c_b,
        consumer_commit=u_k0,
        obligations_id=k0_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain_id,
    )
    b_attempt_oid, b_attempt = custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        title="Wick's alternative (CodecError refactor + 8-bit storage)",
        attribution=FIXTURE_PRINCIPALS["fixture:wick"],
        predecessor_attempt_ids=[],
        predecessor_relationship="origin",
        expected_control_oid=k0_state.control_oid,
        world_manifest=w_b,
        intent="Reduce carrier storage by half (16-bit -> 8-bit) and introduce typed CodecError + checked helpers while preserving 0-100 round-trip fidelity.",
        behavior_to_preserve="Exact round-trip fidelity for every integer in the K0 0-100 requirement interval with explicit structured errors.",
        change_description="Refactored fixture-carrier/src/lib.rs with CodecError, checked_encode, checked_decode; narrowed carrier contract to 8-bit unsigned big-endian.",
        obligation_population_id=k0_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID, "oracle_commit_oid": oracle_oid},
        toolchain_locator={"toolchain_id": toolchain_id},
        open_questions=[WICK_OPEN_QUESTION],
        timestamp="2026-12-06T22:02:00Z",
    )
    b_ev_oid, b_receipt = execute_world_roundtrip(
        custody,
        run_id="run-hist-wick-b",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        attempt_oid=b_attempt_oid,
        world_manifest=w_b,
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        authority_snapshot=k0_state.authority_snapshot,
        obligation_manifest=k0_state.obligation_manifest,
        environment_grade="C0",
        result_scope="historical-qualification",
        scratch_parent=scratch,
    )
    assert b_receipt["semantic_result"] == "ADMIT", f"Wick B failed on K0: {b_receipt}"

    # Step 3: Publish Aster's A -> advances refs/crown/current from K0 to K1
    pub_a_oid, pub_a_rec = custody.submit_publication_request(
        request_id="req-publish-aster-a",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-aster-a",
        expected_control_oid=k0_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:aster"],
        evidence_oids=[a_ev_oid],
        label="K1",
        timestamp="2026-12-06T22:03:00Z",
    )
    assert pub_a_rec["verdict"] == "ADMIT", f"Aster A publish failed: {pub_a_rec}"
    k1_oid = pub_a_rec["resulting_control_oid"]

    # Step 4: Refuse Wick's unchanged B against K0 -> REFUSE_STALE_CONTROL_CUT (B remains retained!)
    pub_b_oid, pub_b_rec = custody.submit_publication_request(
        request_id="req-publish-wick-b-stale",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        expected_control_oid=k0_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        evidence_oids=[b_ev_oid],
        timestamp="2026-12-06T22:04:00Z",
    )
    assert pub_b_rec["verdict"] == "REFUSE" and pub_b_rec["reason_code"] == "REFUSE_STALE_CONTROL_CUT"
    assert custody.read_current_control().control_oid == k1_oid

    # Step 5: Remove every disposable scratch execution directory & export cold transfer package
    if scratch.exists():
        shutil.rmtree(scratch)
    remaining_exec_dirs = [p.name for p in producer_root.iterdir() if p.name.startswith("continuity-exec-")]
    assert len(remaining_exec_dirs) == 0

    expected_population_refs = {
        "fixture-carrier": [
            proposal_ref(DEFAULT_TASK_ID, "base-k0"),
            proposal_ref(DEFAULT_TASK_ID, "attempt-aster-a"),
            proposal_ref(DEFAULT_TASK_ID, "attempt-wick-b"),
        ],
        "fixture-consumer": [
            proposal_ref(DEFAULT_TASK_ID, "base-k0"),
            proposal_ref(DEFAULT_TASK_ID, "attempt-aster-a"),
            proposal_ref(DEFAULT_TASK_ID, "attempt-wick-b"),
        ],
        "fixture-coordination": [
            CURRENT_CONTROL_REF,
            ORACLE_PIN_REF,
            attempt_ref(DEFAULT_TASK_ID, "attempt-aster-a"),
            attempt_ref(DEFAULT_TASK_ID, "attempt-wick-b"),
            evidence_ref("run-base-k0"),
            evidence_ref("run-hist-aster-a"),
            evidence_ref("run-hist-wick-b"),
        ],
    }

    pkg_dir = Path(export_dir).resolve() if export_dir else (producer_root / "transfer_out")
    transfer_info = export_transfer_package(
        custody,
        pkg_dir,
        intended_cold_grade="C1",
        expected_population_refs=expected_population_refs,
        timestamp="2026-12-06T22:05:00Z",
    )

    return {
        "task_id": DEFAULT_TASK_ID,
        "producer_root": str(producer_root),
        "k0_control_oid": k0_state.control_oid,
        "k1_control_oid": k1_oid,
        "carrier_k0_oid": c_k0,
        "consumer_k0_oid": u_k0,
        "consumer_aster_a_oid": u_a,
        "carrier_wick_b_oid": c_b,
        "aster_a_attempt_oid": a_attempt_oid,
        "wick_b_attempt_oid": b_attempt_oid,
        "aster_a_exec_oid": a_ev_oid,
        "wick_b_exec_oid": b_ev_oid,
        "aster_a_pub_oid": pub_a_oid,
        "wick_b_stale_pub_oid": pub_b_oid,
        "oracle_commit_oid": oracle_oid,
        "oracle_meta": oracle_meta,
        "expected_population_refs": expected_population_refs,
        "transfer": transfer_info,
        "worktrees_used": 0,
        "remaining_exec_dirs": remaining_exec_dirs,
    }


def inspect_proposal_view(
    custody: ContinuityCustody,
    *,
    task_id: str,
    attempt_id: str,
) -> Dict[str, Any]:
    """Recover the 5 human questions + 5 separate standing dimensions purely from retained Git records."""
    attempt_oid, attempt = custody.read_attempt(task_id, attempt_id)
    cur_state = custody.read_current_control()
    cur_label = cur_state.envelope["label"]

    # Check source retention closure across both source repos
    pref = proposal_ref(task_id, attempt_id)
    retention_checks: Dict[str, Any] = {}
    retention_ok = True
    for rspec in attempt["world_manifest"]["repositories"]:
        rid = str(rspec["repo_id"])
        repo = custody.source_repos[rid]
        ref_oid = repo.resolve_ref(pref)
        obj_ok = repo.cat_file_exists(str(rspec["commit_oid"])) and repo.read_commit_tree(str(rspec["commit_oid"])) == str(rspec["tree_oid"])
        ok = (ref_oid == str(rspec["commit_oid"])) and obj_ok
        retention_ok = retention_ok and ok
        retention_checks[rid] = {
            "proposal_ref": pref,
            "ref_oid": ref_oid,
            "expected_commit_oid": rspec["commit_oid"],
            "tree_oid": rspec["tree_oid"],
            "verified": ok,
        }

    # Compute exact unified diffs vs the attempt's expected base control world
    base_state = custody.read_control_by_oid(attempt["expected_control_oid"])
    base_repos = {r["repo_id"]: r["commit_oid"] for r in base_state.envelope["world_manifest"]["repositories"]}
    diffs: Dict[str, str] = {}
    for rspec in attempt["world_manifest"]["repositories"]:
        rid = str(rspec["repo_id"])
        base_cid = base_repos.get(rid)
        cand_cid = str(rspec["commit_oid"])
        if base_cid and base_cid != cand_cid:
            diffs[rid] = custody.source_repos[rid].diff_commits_unified(base_cid, cand_cid)

    # Discover ALL attached historical, replay & publication receipts from versioned TaskRecord index
    latest_task_pair = custody.read_latest_task_record(task_id)
    historical_receipts: List[Dict[str, Any]] = []
    replay_receipts: List[Dict[str, Any]] = []
    publication_receipts: List[Dict[str, Any]] = []
    successors: List[Dict[str, Any]] = []

    if latest_task_pair is not None:
        _t_oid, task_rec = latest_task_pair
        for a_idx in task_rec["attempts"]:
            other_oid, other_rec = custody.read_attempt(task_id, a_idx["attempt_id"])
            if attempt_id in other_rec.get("predecessor_attempt_ids", []) and str(
                other_rec.get("predecessor_relationship", "")
            ).startswith("successor"):
                successors.append({
                    "attempt_id": a_idx["attempt_id"],
                    "attempt_oid": other_oid,
                    "title": other_rec["title"],
                    "attribution": other_rec["attribution"],
                    "relationship": other_rec["predecessor_relationship"],
                })
        for ev_entry in task_rec["evidence_index"]:
            if ev_entry.get("attempt_id") != attempt_id:
                continue
            ev_oid = str(ev_entry["evidence_oid"])
            if not custody.coord_repo.cat_file_exists(ev_oid):
                continue
            rec = custody.coord_repo.read_json_from_commit(ev_oid, "receipt.json")
            item = {"evidence_oid": ev_oid, "evidence_ref": ev_entry["evidence_ref"], "receipt": rec}
            if rec.get("schema") == "execution-receipt.v1":
                if rec.get("replay_of_receipt_oid"):
                    replay_receipts.append(item)
                else:
                    historical_receipts.append(item)
            elif rec.get("schema") == "publication-receipt.v1":
                publication_receipts.append(item)

    # Assess current combination against current control's consumer requirements (C11 DeclaredRangeCourt)
    cand_carrier_contract, cand_consumer_reqs = custody.read_source_contracts(attempt["world_manifest"])
    cur_carrier_contract, cur_consumer_reqs = custody.read_source_contracts(cur_state.envelope["world_manifest"])
    current_join_range = evaluate_declared_range_court(
        carrier_contract=cand_carrier_contract,
        consumer_requirements=cur_consumer_reqs,
        obligation_manifest=cur_state.obligation_manifest,
    )

    # Determine distinct standing dimensions (NEVER collapse historical PASS into current publish standing!)
    is_published_at_current = cur_state.envelope.get("accepted_attempt_id") == attempt_id
    published_in_history_label: Optional[str] = None
    for cid in custody.coord_repo.walk_first_parent_chain(cur_state.control_oid):
        c_env = custody.coord_repo.read_json_from_commit(cid, "control_envelope.json")
        if c_env.get("accepted_attempt_id") == attempt_id:
            published_in_history_label = f"{c_env['label']} ({cid[:12]})"
            break

    stale_against_current = attempt["expected_control_oid"] != cur_state.control_oid
    if is_published_at_current:
        pub_standing = {
            "state": f"Admitted at {cur_label}",
            "posture": "admitted",
            "can_publish_unchanged": False,
            "reason": f"Already admitted as current control {cur_label} ({cur_state.control_oid[:12]}).",
        }
    elif published_in_history_label is not None:
        pub_standing = {
            "state": f"Previously admitted at {published_in_history_label}; superseded by {cur_label}",
            "posture": "admitted",
            "can_publish_unchanged": False,
            "reason": f"Originally published at {published_in_history_label}; current control is now {cur_label}.",
        }
    elif stale_against_current:
        pub_standing = {
            "state": f"Refused against {custody.assessment_basis}: stale control",
            "posture": "refused",
            "can_publish_unchanged": False,
            "reason": (
                f"Attempt names expected control {attempt['expected_control_oid'][:12]} ({base_state.envelope['label']}), "
                f"but current control is {cur_label} ({cur_state.control_oid[:12]}). "
                "Historical PASS does not authorize publication against today's project."
            ),
        }
    elif current_join_range["verdict"] != "ADMIT":
        pub_standing = {
            "state": f"Refused against {custody.assessment_basis}: obligation refused",
            "posture": "refused",
            "can_publish_unchanged": False,
            "reason": current_join_range["detail"],
        }
    else:
        pub_standing = {
            "state": f"Not yet published against {cur_label}",
            "posture": "held",
            "can_publish_unchanged": True,
            "reason": "Expected control matches current control and declared range fits.",
        }

    hist_standing = (
        {
            "state": f"Recorded {historical_receipts[-1]['receipt']['semantic_result']} for {cand_consumer_reqs['required_min']}-{cand_consumer_reqs['required_max']} ({historical_receipts[-1]['receipt']['executed_population'].get('checked_codec')} checked)",
            "posture": "admitted" if historical_receipts[-1]["receipt"]["semantic_result"] == "ADMIT" else "refused",
            "receipt_oid": historical_receipts[-1]["evidence_oid"],
        }
        if historical_receipts
        else {"state": "Evidence unavailable", "posture": "held", "receipt_oid": None}
    )

    replay_standing = (
        {
            "state": (
                f"Reproduced here ({replay_receipts[-1]['receipt']['environment_grade']}, new receipt {replay_receipts[-1]['evidence_oid'][:12]})"
                if replay_receipts[-1]["receipt"]["semantic_result"] == "ADMIT"
                else f"Replay refused ({replay_receipts[-1]['receipt']['environment_grade']})"
            ),
            "posture": "admitted" if replay_receipts[-1]["receipt"]["semantic_result"] == "ADMIT" else "refused",
            "receipt_oid": replay_receipts[-1]["evidence_oid"],
        }
        if replay_receipts
        else {"state": "Not run on this receiver yet", "posture": "held", "receipt_oid": None}
    )

    lineage_text = (
        f"Successor of {', '.join(attempt['predecessor_attempt_ids'])} ({attempt['predecessor_relationship']})"
        if attempt["predecessor_attempt_ids"]
        else (
            f"Original attempt; {len(successors)} separately attributed successor(s) preserved"
            if successors
            else "Original attempt"
        )
    )

    return {
        "task_id": task_id,
        "attempt_id": attempt_id,
        "attempt_oid": attempt_oid,
        "title": attempt["title"],
        "synthetic_fixture_notice": "Synthetic fixture identity (narrative demo only; not real sibling authorship)",
        "attribution": attempt["attribution"],
        "assessment_basis": custody.assessment_basis,
        "current_control_label": cur_label,
        "current_control_oid": cur_state.control_oid,
        "five_questions": {
            "q1_intent_and_behavior": {
                "intent": attempt["intent"],
                "behavior_to_preserve": attempt["behavior_to_preserve"],
            },
            "q2_exact_edits": {
                "change_description": attempt["change_description"],
                "unified_diffs": diffs,
                "world_manifest": attempt["world_manifest"],
            },
            "q3_historical_composition_and_obligations": {
                "base_control_label": base_state.envelope["label"],
                "base_control_oid": attempt["expected_control_oid"],
                "obligation_population_id": attempt["obligation_population_id"],
                "historical_contracts": {
                    "carrier": cand_carrier_contract,
                    "consumer": cand_consumer_reqs,
                },
                "historical_receipts": historical_receipts,
            },
            "q4_why_unchanged_publication_blocked": {
                "stale_against_current": stale_against_current,
                "publication_standing": pub_standing,
                "current_combination_range_court": current_join_range,
                "publication_receipts": publication_receipts,
            },
            "q5_open_questions_and_successors": {
                "open_questions": attempt["open_questions"],
                "successors": successors,
            },
        },
        "standing_dimensions": {
            "retention": {
                "state": "Verified in all source & coordination stores" if retention_ok else "Material missing",
                "posture": "admitted" if retention_ok else "refused",
                "checks": retention_checks,
            },
            "historical_evidence": hist_standing,
            "new_replay": replay_standing,
            "current_publication": pub_standing,
            "lineage": {
                "state": lineage_text,
                "posture": "projection",
                "predecessor_attempt_ids": attempt["predecessor_attempt_ids"],
                "successors": successors,
            },
        },
        "replay_receipts": replay_receipts,
    }


def run_cold_receiver_ceremony(
    *,
    archive_path: Path,
    expected_archive_sha256: str,
    receiver_root: Path,
    independent_expected_refs: Optional[Mapping[str, Sequence[str]]] = None,
    cold_grade: str = "C1",
) -> Dict[str, Any]:
    """Execute Steps 6-9 inside a cold receiver starting from empty bare sha256 repositories."""
    receiver_root = Path(receiver_root).resolve()
    scratch = receiver_root / "scratch"
    custody, import_report = import_transfer_package(
        archive_path=archive_path,
        expected_archive_sha256=expected_archive_sha256,
        receiver_root=receiver_root,
        independent_expected_refs=independent_expected_refs,
        assessment_basis="imported-control-K1 (live authority not contacted)",
    )

    k1_state = custody.read_current_control()
    assert k1_state.envelope["label"] == "K1"
    toolchain = collect_toolchain_inventory()
    toolchain_id = toolchain["toolchain_id"]
    oracle_oid, _, _ = custody.read_external_oracle()

    # Step 6: Open Wick's alternative BEFORE executing anything!
    wick_view_before_replay = inspect_proposal_view(
        custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-wick-b"
    )
    assert wick_view_before_replay["standing_dimensions"]["retention"]["posture"] == "admitted"
    assert len(wick_view_before_replay["five_questions"]["q5_open_questions_and_successors"]["open_questions"]) >= 1
    assert "fixture-carrier" in wick_view_before_replay["five_questions"]["q2_exact_edits"]["unified_diffs"]

    # Step 7: Independently replay Wick's B against its original 0..=100 composition under fixture:reader (read+replay only!)
    wick_oid, wick_attempt = custody.read_attempt(DEFAULT_TASK_ID, "attempt-wick-b")
    hist_receipt_oid = wick_view_before_replay["standing_dimensions"]["historical_evidence"]["receipt_oid"]
    replay_b_oid, replay_b_rec = execute_world_roundtrip(
        custody,
        run_id="run-cold-replay-wick-b",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        attempt_oid=wick_oid,
        world_manifest=wick_attempt["world_manifest"],
        principal_binding=FIXTURE_PRINCIPALS["fixture:reader"],
        authority_snapshot=k1_state.authority_snapshot,
        obligation_manifest=k1_state.obligation_manifest,
        environment_grade=cold_grade,
        replay_of_receipt_oid=hist_receipt_oid,
        result_scope="cold-historical-replay",
        scratch_parent=scratch,
    )
    assert replay_b_rec["semantic_result"] == "ADMIT", f"Cold replay of Wick B failed: {replay_b_rec}"
    assert replay_b_rec["executed_population"]["checked_codec"] == "101"

    # Step 8a: Re-evaluate Wick's unchanged K0 publication request against imported control K1 -> stale
    stale_pub_oid, stale_pub_rec = custody.submit_publication_request(
        request_id="req-cold-wick-b-stale-check",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        expected_control_oid=wick_attempt["expected_control_oid"],
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        evidence_oids=[replay_b_oid],
    )
    assert stale_pub_rec["verdict"] == "REFUSE" and stale_pub_rec["reason_code"] == "REFUSE_STALE_CONTROL_CUT"

    # Step 8b: Recompose A (0..=1000) + B (8-bit) against current control K1 -> fails range court (1000 > 255) & witness 256!
    k1_repos = {r["repo_id"]: r["commit_oid"] for r in k1_state.envelope["world_manifest"]["repositories"]}
    b_repos = {r["repo_id"]: r["commit_oid"] for r in wick_attempt["world_manifest"]["repositories"]}
    w_ab = make_world_manifest(
        custody,
        carrier_commit=b_repos["fixture-carrier"],
        consumer_commit=k1_repos["fixture-consumer"],
        obligations_id=k1_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain_id,
    )
    ab_attempt_oid, _ = custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-recompose-ab",
        title="Recomposition test: Aster 0-1000 + Wick 8-bit",
        attribution=FIXTURE_PRINCIPALS["fixture:wick"],
        predecessor_attempt_ids=["attempt-aster-a", "attempt-wick-b"],
        predecessor_relationship="recomposition-check",
        expected_control_oid=k1_state.control_oid,
        world_manifest=w_ab,
        intent="Test whether Wick's 8-bit carrier can compose directly with Aster's published 0-1000 requirement.",
        behavior_to_preserve="Exact round-trip fidelity for 0-1000.",
        change_description="Combined Aster's consumer commit (0-1000) with Wick's 8-bit carrier commit without widening.",
        obligation_population_id=k1_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID, "oracle_commit_oid": oracle_oid},
        toolchain_locator={"toolchain_id": toolchain_id},
        open_questions=[WICK_OPEN_QUESTION],
    )
    ab_ev_oid, ab_exec_rec = execute_world_roundtrip(
        custody,
        run_id="run-cold-recompose-ab",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-recompose-ab",
        attempt_oid=ab_attempt_oid,
        world_manifest=w_ab,
        principal_binding=FIXTURE_PRINCIPALS["fixture:reader"],
        authority_snapshot=k1_state.authority_snapshot,
        obligation_manifest=k1_state.obligation_manifest,
        environment_grade=cold_grade,
        result_scope="recomposition-check",
        scratch_parent=scratch,
    )
    assert ab_exec_rec["semantic_result"] == "REFUSE"
    assert ab_exec_rec["executed_population"]["counterexample"]["witness"] == "256"

    ab_pub_oid, ab_pub_rec = custody.submit_publication_request(
        request_id="req-cold-recompose-ab",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-recompose-ab",
        expected_control_oid=k1_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        evidence_oids=[ab_ev_oid],
    )
    assert ab_pub_rec["verdict"] == "REFUSE"
    assert ab_pub_rec["reason_code"] == "REFUSE_RANGE_EXCEEDS_CARRIER_CAPACITY"

    # Step 9: Pocket's separately attributed successor preserving Wick's refactor + restoring 16-bit width
    c_succ, _ = custody.carrier_repo.commit_files(
        carrier_pocket_successor_files(),
        message="Pocket successor (synthetic fixture): preserve Wick CodecError refactor + restore 16-bit width",
        parents=[b_repos["fixture-carrier"]],
        author_name=FIXTURE_PRINCIPALS["fixture:pocket"]["display_name"],
        author_email="pocket@fixture.local",
    )
    w_succ = make_world_manifest(
        custody,
        carrier_commit=c_succ,
        consumer_commit=k1_repos["fixture-consumer"],
        obligations_id=k1_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain_id,
    )
    succ_attempt_oid, _ = custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        title="Pocket's successor (Wick's CodecError refactor + 16-bit width)",
        attribution=FIXTURE_PRINCIPALS["fixture:pocket"],
        predecessor_attempt_ids=["attempt-wick-b"],
        predecessor_relationship="successor-preserving-refactor",
        expected_control_oid=k1_state.control_oid,
        world_manifest=w_succ,
        intent="Preserve Wick's structured CodecError & checked helpers while restoring 16-bit width for Aster's 0-1000 requirement (narrower 8-bit storage not preserved).",
        behavior_to_preserve="Exact round-trip fidelity across all 1,001 integers in 0-1000 with Wick's structured error types.",
        change_description="Retained Wick's CodecError/checked_encode/checked_decode verbatim; restored WIDTH_BITS=16 and 2-byte big-endian encoding.",
        obligation_population_id=k1_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID, "oracle_commit_oid": oracle_oid},
        toolchain_locator={"toolchain_id": toolchain_id},
        open_questions=[WICK_OPEN_QUESTION],
    )
    succ_ev_oid, succ_exec_rec = execute_world_roundtrip(
        custody,
        run_id="run-cold-pocket-successor",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        attempt_oid=succ_attempt_oid,
        world_manifest=w_succ,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        authority_snapshot=k1_state.authority_snapshot,
        obligation_manifest=k1_state.obligation_manifest,
        environment_grade=cold_grade,
        result_scope="successor-qualification",
        scratch_parent=scratch,
    )
    assert succ_exec_rec["semantic_result"] == "ADMIT", f"Pocket successor failed: {succ_exec_rec}"
    assert succ_exec_rec["executed_population"]["checked_codec"] == "1001"
    assert succ_exec_rec["executed_population"]["checked_consumer"] == "1001"

    # Negative check inside receiver: fixture:reader (even spoofing display_name) CANNOT publish!
    spoofed_reader = dict(FIXTURE_PRINCIPALS["fixture:reader"])
    spoofed_reader["display_name"] = FIXTURE_PRINCIPALS["fixture:pocket"]["display_name"]
    _r_oid, reader_pub_rec = custody.submit_publication_request(
        request_id="req-cold-reader-publish-denied",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k1_state.control_oid,
        principal_binding=spoofed_reader,
        evidence_oids=[succ_ev_oid],
    )
    assert reader_pub_rec["verdict"] == "REFUSE" and reader_pub_rec["reason_code"] == "REFUSE_INSUFFICIENT_SCOPE"

    # Now fixture:pocket publishes under its own scoped receiver fixture authority -> K2!
    custody.assessment_basis = "receiver-fixture-authority (imported from K1; producer not contacted)"
    succ_pub_oid, succ_pub_rec = custody.submit_publication_request(
        request_id="req-cold-publish-pocket-successor",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k1_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_ev_oid],
        label="K2",
    )
    assert succ_pub_rec["verdict"] == "ADMIT", f"Pocket successor publish failed: {succ_pub_rec}"
    k2_oid = succ_pub_rec["resulting_control_oid"]

    if scratch.exists():
        shutil.rmtree(scratch)

    # Final morning-after views for Wick B, Aster A, and Pocket Successor
    wick_view_final = inspect_proposal_view(custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-wick-b")
    aster_view_final = inspect_proposal_view(custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-aster-a")
    pocket_view_final = inspect_proposal_view(custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-pocket-successor")

    return {
        "ok": True,
        "cold_grade_achieved": cold_grade,
        "higher_grades_status": {
            "C2_isolated_container": "UNRESOLVED (Docker daemon not active during this run; Dockerfile shipped)",
            "C3_independent_host": "UNRESOLVED (requires replay on a separate physical/independent machine)",
        },
        "receiver_root": str(receiver_root),
        "import_report": import_report,
        "k1_imported_oid": k1_state.control_oid,
        "k2_published_oid": k2_oid,
        "wick_view_before_replay": wick_view_before_replay,
        "wick_replay_receipt_oid": replay_b_oid,
        "wick_replay_receipt": replay_b_rec,
        "wick_stale_refusal": stale_pub_rec,
        "recompose_ab_exec": ab_exec_rec,
        "recompose_ab_pub": ab_pub_rec,
        "reader_publish_denied": reader_pub_rec,
        "pocket_successor_exec": succ_exec_rec,
        "pocket_successor_pub": succ_pub_rec,
        "views": {
            "attempt-wick-b": wick_view_final,
            "attempt-aster-a": aster_view_final,
            "attempt-pocket-successor": pocket_view_final,
        },
    }
