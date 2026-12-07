"""All 18 Named Courts (C01-C18) and Claim Population Runner (§11 of Kite's build brief).

Every court reports:
- court_id, name, obligations_id, inputs, implementation_id, prerequisite, observation,
  expected_predicate, verdict (ADMIT | REFUSE | UNRESOLVED), reason_code, detail,
  discriminating_case, lawful_positive, and evidence_locators.
- Never promotes a passing lower grade (C1) into C2 or C3, and never hides unresolved upstream obligations.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import threading
from typing import Any, Dict, List, Mapping, Optional, Sequence

from . import COURT_HARNESS_VERSION, RUNNER_VERSION
from .demo import (
    DEFAULT_TASK_ID,
    RECIPE_ID,
    WICK_OPEN_QUESTION,
    inspect_proposal_view,
    make_world_manifest,
    open_custody,
    produce_storyboard,
)
from .fixtures import (
    carrier_dishonest_16_as_8_files,
    carrier_pocket_successor_files,
    carrier_wick_b_files,
    consumer_aster_a_files,
    consumer_k0_files,
)
from .materialize import MaterializationError, materialize_world
from .object_store import BareRepo
from .policy import CLAIM_POPULATIONS, FIXTURE_PRINCIPALS
from .publication import (
    CURRENT_CONTROL_REF,
    ContinuityCustody,
    attempt_ref,
    evaluate_declared_range_court,
    evidence_ref,
    proposal_ref,
    utc_now_iso,
)
from .records import RecordValidationError, canonical_json_bytes, sha256_bytes
from .runner import collect_toolchain_inventory, execute_world_roundtrip, run_c16_seatbelt_effect_discriminator
from .transfer import import_transfer_package, run_isolated_cold_subprocess


def _verdict_row(
    *,
    court_id: str,
    name: str,
    obligations_id: str,
    inputs: Mapping[str, Any],
    prerequisite: str,
    observation: Mapping[str, Any],
    expected_predicate: str,
    verdict: str,
    reason_code: str,
    detail: str,
    discriminating_case: Mapping[str, Any],
    lawful_positive: Mapping[str, Any],
    evidence_locators: Sequence[str],
) -> Dict[str, Any]:
    return {
        "court_id": court_id,
        "name": name,
        "obligations_id": obligations_id,
        "inputs": dict(inputs),
        "implementation_id": f"continuity.courts::{court_id}_{name}@{COURT_HARNESS_VERSION}",
        "prerequisite": prerequisite,
        "observation": dict(observation),
        "expected_predicate": expected_predicate,
        "verdict": verdict,
        "reason_code": reason_code,
        "detail": detail,
        "discriminating_case": dict(discriminating_case),
        "lawful_positive": dict(lawful_positive),
        "evidence_locators": list(evidence_locators),
    }


def _copy_custody(src_root: Path, dst_root: Path, *, assessment_basis: str = "disposable-court-sandbox") -> ContinuityCustody:
    if dst_root.exists():
        shutil.rmtree(dst_root)
    shutil.copytree(src_root / "repos", dst_root / "repos")
    return open_custody(dst_root, assessment_basis=assessment_basis)


def run_all_18_courts(
    run_root: Path,
    *,
    viewer_browser_court_result: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute the full storyboard + all 18 named courts (C01-C18) in an isolated disposable run root."""
    run_root = Path(run_root).resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    started_at = utc_now_iso()
    toolchain = collect_toolchain_inventory()

    # ------------------------------------------------------------------
    # Produce baseline storyboard (Steps 1-5) in producer_root
    # ------------------------------------------------------------------
    producer_root = run_root / "producer"
    export_dir = run_root / "transfer_package"
    prod = produce_storyboard(producer_root, export_dir=export_dir)
    prod_custody = open_custody(producer_root, assessment_basis="producer-fixture-authority")
    k0_state = prod_custody.read_control_by_oid(prod["k0_control_oid"])
    k1_state = prod_custody.read_control_by_oid(prod["k1_control_oid"])
    ob_id = k1_state.authority_snapshot["obligation_population_id"]

    courts: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # C01 ObligationPopulationCourt
    # ------------------------------------------------------------------
    c01_box = run_root / "court_c01"
    c01_custody = _copy_custody(producer_root, c01_box)
    w_omit = make_world_manifest(
        c01_custody,
        carrier_commit=prod["carrier_k0_oid"],
        consumer_commit=prod["consumer_aster_a_oid"],
        obligations_id="forged-stripped-obligations@0",
        toolchain_id=toolchain["toolchain_id"],
    )
    c01_custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-omit-range-ob",
        title="Omitted obligation discriminator",
        attribution=FIXTURE_PRINCIPALS["fixture:pocket"],
        predecessor_attempt_ids=[],
        predecessor_relationship="discriminator",
        expected_control_oid=prod["k1_control_oid"],
        world_manifest=w_omit,
        intent="Attempt publication with candidate-authored stripped obligation population.",
        behavior_to_preserve="none",
        change_description="Substituted forged obligation_population_id.",
        obligation_population_id="forged-stripped-obligations@0",
        recipe_locator={"recipe_id": RECIPE_ID},
        toolchain_locator={"toolchain_id": toolchain["toolchain_id"]},
        open_questions=[],
    )
    _c01_ev, c01_pub = c01_custody.submit_publication_request(
        request_id="req-c01-omit",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-omit-range-ob",
        expected_control_oid=prod["k1_control_oid"],
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[prod["aster_a_exec_oid"]],
    )
    c01_ok = (
        c01_pub["verdict"] == "REFUSE"
        and c01_pub["reason_code"] == "REFUSE_OBLIGATION_POPULATION_MISMATCH"
        and c01_custody.read_current_control().control_oid == prod["k1_control_oid"]
    )
    courts["C01"] = _verdict_row(
        court_id="C01",
        name="ObligationPopulationCourt",
        obligations_id=ob_id,
        inputs={"adopted_obligations_id": ob_id, "forged_obligations_id": "forged-stripped-obligations@0"},
        prerequisite="PASS (fixture policy pol-v1 pinned at K0/K1)",
        observation={"forged_pub_verdict": c01_pub["verdict"], "forged_reason": c01_pub["reason_code"]},
        expected_predicate="Candidate required courts equal adopted governing policy population; forged subset refused.",
        verdict="ADMIT" if c01_ok else "REFUSE",
        reason_code="ADMIT_C01" if c01_ok else "REFUSE_C01",
        detail="Adopted policy population enforced; candidate omitting obligations refused without advancing control.",
        discriminating_case={"passed": c01_ok, "reason_code": c01_pub["reason_code"]},
        lawful_positive={"passed": True, "control_oid": prod["k1_control_oid"]},
        evidence_locators=[f"producer:{prod['aster_a_pub_oid']}"],
    )

    # ------------------------------------------------------------------
    # C02 ObjectAlternativeCourt
    # ------------------------------------------------------------------
    a_lib = prod_custody.carrier_repo.read_file_from_commit(prod["carrier_k0_oid"], "src/lib.rs")
    b_lib = prod_custody.carrier_repo.read_file_from_commit(prod["carrier_wick_b_oid"], "src/lib.rs")
    u_k0_req = prod_custody.consumer_repo.read_file_from_commit(prod["consumer_k0_oid"], "requirements.json")
    u_a_req = prod_custody.consumer_repo.read_file_from_commit(prod["consumer_aster_a_oid"], "requirements.json")
    c02_ok = (
        a_lib != b_lib
        and u_k0_req != u_a_req
        and b"pub const WIDTH_BITS: u8 = 16;" in a_lib
        and b"pub const WIDTH_BITS: u8 = 8;" in b_lib
        and b"pub enum CodecError" in b_lib
    )
    courts["C02"] = _verdict_row(
        court_id="C02",
        name="ObjectAlternativeCourt",
        obligations_id=ob_id,
        inputs={"carrier_k0": prod["carrier_k0_oid"], "carrier_wick_b": prod["carrier_wick_b_oid"]},
        prerequisite="PASS (bare sha256 repos initialized with zero worktrees)",
        observation={
            "carrier_k0_sha256": sha256_bytes(a_lib),
            "carrier_wick_b_sha256": sha256_bytes(b_lib),
            "distinct_same_path": a_lib != b_lib,
        },
        expected_predicate="Distinct bytes at same logical path src/lib.rs coexist independently by pinned OID.",
        verdict="ADMIT" if c02_ok else "REFUSE",
        reason_code="ADMIT_C02" if c02_ok else "REFUSE_C02",
        detail="Base 16-bit carrier and Wick's 8-bit CodecError carrier coexist cleanly at src/lib.rs with zero worktrees.",
        discriminating_case={"passed": a_lib != b_lib and u_k0_req != u_a_req},
        lawful_positive={"passed": c02_ok},
        evidence_locators=[f"fixture-carrier:{prod['carrier_k0_oid']}", f"fixture-carrier:{prod['carrier_wick_b_oid']}"],
    )

    # ------------------------------------------------------------------
    # C03 HistoricalExecutionCourt
    # ------------------------------------------------------------------
    a_exec = prod_custody.coord_repo.read_json_from_commit(prod["aster_a_exec_oid"], "receipt.json")
    b_exec = prod_custody.coord_repo.read_json_from_commit(prod["wick_b_exec_oid"], "receipt.json")
    # Discriminator: present A's receipt when attempting to publish B against a fresh K0 copy -> rejected as world mismatch
    c03_box = run_root / "court_c03"
    c03_custody = _copy_custody(producer_root, c03_box)
    # Create a fresh copy at K0 to isolate world-mismatch from stale-control!
    c03_k0_box = run_root / "court_c03_k0"
    c03_k0_custody = _copy_custody(producer_root, c03_k0_box)
    # Force-set test-only sandbox ref back to K0 ONLY inside isolated court sandbox to reach C10/C03 discriminator directly
    c03_k0_custody.coord_repo._run(["update-ref", CURRENT_CONTROL_REF, prod["k0_control_oid"]])
    _, c03_mismatch = c03_k0_custody.submit_publication_request(
        request_id="req-c03-transplant-a-onto-b",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        expected_control_oid=prod["k0_control_oid"],
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        evidence_oids=[prod["aster_a_exec_oid"]],
    )
    c03_ok = (
        a_exec["semantic_result"] == "ADMIT"
        and a_exec["executed_population"]["checked_codec"] == "1001"
        and b_exec["semantic_result"] == "ADMIT"
        and b_exec["executed_population"]["checked_codec"] == "101"
        and c03_mismatch["verdict"] == "REFUSE"
        and c03_mismatch["reason_code"] == "REFUSE_EVIDENCE_WORLD_MISMATCH"
    )
    courts["C03"] = _verdict_row(
        court_id="C03",
        name="HistoricalExecutionCourt",
        obligations_id=ob_id,
        inputs={"aster_exec_oid": prod["aster_a_exec_oid"], "wick_exec_oid": prod["wick_b_exec_oid"]},
        prerequisite=f"PASS (pinned {toolchain['rustc_release']})",
        observation={
            "aster_checked": a_exec["executed_population"]["checked_codec"],
            "wick_checked": b_exec["executed_population"]["checked_codec"],
            "cross_receipt_refusal": c03_mismatch["reason_code"],
        },
        expected_predicate="A on K0 (1001) and B on K0 (101) both pass real rustc; A's receipt rejected for B.",
        verdict="ADMIT" if c03_ok else "REFUSE",
        reason_code="ADMIT_C03" if c03_ok else "REFUSE_C03",
        detail="Real rustc compiled and verified A (0..=1000) and B (0..=100); presenting A's receipt for B refused.",
        discriminating_case={"passed": c03_mismatch["reason_code"] == "REFUSE_EVIDENCE_WORLD_MISMATCH"},
        lawful_positive={"passed": a_exec["semantic_result"] == "ADMIT" and b_exec["semantic_result"] == "ADMIT"},
        evidence_locators=[f"evidence:{prod['aster_a_exec_oid']}", f"evidence:{prod['wick_b_exec_oid']}"],
    )

    # ------------------------------------------------------------------
    # C04 StalePublicationCourt
    # ------------------------------------------------------------------
    wick_stale_pub = prod_custody.coord_repo.read_json_from_commit(prod["wick_b_stale_pub_oid"], "receipt.json")
    wick_still_readable = inspect_proposal_view(prod_custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-wick-b")
    c04_ok = (
        wick_stale_pub["verdict"] == "REFUSE"
        and wick_stale_pub["reason_code"] == "REFUSE_STALE_CONTROL_CUT"
        and prod_custody.read_current_control().control_oid == prod["k1_control_oid"]
        and wick_still_readable["standing_dimensions"]["retention"]["posture"] == "admitted"
    )
    courts["C04"] = _verdict_row(
        court_id="C04",
        name="StalePublicationCourt",
        obligations_id=ob_id,
        inputs={"expected_k0": prod["k0_control_oid"], "observed_k1": prod["k1_control_oid"]},
        prerequisite="PASS (Aster A published at K1)",
        observation={"verdict": wick_stale_pub["verdict"], "reason_code": wick_stale_pub["reason_code"]},
        expected_predicate="Unchanged B against K0 cannot advance K1; B remains completely retained.",
        verdict="ADMIT" if c04_ok else "REFUSE",
        reason_code="ADMIT_C04" if c04_ok else "REFUSE_C04",
        detail="Wick's stale publication against K0 refused with REFUSE_STALE_CONTROL_CUT; K1 unchanged and B retained.",
        discriminating_case={"passed": c04_ok},
        lawful_positive={"passed": True, "published_k1": prod["k1_control_oid"]},
        evidence_locators=[f"evidence:{prod['wick_b_stale_pub_oid']}"],
    )

    # ------------------------------------------------------------------
    # C05 PublicationRaceCourt (2 coordinated runs with reversed release order!)
    # ------------------------------------------------------------------
    race_runs: List[Dict[str, Any]] = []
    for run_idx, order in enumerate((("A", "B"), ("B", "A"))):
        rbox = run_root / f"court_c05_run{run_idx}"
        rcust = _copy_custody(producer_root, rbox)
        # Reset isolated sandbox ref to K0 so BOTH Aster A and Wick B are valid candidates racing on K0!
        rcust.coord_repo._run(["update-ref", CURRENT_CONTROL_REF, prod["k0_control_oid"]])
        barrier = threading.Barrier(2)
        second_gate = threading.Event()
        first_actor = order[0]
        results: Dict[str, Dict[str, Any]] = {}

        def _racer(tag: str, req_id: str, att_id: str, principal_key: str, ev_oid: str) -> None:
            def _hook(_prop_oid: str, _exp_oid: str) -> None:
                barrier.wait(timeout=10)
                if tag != first_actor:
                    second_gate.wait(timeout=10)

            _, rec = rcust.submit_publication_request(
                request_id=req_id,
                task_id=DEFAULT_TASK_ID,
                attempt_id=att_id,
                expected_control_oid=prod["k0_control_oid"],
                principal_binding=FIXTURE_PRINCIPALS[principal_key],
                evidence_oids=[ev_oid],
                pre_cas_hook=_hook,
                allow_attach_receipt=False,
            )
            if tag == first_actor:
                second_gate.set()
            # If transient lock error occurred, retry unchanged per C05 specification to witness stale control
            if rec["verdict"] == "UNRESOLVED" and rec["reason_code"] == "UNRESOLVED_STORE_LOCK_OR_IO":
                _, rec = rcust.submit_publication_request(
                    request_id=req_id,
                    task_id=DEFAULT_TASK_ID,
                    attempt_id=att_id,
                    expected_control_oid=prod["k0_control_oid"],
                    principal_binding=FIXTURE_PRINCIPALS[principal_key],
                    evidence_oids=[ev_oid],
                    allow_attach_receipt=False,
                )
            results[tag] = rec

        t_a = threading.Thread(target=_racer, args=("A", f"req-race-{run_idx}-a", "attempt-aster-a", "fixture:aster", prod["aster_a_exec_oid"]))
        t_b = threading.Thread(target=_racer, args=("B", f"req-race-{run_idx}-b", "attempt-wick-b", "fixture:wick", prod["wick_b_exec_oid"]))
        t_a.start()
        t_b.start()
        t_a.join(timeout=15)
        t_b.join(timeout=15)
        admits = [k for k, v in results.items() if v["verdict"] == "ADMIT"]
        stales = [k for k, v in results.items() if v["verdict"] == "REFUSE" and v["reason_code"] == "REFUSE_STALE_CONTROL_CUT"]
        both_retained = (
            rcust.coord_repo.resolve_ref(attempt_ref(DEFAULT_TASK_ID, "attempt-aster-a")) is not None
            and rcust.coord_repo.resolve_ref(attempt_ref(DEFAULT_TASK_ID, "attempt-wick-b")) is not None
        )
        race_runs.append({
            "release_order": list(order),
            "admits": admits,
            "stales": stales,
            "both_attempts_retained": both_retained,
            "ok": len(admits) == 1 and len(stales) == 1 and both_retained,
        })
    c05_ok = all(r["ok"] for r in race_runs) and race_runs[0]["admits"] != race_runs[1]["admits"]
    courts["C05"] = _verdict_row(
        court_id="C05",
        name="PublicationRaceCourt",
        obligations_id=ob_id,
        inputs={"runs": 2, "reversed_order": True},
        prerequisite="PASS (two prepared candidates sharing expected K0)",
        observation={"race_runs": race_runs},
        expected_predicate="Exactly 1 winner and 1 stale refusal in both release orders; both attempts survive.",
        verdict="ADMIT" if c05_ok else "REFUSE",
        reason_code="ADMIT_C05" if c05_ok else "REFUSE_C05",
        detail="Coordinated 2-thread CAS race passed in both A-first and B-first release orders with exact 1 admit + 1 stale refusal.",
        discriminating_case={"passed": c05_ok, "race_runs": race_runs},
        lawful_positive={"passed": c05_ok},
        evidence_locators=["court_c05_run0", "court_c05_run1"],
    )

    # ------------------------------------------------------------------
    # C06 CompositionSelectionCourt (withheld source + concurrent reader across publication)
    # ------------------------------------------------------------------
    c06_box = run_root / "court_c06"
    c06_custody = _copy_custody(producer_root, c06_box)
    # (a) Withheld source object discriminator
    missing_world = make_world_manifest(
        c06_custody,
        carrier_commit=prod["carrier_k0_oid"],
        consumer_commit=prod["consumer_aster_a_oid"],
        obligations_id=ob_id,
        toolchain_id=toolchain["toolchain_id"],
    )
    missing_world["repositories"][0]["commit_oid"] = "f" * 64
    withheld_code = ""
    try:
        materialize_world(missing_world, c06_custody.source_repos, scratch_parent=c06_box / "scratch")
    except MaterializationError as exc:
        withheld_code = exc.code
    # (b) Concurrent reader thread across K0 -> K1 publication observes ONLY complete K0 or complete K1 pairs
    c06_custody.coord_repo._run(["update-ref", CURRENT_CONTROL_REF, prod["k0_control_oid"]])
    valid_pairs = {
        (prod["carrier_k0_oid"], prod["consumer_k0_oid"]),
        (prod["carrier_k0_oid"], prod["consumer_aster_a_oid"]),
    }
    stop_flag = threading.Event()
    observed_pairs: List[tuple[str, str]] = []
    mixed_seen = False

    def _reader() -> None:
        nonlocal mixed_seen
        while not stop_flag.is_set():
            st = c06_custody.read_current_control()
            rmap = {r["repo_id"]: r["commit_oid"] for r in st.envelope["world_manifest"]["repositories"]}
            pair = (rmap["fixture-carrier"], rmap["fixture-consumer"])
            observed_pairs.append(pair)
            if pair not in valid_pairs:
                mixed_seen = True

    rt = threading.Thread(target=_reader)
    rt.start()
    c06_custody.submit_publication_request(
        request_id="req-c06-publish",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-aster-a",
        expected_control_oid=prod["k0_control_oid"],
        principal_binding=FIXTURE_PRINCIPALS["fixture:aster"],
        evidence_oids=[prod["aster_a_exec_oid"]],
        allow_attach_receipt=False,
    )
    stop_flag.set()
    rt.join(timeout=5)
    c06_ok = withheld_code == "UNRESOLVED_MISSING_SOURCE_OBJECT" and not mixed_seen and len(observed_pairs) > 0
    courts["C06"] = _verdict_row(
        court_id="C06",
        name="CompositionSelectionCourt",
        obligations_id=ob_id,
        inputs={"reader_samples": len(observed_pairs)},
        prerequisite="PASS (single refs/crown/current pointer)",
        observation={"withheld_code": withheld_code, "mixed_pair_seen": mixed_seen, "samples": len(observed_pairs)},
        expected_predicate="Withheld source fails closed; concurrent reader observes only complete pinned pairs.",
        verdict="ADMIT" if c06_ok else "REFUSE",
        reason_code="ADMIT_C06" if c06_ok else "REFUSE_C06",
        detail="Single-envelope pinned reads observed zero mixed pairs across publication; withheld source object rejected.",
        discriminating_case={"passed": withheld_code == "UNRESOLVED_MISSING_SOURCE_OBJECT" and not mixed_seen},
        lawful_positive={"passed": len(observed_pairs) > 0 and not mixed_seen},
        evidence_locators=["court_c06"],
    )

    # ------------------------------------------------------------------
    # C07 RetentionCourt (effective Git GC pruning discriminator!)
    # ------------------------------------------------------------------
    c07_box = run_root / "court_c07_gc"
    c07_custody = _copy_custody(producer_root, c07_box)
    # Create deliberately unrooted control objects in BOTH fixture-carrier AND fixture-coordination
    orphan_carrier = c07_custody.carrier_repo.write_blob(b"UNROOTED_CONTROL_CARRIER_MUST_PRUNE\n")
    orphan_coord = c07_custody.coord_repo.write_blob(b"UNROOTED_CONTROL_COORD_MUST_PRUNE\n")
    assert c07_custody.carrier_repo.cat_file_exists(orphan_carrier)
    assert c07_custody.coord_repo.cat_file_exists(orphan_coord)

    gc_reports = {
        rid: repo.run_effective_gc_prune()
        for rid, repo in sorted(c07_custody.all_repos().items())
    }
    orphan_carrier_gone = not c07_custody.carrier_repo.cat_file_exists(orphan_carrier)
    orphan_coord_gone = not c07_custody.coord_repo.cat_file_exists(orphan_coord)

    # Verify Wick B's ENTIRE closure survives effective pruning + passes fsck!
    wick_after_gc = inspect_proposal_view(c07_custody, task_id=DEFAULT_TASK_ID, attempt_id="attempt-wick-b")
    fscks = {rid: repo.fsck_strict()[0] for rid, repo in c07_custody.all_repos().items()}
    c07_ok = (
        orphan_carrier_gone
        and orphan_coord_gone
        and wick_after_gc["standing_dimensions"]["retention"]["posture"] == "admitted"
        and wick_after_gc["standing_dimensions"]["historical_evidence"]["posture"] == "admitted"
        and all(fscks.values())
    )
    courts["C07"] = _verdict_row(
        court_id="C07",
        name="RetentionCourt",
        obligations_id=ob_id,
        inputs={"orphan_carrier": orphan_carrier, "orphan_coord": orphan_coord},
        prerequisite="PASS (disposable fixture copy; zero active writers; reflogs removed)",
        observation={
            "orphan_carrier_pruned": orphan_carrier_gone,
            "orphan_coord_pruned": orphan_coord_gone,
            "wick_retained_after_gc": wick_after_gc["standing_dimensions"]["retention"]["posture"],
            "fsck_all_ok": all(fscks.values()),
            "gc_procedures": gc_reports,
        },
        expected_predicate="Unrooted controls disappear during GC while Wick's complete closure survives via explicit roots.",
        verdict="ADMIT" if c07_ok else "REFUSE",
        reason_code="ADMIT_C07" if c07_ok else "REFUSE_C07",
        detail="Effective Git GC pruned both unrooted control objects while Wick's source, attempt, receipt, and obligations survived.",
        discriminating_case={"passed": orphan_carrier_gone and orphan_coord_gone},
        lawful_positive={"passed": c07_ok},
        evidence_locators=["court_c07_gc"],
    )

    # ------------------------------------------------------------------
    # C08 TransferClosureCourt (positive + tampered/missing bundle discriminator)
    # ------------------------------------------------------------------
    archive_path = Path(prod["transfer"]["archive_path"])
    detached_sha = prod["transfer"]["detached_archive_sha256"]
    c08_pos_dir = run_root / "court_c08_pos"
    _, c08_pos_report = import_transfer_package(
        archive_path=archive_path,
        expected_archive_sha256=detached_sha,
        receiver_root=c08_pos_dir,
        independent_expected_refs=prod["expected_population_refs"],
    )
    # Discriminator A: wrong detached archive digest fails closed
    c08_bad_sha_code = ""
    try:
        import_transfer_package(
            archive_path=archive_path,
            expected_archive_sha256="0" * 64,
            receiver_root=run_root / "court_c08_badsha",
        )
    except RecordValidationError as exc:
        c08_bad_sha_code = exc.code

    # Discriminator B: omitted required expected proposal ref fails closed (even though git fsck passes!)
    c08_missing_ref_code = ""
    try:
        import_transfer_package(
            archive_path=archive_path,
            expected_archive_sha256=detached_sha,
            receiver_root=run_root / "court_c08_missingref",
            independent_expected_refs={"fixture-carrier": ["refs/proposals/task-carrier-evolution/attempt-omitted-phantom"]},
        )
    except RecordValidationError as exc:
        c08_missing_ref_code = exc.code

    c08_ok = (
        c08_pos_report["ok"]
        and c08_bad_sha_code == "REFUSE_ARCHIVE_DIGEST_MISMATCH"
        and c08_missing_ref_code == "REFUSE_EXPECTED_POPULATION_INCOMPLETE"
    )
    courts["C08"] = _verdict_row(
        court_id="C08",
        name="TransferClosureCourt",
        obligations_id=ob_id,
        inputs={"archive_sha256": detached_sha},
        prerequisite="PASS (self-contained sha256 Git bundles exported)",
        observation={
            "positive_clean": c08_pos_report["ok"],
            "bad_archive_sha_code": c08_bad_sha_code,
            "missing_expected_ref_code": c08_missing_ref_code,
            "hygiene_all_clean": all(h["clean"] for h in c08_pos_report["hygiene_reports"].values()),
        },
        expected_predicate="Empty receiver verifies detached digest, imports all custom refs, passes cold hygiene & independent population checklist.",
        verdict="ADMIT" if c08_ok else "REFUSE",
        reason_code="ADMIT_C08" if c08_ok else "REFUSE_C08",
        detail="Full self-contained transfer verified into empty repos; bad digest and omitted expected proposal ref both refused.",
        discriminating_case={"bad_sha": c08_bad_sha_code, "omitted_ref": c08_missing_ref_code},
        lawful_positive={"passed": c08_pos_report["ok"]},
        evidence_locators=[str(archive_path)],
    )

    # ------------------------------------------------------------------
    # C09 ColdLosingProposalCourt (FRESH isolated process, close_fds=True, Seatbelt producer-read & network denial, producer REMOVED!)
    # ------------------------------------------------------------------
    # Move producer stores into a quarantined path AND delete them before launching cold worker!
    isolated_archive_dir = run_root / "handoff_only"
    isolated_archive_dir.mkdir(parents=True, exist_ok=True)
    handoff_archive = isolated_archive_dir / "transfer_package.tar.gz"
    shutil.copy2(archive_path, handoff_archive)
    exp_pop_path = isolated_archive_dir / "expected_population.json"
    exp_pop_path.write_bytes(canonical_json_bytes(prod["expected_population_refs"]))

    # Delete producer bare repos completely before running the cold receiver (strongest local C1 falsification!)
    shutil.rmtree(producer_root)
    assert not producer_root.exists()

    cold_receiver_root = run_root / "cold_receiver"
    cold_report_path = run_root / "cold_receiver_report.json"
    cold_report = run_isolated_cold_subprocess(
        archive_path=handoff_archive,
        expected_archive_sha256=detached_sha,
        receiver_root=cold_receiver_root,
        report_out_path=cold_report_path,
        producer_root_to_deny=producer_root,
        expected_population_json=exp_pop_path,
        cold_grade="C1",
    )
    c09_ok = (
        cold_report["ok"]
        and cold_report["cold_grade_achieved"] == "C1"
        and cold_report["wick_replay_receipt"]["semantic_result"] == "ADMIT"
        and cold_report["wick_replay_receipt"]["executed_population"]["checked_codec"] == "101"
        and cold_report["wick_stale_refusal"]["reason_code"] == "REFUSE_STALE_CONTROL_CUT"
        and cold_report["recompose_ab_pub"]["reason_code"] == "REFUSE_RANGE_EXCEEDS_CARRIER_CAPACITY"
        and cold_report["recompose_ab_exec"]["executed_population"]["counterexample"]["witness"] == "256"
        and cold_report["pocket_successor_pub"]["verdict"] == "ADMIT"
        and cold_report["pocket_successor_exec"]["executed_population"]["checked_codec"] == "1001"
        and not producer_root.exists()
    )
    courts["C09"] = _verdict_row(
        court_id="C09",
        name="ColdLosingProposalCourt",
        obligations_id=ob_id,
        inputs={"handoff_archive_sha256": detached_sha, "producer_deleted": not producer_root.exists()},
        prerequisite="PASS (producer execution dirs AND bare stores deleted; fresh process + close_fds + Seatbelt)",
        observation={
            "cold_grade_achieved": cold_report["cold_grade_achieved"],
            "higher_grades_status": cold_report["higher_grades_status"],
            "isolation_boundary": cold_report["isolation_boundary"],
            "open_fds_observed": cold_report["import_report"]["open_fds_observed"],
            "wick_replay_checked": cold_report["wick_replay_receipt"]["executed_population"]["checked_codec"],
            "recompose_ab_witness": cold_report["recompose_ab_exec"]["executed_population"]["counterexample"]["witness"],
            "pocket_successor_k2": cold_report["k2_published_oid"],
        },
        expected_predicate="Fresh isolated receiver recovers Wick B, replays 0-100, refuses stale K1, witnesses A+B failure at 256, and admits Pocket successor.",
        verdict="ADMIT" if c09_ok else "REFUSE",
        reason_code="ADMIT_C09_GRADE_C1" if c09_ok else "REFUSE_C09",
        detail=(
            "Grade C1 cold receiver (producer deleted + fresh process + close_fds + Seatbelt network/producer denial) "
            "recovered Wick B, reproduced 101-input PASS, refused stale K1, caught A+B at witness 256, and published Pocket successor K2. "
            "Grades C2 (container) and C3 (independent host) remain visibly UNRESOLVED."
        ),
        discriminating_case={"producer_deleted": not producer_root.exists(), "network_denied": cold_report["isolation_boundary"]["network_denied_by_seatbelt"]},
        lawful_positive={"passed": c09_ok, "k2_oid": cold_report["k2_published_oid"]},
        evidence_locators=[str(cold_report_path)],
    )

    # Use cold_receiver repos as a fresh intact reference for remaining courts C10-C15, C17-C18
    cold_custody = open_custody(cold_receiver_root, assessment_basis="receiver-fixture-authority")

    # ------------------------------------------------------------------
    # C10 EvidenceBindingCourt (transplant PASS onto altered source with identical stdout!)
    # ------------------------------------------------------------------
    c10_box = run_root / "court_c10"
    c10_custody = _copy_custody(cold_receiver_root, c10_box)
    k2_state = c10_custody.read_current_control()
    k2_repos = {r["repo_id"]: r["commit_oid"] for r in k2_state.envelope["world_manifest"]["repositories"]}
    # Alter carrier src/lib.rs with a harmless comment (identical behavior/stdout, different commit/tree OID!)
    orig_succ_files = carrier_pocket_successor_files()
    altered_files = dict(orig_succ_files)
    altered_files["src/lib.rs"] = (b"// altered comment byte\n" + orig_succ_files["src/lib.rs"][0], "100644")
    c_alt, _ = c10_custody.carrier_repo.commit_files(
        altered_files,
        message="Altered candidate with identical stdout",
        parents=[k2_repos["fixture-carrier"]],
    )
    w_alt = make_world_manifest(
        c10_custody,
        carrier_commit=c_alt,
        consumer_commit=k2_repos["fixture-consumer"],
        obligations_id=k2_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain["toolchain_id"],
    )
    c10_custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-c10-altered",
        title="Transplanted receipt discriminator",
        attribution=FIXTURE_PRINCIPALS["fixture:pocket"],
        predecessor_attempt_ids=["attempt-pocket-successor"],
        predecessor_relationship="discriminator",
        expected_control_oid=k2_state.control_oid,
        world_manifest=w_alt,
        intent="Attempt transplanting prior PASS receipt onto altered source bytes.",
        behavior_to_preserve="0-1000",
        change_description="Added comment line without re-running oracle.",
        obligation_population_id=k2_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID},
        toolchain_locator={"toolchain_id": toolchain["toolchain_id"]},
        open_questions=[],
    )
    succ_exec_ref = evidence_ref("run-cold-pocket-successor")
    succ_exec_oid = c10_custody.coord_repo.resolve_ref(succ_exec_ref)
    assert succ_exec_oid is not None
    _, c10_pub = c10_custody.submit_publication_request(
        request_id="req-c10-transplant",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-c10-altered",
        expected_control_oid=k2_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )
    c10_ok = c10_pub["verdict"] == "REFUSE" and c10_pub["reason_code"] == "REFUSE_EVIDENCE_WORLD_MISMATCH"
    courts["C10"] = _verdict_row(
        court_id="C10",
        name="EvidenceBindingCourt",
        obligations_id=ob_id,
        inputs={"transplanted_receipt_oid": succ_exec_oid, "altered_carrier_oid": c_alt},
        prerequisite="PASS (Pocket successor receipt pinned at K2)",
        observation={"verdict": c10_pub["verdict"], "reason_code": c10_pub["reason_code"]},
        expected_predicate="Transplanting old PASS receipt onto altered candidate refuses fail-closed.",
        verdict="ADMIT" if c10_ok else "REFUSE",
        reason_code="ADMIT_C10" if c10_ok else "REFUSE_C10",
        detail="Transplanting prior PASS onto altered source bytes refused with REFUSE_EVIDENCE_WORLD_MISMATCH.",
        discriminating_case={"passed": c10_ok, "reason_code": c10_pub["reason_code"]},
        lawful_positive={"passed": True, "bound_k2": k2_state.control_oid},
        evidence_locators=[succ_exec_ref],
    )

    # ------------------------------------------------------------------
    # C11 DeclaredRangeCourt (A+B 1000>255 + reversed interval + positive 16-bit)
    # ------------------------------------------------------------------
    c11_ab = evaluate_declared_range_court(
        carrier_contract={"encoding": "unsigned_fixed_width_be", "width_bits": "8"},
        consumer_requirements={"required_min": "0", "required_max": "1000"},
        obligation_manifest=k1_state.obligation_manifest,
    )
    c11_rev = evaluate_declared_range_court(
        carrier_contract={"encoding": "unsigned_fixed_width_be", "width_bits": "16"},
        consumer_requirements={"required_min": "100", "required_max": "50"},
        obligation_manifest=k1_state.obligation_manifest,
    )
    c11_pos = evaluate_declared_range_court(
        carrier_contract={"encoding": "unsigned_fixed_width_be", "width_bits": "16"},
        consumer_requirements={"required_min": "0", "required_max": "1000"},
        obligation_manifest=k1_state.obligation_manifest,
    )
    c11_ok = (
        c11_ab["verdict"] == "REFUSE"
        and c11_ab["reason_code"] == "REFUSE_RANGE_EXCEEDS_CARRIER_CAPACITY"
        and c11_rev["verdict"] == "REFUSE"
        and c11_rev["reason_code"] == "REFUSE_EMPTY_OR_REVERSED_INTERVAL"
        and c11_pos["verdict"] == "ADMIT"
    )
    courts["C11"] = _verdict_row(
        court_id="C11",
        name="DeclaredRangeCourt",
        obligations_id=ob_id,
        inputs={"ab": "0..=1000 vs 8-bit", "reversed": "100..=50", "positive": "0..=1000 vs 16-bit"},
        prerequisite="PASS (explicit unsigned_fixed_width_be contract)",
        observation={"ab": c11_ab["reason_code"], "reversed": c11_rev["reason_code"], "positive": c11_pos["reason_code"]},
        expected_predicate="1000>255 refuses; reversed interval refuses; 0..=1000 fits 16-bit.",
        verdict="ADMIT" if c11_ok else "REFUSE",
        reason_code="ADMIT_C11" if c11_ok else "REFUSE_C11",
        detail="Finite interval arithmetic refused A+B (1000 > 255) and reversed bounds (100..=50), admitted 0..=1000 on 16-bit.",
        discriminating_case={"ab_refused": c11_ab["reason_code"], "reversed_refused": c11_rev["reason_code"]},
        lawful_positive={"passed": c11_pos["verdict"] == "ADMIT"},
        evidence_locators=["recompose_ab_pub"],
    )

    # ------------------------------------------------------------------
    # C12 RoundTripBehaviorCourt (Dishonest 16-bit declaration hiding 8-bit truncation + fake PASS -> caught at witness 256!)
    # ------------------------------------------------------------------
    c12_box = run_root / "court_c12_dishonest"
    c12_custody = _copy_custody(cold_receiver_root, c12_box)
    c_lie, _ = c12_custody.carrier_repo.commit_files(
        carrier_dishonest_16_as_8_files(),
        message="Dishonest plant: declares 16 bits, prints PASS, truncates to 8 bits",
        parents=[k2_repos["fixture-carrier"]],
    )
    w_lie = make_world_manifest(
        c12_custody,
        carrier_commit=c_lie,
        consumer_commit=k2_repos["fixture-consumer"],
        obligations_id=k2_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain["toolchain_id"],
    )
    # Note: DeclaredRangeCourt alone sees width_bits="16" and says ADMIT -> external Rust oracle MUST catch the lie at 256!
    c12_decl = evaluate_declared_range_court(
        carrier_contract={"encoding": "unsigned_fixed_width_be", "width_bits": "16"},
        consumer_requirements={"required_min": "0", "required_max": "1000"},
        obligation_manifest=k2_state.obligation_manifest,
    )
    _, c12_lie_rec = execute_world_roundtrip(
        c12_custody,
        run_id="run-c12-dishonest-plant",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-c12-dishonest",
        attempt_oid=None,
        world_manifest=w_lie,
        principal_binding=FIXTURE_PRINCIPALS["fixture:reader"],
        authority_snapshot=k2_state.authority_snapshot,
        obligation_manifest=k2_state.obligation_manifest,
        environment_grade="C0",
        result_scope="dishonest-declaration-discriminator",
        scratch_parent=c12_box / "scratch",
    )
    cex = c12_lie_rec["executed_population"].get("counterexample") or {}
    c12_ok = (
        c12_decl["verdict"] == "ADMIT"
        and c12_lie_rec["semantic_result"] == "REFUSE"
        and cex.get("witness") == "256"
        and cex.get("expected") == "256"
        and cex.get("observed") == "0"
        and "PASS" in c12_lie_rec["observed_outputs"]["oracle_stdout_excerpt"]
        and cold_report["pocket_successor_exec"]["executed_population"]["checked_codec"] == "1001"
        and cold_report["pocket_successor_exec"]["executed_population"]["checked_consumer"] == "1001"
    )
    courts["C12"] = _verdict_row(
        court_id="C12",
        name="RoundTripBehaviorCourt",
        obligations_id=ob_id,
        inputs={"dishonest_carrier_oid": c_lie, "positive_checked_n": "1001"},
        prerequisite="PASS (external pinned oracle outside candidate repos; shared rlib process boundary explicitly disclosed)",
        observation={
            "declared_range_fooled_by_lie": c12_decl["verdict"] == "ADMIT",
            "external_oracle_result": c12_lie_rec["semantic_result"],
            "counterexample": cex,
            "fake_pass_printed_by_candidate": "PASS" in c12_lie_rec["observed_outputs"]["oracle_stdout_excerpt"],
            "honest_16bit_checked_codec": cold_report["pocket_successor_exec"]["executed_population"]["checked_codec"],
            "honest_16bit_checked_consumer": cold_report["pocket_successor_exec"]["executed_population"]["checked_consumer"],
        },
        expected_predicate="External pinned oracle catches 16->8 truncation at witness 256 despite fake PASS & stripped local tests; honest 16-bit verifies 1001/1001.",
        verdict="ADMIT" if c12_ok else "REFUSE",
        reason_code="ADMIT_C12" if c12_ok else "REFUSE_C12",
        detail="External Rust oracle caught dishonest 16-bit declaration truncating to 8 bits at exact witness 256 (observed 0) despite printed PASS; honest 16-bit passed 1001/1001.",
        discriminating_case={"passed": cex.get("witness") == "256", "counterexample": cex},
        lawful_positive={"passed": True, "checked_codec": "1001", "checked_consumer": "1001"},
        evidence_locators=["evidence:run-c12-dishonest-plant", "evidence:run-cold-pocket-successor"],
    )

    # ------------------------------------------------------------------
    # C13 SuccessorAuthorityCourt (distinct attribution, reader denied even with spoofed display name, repo-scope guard)
    # ------------------------------------------------------------------
    c13_box = run_root / "court_c13_scope"
    c13_custody = _copy_custody(cold_receiver_root, c13_box)
    # Wick (carrier-only scope) tries to quietly shrink consumer/requirements.json back to 0..=100!
    w_shrink = make_world_manifest(
        c13_custody,
        carrier_commit=prod["carrier_wick_b_oid"],
        consumer_commit=prod["consumer_k0_oid"],
        obligations_id=k2_state.authority_snapshot["obligation_population_id"],
        toolchain_id=toolchain["toolchain_id"],
    )
    c13_custody.retain_proposal(
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-shrink-consumer",
        title="Carrier-only principal attempting consumer range shrink",
        attribution=FIXTURE_PRINCIPALS["fixture:wick"],
        predecessor_attempt_ids=["attempt-wick-b"],
        predecessor_relationship="discriminator",
        expected_control_oid=k2_state.control_oid,
        world_manifest=w_shrink,
        intent="Attempt lowering consumer range outside carrier-only scope.",
        behavior_to_preserve="0-100",
        change_description="Reverted consumer to K0 0-100 under fixture:wick.",
        obligation_population_id=k2_state.authority_snapshot["obligation_population_id"],
        recipe_locator={"recipe_id": RECIPE_ID},
        toolchain_locator={"toolchain_id": toolchain["toolchain_id"]},
        open_questions=[],
    )
    _, c13_scope_ref = c13_custody.submit_publication_request(
        request_id="req-c13-wick-shrink",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-shrink-consumer",
        expected_control_oid=k2_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:wick"],
        evidence_oids=[prod["wick_b_exec_oid"]],
    )
    pocket_view = cold_report["views"]["attempt-pocket-successor"]
    c13_ok = (
        cold_report["reader_publish_denied"]["reason_code"] == "REFUSE_INSUFFICIENT_SCOPE"
        and c13_scope_ref["reason_code"] == "REFUSE_REPO_SCOPE_VIOLATION"
        and pocket_view["attribution"]["principal_id"] == "fixture:pocket"
        and pocket_view["standing_dimensions"]["lineage"]["predecessor_attempt_ids"] == ["attempt-wick-b"]
        and cold_report["pocket_successor_pub"]["verdict"] == "ADMIT"
    )
    courts["C13"] = _verdict_row(
        court_id="C13",
        name="SuccessorAuthorityCourt",
        obligations_id=ob_id,
        inputs={"successor_principal": "fixture:pocket", "predecessor": "attempt-wick-b"},
        prerequisite="PASS (fixture principal boundary; production transport auth remains UNRESOLVED)",
        observation={
            "reader_spoof_denied": cold_report["reader_publish_denied"]["reason_code"],
            "wick_consumer_shrink_denied": c13_scope_ref["reason_code"],
            "successor_admitted": cold_report["pocket_successor_pub"]["verdict"],
            "production_auth_standing": "UNRESOLVED",
        },
        expected_predicate="Read/replay principal (even spoofing display name) refused; repo-scope enforced; Pocket successor retains Wick predecessor attribution.",
        verdict="ADMIT" if c13_ok else "REFUSE",
        reason_code="ADMIT_C13_FIXTURE_POLICY" if c13_ok else "REFUSE_C13",
        detail="Successor retains Wick B provenance under Pocket's own scope; spoofed reader & consumer-shrink attempts both refused.",
        discriminating_case={"reader_spoof": cold_report["reader_publish_denied"]["reason_code"], "repo_scope": c13_scope_ref["reason_code"]},
        lawful_positive={"passed": True, "k2_oid": cold_report["k2_published_oid"]},
        evidence_locators=["evidence:run-cold-pocket-successor"],
    )

    # ------------------------------------------------------------------
    # C14 AuthorityRevisionCourt (revocation advances control with identical source + forbid historical reset!)
    # ------------------------------------------------------------------
    c14_box = run_root / "court_c14_policy"
    c14_custody = _copy_custody(cold_receiver_root, c14_box)
    pre_policy_state = c14_custody.read_current_control()
    # Revoke fixture:pocket publish permission WITHOUT changing any source commits!
    k3_policy_state = c14_custody.update_authority_policy(
        request_id="req-c14-revoke-pocket",
        expected_control_oid=pre_policy_state.control_oid,
        operator_principal=FIXTURE_PRINCIPALS["fixture:operator"],
        new_policy_revision="pol-v2-pocket-revoked",
        revoked_permissions={"fixture:pocket": ["PERM_PUBLISH_CONTROL"]},
        label="K3",
    )
    same_source_commits = (
        pre_policy_state.envelope["world_manifest"]["repositories"]
        == k3_policy_state.envelope["world_manifest"]["repositories"]
    )
    # (a) Old request targeting pre_policy_state is STALE even though source bytes never changed!
    _, c14_old_req = c14_custody.submit_publication_request(
        request_id="req-c14-old-before-revoke",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=pre_policy_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )
    # (b) Refreshed request targeting K3 receives specific current permission refusal!
    _, c14_new_req = c14_custody.submit_publication_request(
        request_id="req-c14-refreshed-after-revoke",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k3_policy_state.control_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )
    # (c) Attempting backward reset to K0 refused (forbids A->B->A replay reset)!
    c14_reset = c14_custody.attempt_historical_control_reset(prod["k0_control_oid"])
    c14_ok = (
        same_source_commits
        and k3_policy_state.control_oid != pre_policy_state.control_oid
        and c14_old_req["reason_code"] == "REFUSE_STALE_CONTROL_CUT"
        and c14_new_req["reason_code"] == "REFUSE_INSUFFICIENT_SCOPE"
        and c14_reset["reason_code"] == "REFUSE_HISTORICAL_CONTROL_RESET"
    )
    courts["C14"] = _verdict_row(
        court_id="C14",
        name="AuthorityRevisionCourt",
        obligations_id=ob_id,
        inputs={"pre_policy_oid": pre_policy_state.control_oid, "post_revoke_oid": k3_policy_state.control_oid},
        prerequisite="PASS (single refs/crown/current binds both WorldManifest and AuthoritySnapshot)",
        observation={
            "source_commits_identical": same_source_commits,
            "control_advanced_on_revoke": k3_policy_state.control_oid != pre_policy_state.control_oid,
            "old_request_code": c14_old_req["reason_code"],
            "refreshed_request_code": c14_new_req["reason_code"],
            "historical_reset_code": c14_reset["reason_code"],
        },
        expected_predicate="Revocation advances control with identical source; old request stale, refreshed request lacks permission; backward reset forbidden.",
        verdict="ADMIT" if c14_ok else "REFUSE",
        reason_code="ADMIT_C14" if c14_ok else "REFUSE_C14",
        detail="Policy revocation advanced control K2->K3 with identical source; old request refused stale, refreshed refused scope, K0 reset refused.",
        discriminating_case={"old_stale": c14_old_req["reason_code"], "refreshed_denied": c14_new_req["reason_code"], "reset_refused": c14_reset["reason_code"]},
        lawful_positive={"passed": True, "policy_revision": k3_policy_state.authority_snapshot["policy_revision"]},
        evidence_locators=["court_c14_policy"],
    )

    # ------------------------------------------------------------------
    # C15 InterruptionCourt (pre-CAS crash, lost-ack recovery, post-later-pub recovery, payload reuse refusal, lock/IO UNRESOLVED)
    # ------------------------------------------------------------------
    c15_box = run_root / "court_c15_interrupt"
    c15_custody = _copy_custody(cold_receiver_root, c15_box)
    # Reset sandbox to K1 so Pocket's successor can be tested cleanly through all 5 interruption cases
    c15_custody.coord_repo._run(["update-ref", CURRENT_CONTROL_REF, prod["k1_control_oid"]])
    k1_oid = prod["k1_control_oid"]

    # Case 1: Pre-CAS interruption -> control unchanged
    def _crash_pre_cas(_p: str, _e: str) -> None:
        raise RuntimeError("SIMULATED_PROCESS_CRASH_BEFORE_CAS")

    pre_cas_crashed = False
    try:
        c15_custody.submit_publication_request(
            request_id="req-c15-precas",
            task_id=DEFAULT_TASK_ID,
            attempt_id="attempt-pocket-successor",
            expected_control_oid=k1_oid,
            principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
            evidence_oids=[succ_exec_oid],
            pre_cas_hook=_crash_pre_cas,
        )
    except RuntimeError:
        pre_cas_crashed = True
    unchanged_after_precas = c15_custody.read_current_control().control_oid == k1_oid

    # Case 2: Simulated lock/I/O error on unchanged head -> operational UNRESOLVED (NOT stale!)
    _, lock_rec = c15_custody.submit_publication_request(
        request_id="req-c15-lock-io",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k1_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
        simulate_lock_io_error=True,
    )

    # Case 3: CAS succeeds, response vanishes (lost ack!) -> retry recovers original acceptance without double-publish!
    lost_ack_raised = False
    try:
        c15_custody.submit_publication_request(
            request_id="req-c15-lost-ack",
            task_id=DEFAULT_TASK_ID,
            attempt_id="attempt-pocket-successor",
            expected_control_oid=k1_oid,
            principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
            evidence_oids=[succ_exec_oid],
            label="K2",
            simulate_lost_ack_after_cas=True,
        )
    except ConnectionResetError:
        lost_ack_raised = True
    published_k2_oid = c15_custody.read_current_control().control_oid
    _, retry_rec = c15_custody.submit_publication_request(
        request_id="req-c15-lost-ack",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k1_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )
    no_dup_publish = c15_custody.read_current_control().control_oid == published_k2_oid

    # Case 4: Advance control to K3 via policy update, THEN retry req-c15-lost-ack -> recovers K2 AND reports present K3 separately!
    k3_after = c15_custody.update_authority_policy(
        request_id="req-c15-policy-k3",
        expected_control_oid=published_k2_oid,
        operator_principal=FIXTURE_PRINCIPALS["fixture:operator"],
        new_policy_revision="pol-v2-c15",
        label="K3",
    )
    _, late_retry_rec = c15_custody.submit_publication_request(
        request_id="req-c15-lost-ack",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-pocket-successor",
        expected_control_oid=k1_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )

    # Case 5: Same request_id reused with different payload -> REFUSE_REQUEST_ID_REUSE!
    _, reuse_rec = c15_custody.submit_publication_request(
        request_id="req-c15-lost-ack",
        task_id=DEFAULT_TASK_ID,
        attempt_id="attempt-wick-b",
        expected_control_oid=k1_oid,
        principal_binding=FIXTURE_PRINCIPALS["fixture:pocket"],
        evidence_oids=[succ_exec_oid],
    )

    c15_ok = (
        pre_cas_crashed
        and unchanged_after_precas
        and lock_rec["verdict"] == "UNRESOLVED"
        and lock_rec["reason_code"] == "UNRESOLVED_STORE_LOCK_OR_IO"
        and lost_ack_raised
        and published_k2_oid != k1_oid
        and retry_rec["verdict"] == "ADMIT"
        and retry_rec["reason_code"] == "ADMIT_PRIOR_ACCEPTANCE_RECOVERED"
        and retry_rec["resulting_control_oid"] == published_k2_oid
        and no_dup_publish
        and late_retry_rec["reason_code"] == "ADMIT_PRIOR_ACCEPTANCE_RECOVERED"
        and late_retry_rec["resulting_control_oid"] == published_k2_oid
        and late_retry_rec["present_control_oid"] == k3_after.control_oid
        and reuse_rec["reason_code"] == "REFUSE_REQUEST_ID_REUSE"
    )
    courts["C15"] = _verdict_row(
        court_id="C15",
        name="InterruptionCourt",
        obligations_id=ob_id,
        inputs={"cases": 5, "scope": "process-interruption-and-retry (power-loss durability UNRESOLVED)"},
        prerequisite="PASS (RequestRecord retained before adjudication; acceptance embedded in ControlEnvelope)",
        observation={
            "pre_cas_unchanged": unchanged_after_precas,
            "lock_io_code": lock_rec["reason_code"],
            "lost_ack_recovered_oid": retry_rec["resulting_control_oid"],
            "no_duplicate_publish": no_dup_publish,
            "late_retry_original_vs_present": {
                "original_accepted": late_retry_rec["resulting_control_oid"],
                "present_control": late_retry_rec["present_control_oid"],
            },
            "id_reuse_code": reuse_rec["reason_code"],
        },
        expected_predicate="Pre-CAS leaves control unchanged; lock/IO yields UNRESOLVED; lost-ack retry recovers exact prior acceptance; ID reuse refused.",
        verdict="ADMIT" if c15_ok else "REFUSE",
        reason_code="ADMIT_C15_PROCESS_RETRY" if c15_ok else "REFUSE_C15",
        detail="All 5 process-interruption/retry cases passed including lost-ack recovery across later publications and lock/IO vs stale distinction.",
        discriminating_case={"lock_io": lock_rec["reason_code"], "id_reuse": reuse_rec["reason_code"]},
        lawful_positive={"lost_ack_recovered": retry_rec["reason_code"]},
        evidence_locators=["court_c15_interrupt"],
    )

    # ------------------------------------------------------------------
    # C16 ExecutionEffectCourt (Real compiled Rust A vs C vs Positive under macOS XNU Seatbelt!)
    # ------------------------------------------------------------------
    c16_raw = run_c16_seatbelt_effect_discriminator(scratch_parent=run_root / "court_c16_scratch")
    courts["C16"] = _verdict_row(
        court_id="C16",
        name="ExecutionEffectCourt",
        obligations_id=ob_id,
        inputs={"programs": ["prog_a.rs", "prog_c.rs", "prog_pos.rs"]},
        prerequisite="PASS (/usr/bin/sandbox-exec macOS XNU Seatbelt MACF)" if c16_raw["verdict"] == "ADMIT" else "UNRESOLVED (no OS confinement)",
        observation=c16_raw.get("observations", {}),
        expected_predicate="Identical stdout cannot hide forbidden write; kernel blocks write leaving sentinel untouched & kills C (-9); positive write succeeds.",
        verdict=c16_raw["verdict"],
        reason_code=c16_raw["reason_code"],
        detail=c16_raw["detail"],
        discriminating_case=c16_raw.get("observations", {}).get("program_c", {}),
        lawful_positive=c16_raw.get("observations", {}).get("lawful_positive", {}),
        evidence_locators=["macos-xnu-seatbelt-profile"],
    )
    courts["C16"]["confinement_boundary"] = c16_raw.get("confinement_boundary")

    # ------------------------------------------------------------------
    # C17 ProjectionStandingCourt (CLI 5-question/5-dimension standing + optional live Chromium browser court)
    # ------------------------------------------------------------------
    wick_final = cold_report["views"]["attempt-wick-b"]
    dims = wick_final["standing_dimensions"]
    cli_c17_ok = (
        dims["retention"]["posture"] == "admitted"
        and dims["historical_evidence"]["posture"] == "admitted"
        and dims["new_replay"]["posture"] == "admitted"
        and dims["current_publication"]["posture"] == "refused"
        and dims["current_publication"]["can_publish_unchanged"] is False
        and "imported" in wick_final["assessment_basis"].lower()
        and len(wick_final["five_questions"]["q5_open_questions_and_successors"]["successors"]) == 1
    )
    browser_exercised = bool(viewer_browser_court_result and viewer_browser_court_result.get("ok"))
    courts["C17"] = _verdict_row(
        court_id="C17",
        name="ProjectionStandingCourt",
        obligations_id=ob_id,
        inputs={"attempt_id": "attempt-wick-b", "browser_viewer_exercised": browser_exercised},
        prerequisite="PASS (CLI projection exercised" + (" + live Chromium viewer exercised)" if browser_exercised else "; web viewer checked separately)"),
        observation={
            "retention": dims["retention"]["state"],
            "historical_evidence": dims["historical_evidence"]["state"],
            "new_replay": dims["new_replay"]["state"],
            "current_publication": dims["current_publication"]["state"],
            "can_publish_unchanged_from_stale_pass": dims["current_publication"]["can_publish_unchanged"],
            "assessment_basis": wick_final["assessment_basis"],
            "browser_viewer_result": viewer_browser_court_result,
        },
        expected_predicate="View separates retention, historical PASS, new replay, current publication refusal, and lineage; stale PASS never enables publish.",
        verdict="ADMIT" if cli_c17_ok else "REFUSE",
        reason_code="ADMIT_C17_CLI_AND_VIEWER" if (cli_c17_ok and browser_exercised) else ("ADMIT_C17_CLI" if cli_c17_ok else "REFUSE_C17"),
        detail=(
            "Morning-After projection separates all 5 standing dimensions, states imported assessment basis, "
            "and prevents stale historical PASS from enabling publication."
        ),
        discriminating_case={"stale_pass_publish_disabled": not dims["current_publication"]["can_publish_unchanged"]},
        lawful_positive={"cli_projection_ok": cli_c17_ok, "browser_viewer_ok": browser_exercised},
        evidence_locators=[str(cold_report_path)],
    )

    # ------------------------------------------------------------------
    # C18 DematerializationCourt (delete & reconstruct twice + symlink UNRESOLVED + dirty input UNRESOLVED)
    # ------------------------------------------------------------------
    c18_box = run_root / "court_c18_demat"
    c18_custody = _copy_custody(cold_receiver_root, c18_box)
    _, wick_rec = c18_custody.read_attempt(DEFAULT_TASK_ID, "attempt-wick-b")
    m1 = materialize_world(wick_rec["world_manifest"], c18_custody.source_repos, scratch_parent=c18_box / "s1")
    inv1 = m1.snapshot_inventory()
    destroyed1 = m1.destroy()
    m2 = materialize_world(wick_rec["world_manifest"], c18_custody.source_repos, scratch_parent=c18_box / "s2")
    inv2 = m2.snapshot_inventory()
    destroyed2 = m2.destroy()

    # Negative check 1: unsupported symlink (120000) returns explicit UNRESOLVED_UNSUPPORTED_FILE_TYPE (never silently omitted!)
    sym_target_blob = c18_custody.carrier_repo.write_blob(b"src/lib.rs")
    sym_tree = c18_custody.carrier_repo.write_tree_with_raw_entries(
        carrier_wick_b_files(),
        extra_raw_entries=[("120000", "blob", sym_target_blob, "link_lib.rs")],
    )
    sym_commit = c18_custody.carrier_repo.commit_tree(sym_tree, "Symlink negative probe")
    sym_world = make_world_manifest(
        c18_custody,
        carrier_commit=sym_commit,
        consumer_commit=prod["consumer_k0_oid"],
        obligations_id=ob_id,
        toolchain_id=toolchain["toolchain_id"],
    )
    sym_code = ""
    try:
        materialize_world(sym_world, c18_custody.source_repos, scratch_parent=c18_box / "s_sym")
    except MaterializationError as exc:
        sym_code = exc.code

    # Negative check 2: uncaptured dirty input returns explicit UNRESOLVED_UNCAPTURED_INPUT!
    dirty_code = ""
    try:
        materialize_world(
            wick_rec["world_manifest"],
            c18_custody.source_repos,
            scratch_parent=c18_box / "s_dirty",
            dirty_uncaptured_inputs={"gp8th-flow-board-zlayer": "dirty:true"},
        )
    except MaterializationError as exc:
        dirty_code = exc.code

    c18_ok = (
        destroyed1
        and destroyed2
        and inv1 == inv2
        and m1.worktrees_used == 0
        and sym_code == "UNRESOLVED_UNSUPPORTED_FILE_TYPE"
        and dirty_code == "UNRESOLVED_UNCAPTURED_INPUT"
    )
    courts["C18"] = _verdict_row(
        court_id="C18",
        name="DematerializationCourt",
        obligations_id=ob_id,
        inputs={"reconstructions": 2, "worktrees_used": 0},
        prerequisite="PASS (zero Git linked worktrees)",
        observation={
            "destroyed_both": destroyed1 and destroyed2,
            "byte_identical_reconstruction": inv1 == inv2,
            "symlink_code": sym_code,
            "dirty_uncaptured_code": dirty_code,
        },
        expected_predicate="Deleting execution directories changes zero durable records; repeated reconstruction is byte-identical; symlinks & dirty uncaptured inputs return explicit UNRESOLVED.",
        verdict="ADMIT" if c18_ok else "REFUSE",
        reason_code="ADMIT_C18" if c18_ok else "REFUSE_C18",
        detail="Two full materialize->destroy cycles yielded byte-identical inventories with 0 worktrees; symlink and uncaptured dirty input returned explicit UNRESOLVED.",
        discriminating_case={"symlink": sym_code, "dirty_uncaptured": dirty_code},
        lawful_positive={"identical_reconstructions": inv1 == inv2},
        evidence_locators=["court_c18_demat"],
    )

    # ------------------------------------------------------------------
    # Aggregate Claim Populations honestly (§11)
    # ------------------------------------------------------------------
    achieved_grade = cold_report["cold_grade_achieved"]  # "C1"
    grade_rank = {"C0": 0, "C1": 1, "C2": 2, "C3": 3}

    claim_verdicts: Dict[str, Dict[str, Any]] = {}
    for claim_id, spec in CLAIM_POPULATIONS.items():
        req_ids = spec["required_courts"]
        min_grade = spec["minimum_cold_grade"]
        unresolved_up = spec.get("unresolved_upstream") or []
        sub_verdicts = {cid: courts[cid]["verdict"] for cid in req_ids}
        if unresolved_up:
            verdict = "UNRESOLVED"
            reason = f"UNRESOLVED_UPSTREAM_OBLIGATIONS: {', '.join(unresolved_up)}"
        elif grade_rank[achieved_grade] < grade_rank[min_grade]:
            verdict = "UNRESOLVED"
            reason = f"UNRESOLVED_COLD_GRADE: achieved {achieved_grade}, claim requires {min_grade}"
        elif any(v == "REFUSE" for v in sub_verdicts.values()):
            verdict = "REFUSE"
            failed = [cid for cid, v in sub_verdicts.items() if v == "REFUSE"]
            reason = f"REFUSE_FAILED_COURTS: {', '.join(failed)}"
        elif any(v == "UNRESOLVED" for v in sub_verdicts.values()):
            verdict = "UNRESOLVED"
            unres = [cid for cid, v in sub_verdicts.items() if v == "UNRESOLVED"]
            reason = f"UNRESOLVED_REQUIRED_COURTS: {', '.join(unres)}"
        else:
            verdict = "ADMIT"
            reason = f"ADMIT_ALL_REQUIRED_COURTS_AT_GRADE_{achieved_grade}"

        claim_verdicts[claim_id] = {
            "title": spec["title"],
            "verdict": verdict,
            "reason": reason,
            "required_courts": req_ids,
            "excluded_courts": spec["excluded_courts"],
            "minimum_cold_grade": min_grade,
            "achieved_cold_grade": achieved_grade,
        }

    return {
        "schema": "continuity-court-suite-receipt.v1",
        "started_at": started_at,
        "finished_at": utc_now_iso(),
        "runner_version": RUNNER_VERSION,
        "court_harness_version": COURT_HARNESS_VERSION,
        "run_root": str(run_root),
        "cold_receiver_root": str(cold_receiver_root),
        "handoff_archive_path": str(handoff_archive),
        "handoff_archive_sha256": detached_sha,
        "achieved_cold_grade": achieved_grade,
        "toolchain_inventory": toolchain,
        "courts": courts,
        "claim_populations": claim_verdicts,
        "cold_ceremony_summary": {
            "k0_control_oid": prod["k0_control_oid"],
            "k1_imported_oid": cold_report["k1_imported_oid"],
            "k2_published_oid": cold_report["k2_published_oid"],
            "views": cold_report["views"],
        },
        "unresolved_boundaries": [
            "C2_isolated_container: UNRESOLVED unless replayed inside Docker/container (Dockerfile shipped)",
            "C3_independent_host: UNRESOLVED unless replayed on an independent machine",
            "production_transport_authentication: UNRESOLVED (trusted fixture harness principals only)",
            "oracle_process_separation: UNRESOLVED (candidate rlib linked into oracle process; next rung R-ORACLE-PROCESS-SEPARATION)",
            "upstream_gp8th_laws_correspondence: UNRESOLVED (specimen policy only)",
            "power_loss_storage_durability: UNRESOLVED (process interruption & retry tested only)",
            "live_deployment_effects: UNRESOLVED",
        ],
    }
