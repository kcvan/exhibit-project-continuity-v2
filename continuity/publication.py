"""Single-envelope CAS publication, retention roots, idempotent lost-ack recovery & authority revision laws.

Enforces §6 & §7 of Kite's build brief:
- Single mutable control ref: `refs/crown/current` in `fixture-coordination.git`.
- Readers resolve `refs/crown/current` ONCE into an immutable ControlEnvelope commit OID.
- Losing proposals get explicit retention roots in EVERY source repo (`refs/proposals/<task-id>/<attempt-id>`)
  and in coordination (`refs/attempts/<task-id>/<attempt-id>`, `refs/tasks/<task-id>/<ver>`, `refs/evidence/<run-id>`,
  `refs/requests/<request-id>`).
- RequestRecord is retained via absence-checked ref creation BEFORE adjudication.
- Lost-acknowledgement retries recover original accepted control OID via `(request_id, request_digest)` in
  retained control parent history without double-publishing; same request_id with different payload refuses reuse.
- Policy-only updates advance `refs/crown/current` even with identical source commits.
- Moving `refs/crown/current` backward to a historical envelope OID is refused (no A->B->A reset).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import COURT_HARNESS_VERSION, MATERIALIZER_VERSION, RUNNER_VERSION
from .fixtures import EXTERNAL_ORACLE_RUST
from .object_store import BareRepo
from .policy import (
    FIXTURE_PRINCIPALS,
    PUBLICATION_REQUIRED_COURTS,
    build_authority_snapshot,
    check_principal_authorization,
)
from .records import (
    RecordValidationError,
    build_attempt_record,
    build_control_envelope,
    build_publication_receipt,
    build_request_record,
    build_task_record,
    canonical_json_bytes,
    sha256_bytes,
    sha256_canonical,
    validate_decimal_int,
    validate_oid,
    validate_ref_segment,
)

CURRENT_CONTROL_REF = "refs/crown/current"
ORACLE_PIN_REF = "refs/bootstrap/external-oracle"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def proposal_ref(task_id: str, attempt_id: str) -> str:
    return f"refs/proposals/{validate_ref_segment(task_id, 'task_id')}/{validate_ref_segment(attempt_id, 'attempt_id')}"


def attempt_ref(task_id: str, attempt_id: str) -> str:
    return f"refs/attempts/{validate_ref_segment(task_id, 'task_id')}/{validate_ref_segment(attempt_id, 'attempt_id')}"


def task_version_ref(task_id: str, record_version: str) -> str:
    return f"refs/tasks/{validate_ref_segment(task_id, 'task_id')}/{validate_ref_segment(record_version, 'record_version')}"


def evidence_ref(run_id: str) -> str:
    return f"refs/evidence/{validate_ref_segment(run_id, 'run_id')}"


def request_ref(request_id: str) -> str:
    return f"refs/requests/{validate_ref_segment(request_id, 'request_id')}"


def authority_ref(policy_revision: str) -> str:
    return f"refs/authority/{validate_ref_segment(policy_revision, 'policy_revision')}"


@dataclass(frozen=True)
class PinnedControlState:
    control_oid: str
    envelope: Dict[str, Any]
    authority_snapshot: Dict[str, Any]
    obligation_manifest: Dict[str, Any]


def evaluate_declared_range_court(
    *,
    carrier_contract: Mapping[str, Any],
    consumer_requirements: Mapping[str, Any],
    obligation_manifest: Mapping[str, Any],
) -> Dict[str, Any]:
    """C11 DeclaredRangeCourt: exact finite arithmetic check on declared unsigned fixed-width model."""
    encoding = carrier_contract.get("encoding")
    allowed_encodings = set(obligation_manifest.get("allowed_encoding_semantics") or ())
    if encoding not in allowed_encodings:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "UNRESOLVED",
            "reason_code": "UNRESOLVED_UNKNOWN_ENCODING_SEMANTICS",
            "detail": f"Encoding {encoding!r} outside adopted obligation semantics {sorted(allowed_encodings)}",
        }
    width_raw = carrier_contract.get("width_bits")
    allowed_widths = set(obligation_manifest.get("allowed_fixed_widths_bits") or ())
    if width_raw not in allowed_widths:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "REFUSE",
            "reason_code": "REFUSE_UNALLOWED_WIDTH",
            "detail": f"width_bits {width_raw!r} not in allowed fixture widths {sorted(allowed_widths)}",
        }
    try:
        req_min = validate_decimal_int(consumer_requirements.get("required_min"), "required_min")
        req_max = validate_decimal_int(consumer_requirements.get("required_max"), "required_max")
        width_bits = validate_decimal_int(width_raw, "width_bits")
    except RecordValidationError as exc:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "UNRESOLVED",
            "reason_code": "UNRESOLVED_MISSING_OR_MALFORMED_BOUNDS",
            "detail": str(exc),
        }

    if req_min < 0 or req_min > req_max:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "REFUSE",
            "reason_code": "REFUSE_EMPTY_OR_REVERSED_INTERVAL",
            "detail": f"Invalid required interval [{req_min}, {req_max}] (must satisfy 0 <= min <= max)",
        }

    capacity_max = (1 << width_bits) - 1
    domain_max = 65535
    if req_max > domain_max:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "REFUSE",
            "reason_code": "REFUSE_EXCEEDS_FIXTURE_U16_DOMAIN",
            "detail": f"required_max {req_max} exceeds fixture u16 ceiling {domain_max}",
        }
    if req_max > capacity_max:
        return {
            "court_id": "C11",
            "name": "DeclaredRangeCourt",
            "verdict": "REFUSE",
            "reason_code": "REFUSE_RANGE_EXCEEDS_CARRIER_CAPACITY",
            "detail": f"Required maximum {req_max} exceeds {width_bits}-bit unsigned capacity {capacity_max} (interval {req_min}..={req_max})",
            "required_min": str(req_min),
            "required_max": str(req_max),
            "width_bits": str(width_bits),
            "capacity_max": str(capacity_max),
        }
    return {
        "court_id": "C11",
        "name": "DeclaredRangeCourt",
        "verdict": "ADMIT",
        "reason_code": "ADMIT_DECLARED_RANGE_FITS",
        "detail": f"Ordered interval {req_min}..={req_max} ({req_max - req_min + 1} values) fits unsigned {width_bits}-bit ceiling {capacity_max}",
        "required_min": str(req_min),
        "required_max": str(req_max),
        "width_bits": str(width_bits),
        "capacity_max": str(capacity_max),
    }


class ContinuityCustody:
    """Coordinator over three bare sha256 Git stores (carrier, consumer, coordination)."""

    def __init__(
        self,
        *,
        carrier_repo: BareRepo,
        consumer_repo: BareRepo,
        coord_repo: BareRepo,
        assessment_basis: str = "live-fixture-authority",
    ) -> None:
        self.carrier_repo = carrier_repo
        self.consumer_repo = consumer_repo
        self.coord_repo = coord_repo
        self.assessment_basis = assessment_basis
        self.source_repos: Dict[str, BareRepo] = {
            "fixture-carrier": carrier_repo,
            "fixture-consumer": consumer_repo,
        }

    def all_repos(self) -> Dict[str, BareRepo]:
        return {
            "fixture-carrier": self.carrier_repo,
            "fixture-consumer": self.consumer_repo,
            "fixture-coordination": self.coord_repo,
        }

    def init_all_bare_stores(self) -> None:
        for repo in self.all_repos().values():
            repo.init()

    def pin_external_oracle(self) -> Tuple[str, Dict[str, Any]]:
        """Commit external Rust oracle into fixture-coordination (outside candidate repos)."""
        existing = self.coord_repo.resolve_ref(ORACLE_PIN_REF)
        if existing is not None:
            meta = self.coord_repo.read_json_from_commit(existing, "oracle_meta.json")
            return existing, meta
        oracle_bytes = EXTERNAL_ORACLE_RUST.encode("utf-8")
        meta = {
            "schema": "external-oracle-pin.v1",
            "harness_version": COURT_HARNESS_VERSION,
            "runner_version": RUNNER_VERSION,
            "materializer_version": MATERIALIZER_VERSION,
            "oracle_file": "court/roundtrip.rs",
            "oracle_sha256": sha256_bytes(oracle_bytes),
            "process_boundary_note": (
                "External oracle lives outside candidate source repos so proposals cannot delete assertions; "
                "linking candidate rlib into the oracle test binary shares an execution process boundary "
                "(separate candidate-process isolation is named next rung R-ORACLE-PROCESS-SEPARATION)."
            ),
        }
        commit_oid, tree_oid = self.coord_repo.commit_files(
            {
                "court/roundtrip.rs": (oracle_bytes, "100644"),
                "oracle_meta.json": (canonical_json_bytes(meta), "100644"),
            },
            message="Pin external Rust roundtrip court oracle",
            author_name="Fixture Operator (synthetic fixture)",
            author_email="operator@fixture.local",
        )
        ok, err = self.coord_repo.create_ref_absent(ORACLE_PIN_REF, commit_oid)
        if not ok:
            raise RuntimeError(f"Failed pinning external oracle ref: {err}")
        meta_with_oid = dict(meta)
        meta_with_oid["oracle_commit_oid"] = commit_oid
        meta_with_oid["oracle_tree_oid"] = tree_oid
        return commit_oid, meta_with_oid

    def read_external_oracle(self) -> Tuple[str, bytes, Dict[str, Any]]:
        oid = self.coord_repo.resolve_ref(ORACLE_PIN_REF)
        if oid is None:
            raise RuntimeError("External oracle ref missing in coordination store")
        code = self.coord_repo.read_file_from_commit(oid, "court/roundtrip.rs")
        meta = self.coord_repo.read_json_from_commit(oid, "oracle_meta.json")
        if sha256_bytes(code) != meta["oracle_sha256"]:
            raise RecordValidationError("REFUSE_ORACLE_DIGEST_MISMATCH", "Pinned oracle bytes failed SHA-256 verification")
        meta = dict(meta)
        meta["oracle_commit_oid"] = oid
        return oid, code, meta

    def store_authority_snapshot(
        self,
        snapshot: Mapping[str, Any],
        obligations: Mapping[str, Any],
        *,
        parent_oids: Sequence[str] = (),
    ) -> str:
        rev = str(snapshot["policy_revision"])
        ref = authority_ref(rev)
        existing = self.coord_repo.resolve_ref(ref)
        if existing is not None:
            return existing
        commit_oid, _ = self.coord_repo.commit_files(
            {
                "authority_snapshot.json": (canonical_json_bytes(snapshot), "100644"),
                "obligation_population_manifest.json": (canonical_json_bytes(obligations), "100644"),
            },
            message=f"Retain authority snapshot {rev}",
            parents=parent_oids,
            author_name="Fixture Operator (synthetic fixture)",
            author_email="operator@fixture.local",
        )
        ok, err = self.coord_repo.create_ref_absent(ref, commit_oid)
        if not ok:
            raise RuntimeError(f"Failed creating authority ref {ref}: {err}")
        return commit_oid

    def bootstrap_k0(
        self,
        *,
        world_manifest: Mapping[str, Any],
        evidence_oids: Sequence[str],
        policy_revision: str = "pol-v1",
        timestamp: str = "2026-12-06T22:00:00Z",
    ) -> PinnedControlState:
        """Create initial ControlEnvelope K0 and pin refs/crown/current via absence-checked creation."""
        snapshot, obligations = build_authority_snapshot(policy_revision=policy_revision, adopted_at=timestamp)
        auth_oid = self.store_authority_snapshot(snapshot, obligations)
        envelope = build_control_envelope(
            sequence=0,
            label="K0",
            world_manifest=world_manifest,
            authority_snapshot=snapshot,
            authority_snapshot_oid=auth_oid,
            obligation_population_id=snapshot["obligation_population_id"],
            admission_evidence_oids=evidence_oids,
            accepted_request_id="req-bootstrap-k0",
            accepted_request_digest=sha256_canonical({"bootstrap": "K0", "world": world_manifest}),
            accepted_attempt_id="base-k0",
            accepted_attempt_oid=None,
            transition_kind="bootstrap",
            predecessor_control_oid=None,
            admitted_at=timestamp,
        )
        commit_oid, _ = self.coord_repo.commit_files(
            {"control_envelope.json": (canonical_json_bytes(envelope), "100644")},
            message="Bootstrap ControlEnvelope K0 (base world W0)",
            parents=(),
            author_name="Fixture Operator (synthetic fixture)",
            author_email="operator@fixture.local",
            timestamp=timestamp,
        )
        ok, err = self.coord_repo.create_ref_absent(CURRENT_CONTROL_REF, commit_oid)
        if not ok:
            raise RuntimeError(f"Failed bootstrapping {CURRENT_CONTROL_REF}: {err}")
        return PinnedControlState(
            control_oid=commit_oid,
            envelope=envelope,
            authority_snapshot=snapshot,
            obligation_manifest=obligations,
        )

    def read_control_by_oid(self, control_oid: str) -> PinnedControlState:
        validate_oid(control_oid, "sha256", "control_oid")
        envelope = self.coord_repo.read_json_from_commit(control_oid, "control_envelope.json")
        auth_oid = str(envelope["authority_snapshot_oid"])
        snapshot = self.coord_repo.read_json_from_commit(auth_oid, "authority_snapshot.json")
        obligations = self.coord_repo.read_json_from_commit(auth_oid, "obligation_population_manifest.json")
        if sha256_canonical(snapshot) != envelope["authority_snapshot_sha256"]:
            raise RecordValidationError("REFUSE_AUTHORITY_DIGEST_MISMATCH", "Authority snapshot digest mismatch")
        return PinnedControlState(
            control_oid=control_oid,
            envelope=envelope,
            authority_snapshot=snapshot,
            obligation_manifest=obligations,
        )

    def read_current_control(self) -> PinnedControlState:
        """Resolve refs/crown/current ONCE into an immutable ControlEnvelope commit OID."""
        oid = self.coord_repo.resolve_ref(CURRENT_CONTROL_REF)
        if oid is None:
            raise RuntimeError(f"{CURRENT_CONTROL_REF} is not initialized")
        return self.read_control_by_oid(oid)

    def read_source_contracts(self, world_manifest: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        repos_by_id = {r["repo_id"]: r for r in world_manifest["repositories"]}
        c_oid = repos_by_id["fixture-carrier"]["commit_oid"]
        u_oid = repos_by_id["fixture-consumer"]["commit_oid"]
        carrier_contract = self.carrier_repo.read_json_from_commit(c_oid, "contract.json")
        consumer_reqs = self.consumer_repo.read_json_from_commit(u_oid, "requirements.json")
        return carrier_contract, consumer_reqs

    def _next_task_version(self, task_id: str) -> Tuple[str, Optional[str], Optional[Dict[str, Any]]]:
        prefix = f"refs/tasks/{validate_ref_segment(task_id, 'task_id')}/"
        existing = self.coord_repo.list_refs(prefix)
        if not existing:
            return "v0001", None, None
        latest_ref = sorted(existing.keys())[-1]
        latest_oid = existing[latest_ref]
        latest_ver = latest_ref.split("/")[-1]
        num = int(latest_ver[1:]) if latest_ver.startswith("v") and latest_ver[1:].isdigit() else len(existing)
        prev_record = self.coord_repo.read_json_from_commit(latest_oid, "task_record.json")
        return f"v{num + 1:04d}", latest_oid, prev_record

    def read_latest_task_record(self, task_id: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        prefix = f"refs/tasks/{validate_ref_segment(task_id, 'task_id')}/"
        existing = self.coord_repo.list_refs(prefix)
        if not existing:
            return None
        latest_ref = sorted(existing.keys())[-1]
        oid = existing[latest_ref]
        return oid, self.coord_repo.read_json_from_commit(oid, "task_record.json")

    def retain_proposal(
        self,
        *,
        task_id: str,
        attempt_id: str,
        title: str,
        attribution: Mapping[str, Any],
        predecessor_attempt_ids: Sequence[str],
        predecessor_relationship: str,
        expected_control_oid: str,
        world_manifest: Mapping[str, Any],
        intent: str,
        behavior_to_preserve: str,
        change_description: str,
        obligation_population_id: str,
        recipe_locator: Mapping[str, Any],
        toolchain_locator: Mapping[str, Any],
        open_questions: Sequence[str],
        task_title: str = "Bounded Integer Carrier Evolution",
        task_intent: str = "Evolve carrier storage and consumer range without losing rejected alternatives.",
        timestamp: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """Retain source proposal roots across ALL source repos AND frozen AttemptRecord BEFORE acknowledging."""
        ts = timestamp or utc_now_iso()
        attempt = build_attempt_record(
            task_id=task_id,
            attempt_id=attempt_id,
            title=title,
            attribution=attribution,
            predecessor_attempt_ids=predecessor_attempt_ids,
            predecessor_relationship=predecessor_relationship,
            expected_control_oid=expected_control_oid,
            world_manifest=world_manifest,
            intent=intent,
            behavior_to_preserve=behavior_to_preserve,
            change_description=change_description,
            obligation_population_id=obligation_population_id,
            recipe_locator=recipe_locator,
            toolchain_locator=toolchain_locator,
            open_questions=open_questions,
            created_at=ts,
        )

        # 1. Verify every source object exists and matches its tree OID BEFORE creating roots
        pref = proposal_ref(task_id, attempt_id)
        for repo_spec in world_manifest["repositories"]:
            rid = str(repo_spec["repo_id"])
            repo = self.source_repos.get(rid)
            if repo is None:
                raise RecordValidationError("UNRESOLVED_MISSING_REPO_STORE", f"Unknown source repo {rid}")
            c_oid = str(repo_spec["commit_oid"])
            t_oid = str(repo_spec["tree_oid"])
            if not repo.cat_file_exists(c_oid):
                raise RecordValidationError("REFUSE_MISSING_SOURCE_COMMIT", f"{rid} missing commit {c_oid}")
            if repo.read_commit_tree(c_oid) != t_oid:
                raise RecordValidationError("REFUSE_TREE_OID_MISMATCH", f"{rid} tree mismatch for {c_oid}")

        # 2. Create explicit immutable proposal ref in EVERY source repository
        for repo_spec in world_manifest["repositories"]:
            rid = str(repo_spec["repo_id"])
            repo = self.source_repos[rid]
            c_oid = str(repo_spec["commit_oid"])
            existing_src_oid = repo.resolve_ref(pref)
            if existing_src_oid is not None:
                if existing_src_oid != c_oid:
                    raise RecordValidationError(
                        "REFUSE_ATTEMPT_ID_REUSE",
                        f"Ref {pref} in {rid} already points to {existing_src_oid}, refusing overwrite with {c_oid}",
                    )
            else:
                ok, err = repo.create_ref_absent(pref, c_oid)
                if not ok:
                    raise RecordValidationError("REFUSE_ATTEMPT_REF_RACE", f"Could not create {pref} in {rid}: {err}")

        # 3. Create frozen immutable AttemptRecord commit & root in coordination repo
        aref = attempt_ref(task_id, attempt_id)
        existing_attempt_oid = self.coord_repo.resolve_ref(aref)
        if existing_attempt_oid is not None:
            existing_rec = self.coord_repo.read_json_from_commit(existing_attempt_oid, "attempt_record.json")
            if sha256_canonical(existing_rec) != sha256_canonical(attempt):
                raise RecordValidationError(
                    "REFUSE_ATTEMPT_ID_REUSE",
                    f"Attempt {aref} already exists with different immutable contents",
                )
            return existing_attempt_oid, existing_rec

        attempt_commit_oid, _ = self.coord_repo.commit_files(
            {"attempt_record.json": (canonical_json_bytes(attempt), "100644")},
            message=f"Retain AttemptRecord {task_id}/{attempt_id}",
            author_name=str(attribution.get("display_name", "Synthetic Fixture")),
            author_email=f"{attribution.get('principal_id', 'fixture').replace(':', '_')}@fixture.local",
            timestamp=ts,
        )
        ok, err = self.coord_repo.create_ref_absent(aref, attempt_commit_oid)
        if not ok:
            raise RecordValidationError("REFUSE_ATTEMPT_ID_REUSE", f"Failed creating {aref}: {err}")

        # 4. Append new versioned TaskRecord indexing this attempt (immutable earlier versions preserved)
        next_ver, prev_oid, prev_task = self._next_task_version(task_id)
        attempts_list = list(prev_task["attempts"]) if prev_task else []
        attempts_list.append({
            "attempt_id": attempt_id,
            "attempt_oid": attempt_commit_oid,
            "attempt_ref": aref,
            "title": title,
            "principal_id": str(attribution["principal_id"]),
            "world_manifest_sha256": attempt["world_manifest_sha256"],
        })
        evidence_list = list(prev_task["evidence_index"]) if prev_task else []
        combined_questions = list(prev_task["open_questions"]) if prev_task else []
        for q in open_questions:
            if q not in combined_questions:
                combined_questions.append(q)

        task_rec = build_task_record(
            task_id=task_id,
            record_version=next_ver,
            title=prev_task["title"] if prev_task else task_title,
            human_intent=prev_task["human_intent"] if prev_task else task_intent,
            originating_attribution=prev_task["originating_attribution"] if prev_task else attribution,
            behavior_to_preserve=prev_task["behavior_to_preserve"] if prev_task else behavior_to_preserve,
            obligation_population_id=obligation_population_id,
            open_questions=combined_questions,
            attempts=attempts_list,
            evidence_index=evidence_list,
            updated_at=ts,
        )
        t_commit, _ = self.coord_repo.commit_files(
            {"task_record.json": (canonical_json_bytes(task_rec), "100644")},
            message=f"TaskRecord {task_id} {next_ver}: index attempt {attempt_id}",
            parents=[prev_oid] if prev_oid else (),
            author_name="Fixture Operator (synthetic fixture)",
            author_email="operator@fixture.local",
            timestamp=ts,
        )
        tref = task_version_ref(task_id, next_ver)
        ok, err = self.coord_repo.create_ref_absent(tref, t_commit)
        if not ok:
            raise RuntimeError(f"Failed creating task version ref {tref}: {err}")

        # 5. Verify retention closure before acknowledging
        assert self.coord_repo.resolve_ref(aref) == attempt_commit_oid
        for repo_spec in world_manifest["repositories"]:
            repo = self.source_repos[str(repo_spec["repo_id"])]
            assert repo.resolve_ref(pref) == str(repo_spec["commit_oid"])

        return attempt_commit_oid, attempt

    def read_attempt(self, task_id: str, attempt_id: str) -> Tuple[str, Dict[str, Any]]:
        aref = attempt_ref(task_id, attempt_id)
        oid = self.coord_repo.resolve_ref(aref)
        if oid is None:
            raise RecordValidationError("UNRESOLVED_ATTEMPT_MISSING", f"Attempt ref not found: {aref}")
        rec = self.coord_repo.read_json_from_commit(oid, "attempt_record.json")
        return oid, rec

    def attach_evidence(
        self,
        *,
        run_id: str,
        receipt: Mapping[str, Any],
        extra_files: Optional[Mapping[str, Tuple[bytes, str]]] = None,
        task_id: Optional[str] = None,
        attempt_id: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> str:
        """Retain immutable ExecutionReceipt or PublicationReceipt and append to TaskRecord index without mutating AttemptRecord."""
        ts = timestamp or utc_now_iso()
        eref = evidence_ref(run_id)
        existing = self.coord_repo.resolve_ref(eref)
        if existing is not None:
            old = self.coord_repo.read_json_from_commit(existing, "receipt.json")
            if sha256_canonical(old) != sha256_canonical(receipt):
                raise RecordValidationError("REFUSE_EVIDENCE_ID_REUSE", f"Evidence ref {eref} already exists with different bytes")
            return existing

        files: Dict[str, Tuple[bytes, str]] = {"receipt.json": (canonical_json_bytes(receipt), "100644")}
        if extra_files:
            files.update(extra_files)
        commit_oid, _ = self.coord_repo.commit_files(
            files,
            message=f"Retain evidence {run_id} ({receipt.get('schema')})",
            author_name="Continuity Runner (synthetic fixture)",
            author_email="runner@fixture.local",
            timestamp=ts,
        )
        ok, err = self.coord_repo.create_ref_absent(eref, commit_oid)
        if not ok:
            raise RecordValidationError("REFUSE_EVIDENCE_ID_REUSE", f"Failed creating {eref}: {err}")

        # Attach via new TaskRecord version so AttemptRecord remains strictly immutable
        if task_id is not None:
            next_ver, prev_oid, prev_task = self._next_task_version(task_id)
            if prev_task is not None:
                ev_list = list(prev_task["evidence_index"])
                ev_list.append({
                    "run_id": run_id,
                    "evidence_oid": commit_oid,
                    "evidence_ref": eref,
                    "schema": str(receipt.get("schema", "")),
                    "attempt_id": attempt_id or receipt.get("attempt_id"),
                    "semantic_result": receipt.get("semantic_result") or receipt.get("verdict"),
                    "replay_of_receipt_oid": receipt.get("replay_of_receipt_oid"),
                    "environment_grade": receipt.get("environment_grade"),
                })
                task_rec = build_task_record(
                    task_id=task_id,
                    record_version=next_ver,
                    title=prev_task["title"],
                    human_intent=prev_task["human_intent"],
                    originating_attribution=prev_task["originating_attribution"],
                    behavior_to_preserve=prev_task["behavior_to_preserve"],
                    obligation_population_id=prev_task["obligation_population_id"],
                    open_questions=prev_task["open_questions"],
                    attempts=prev_task["attempts"],
                    evidence_index=ev_list,
                    updated_at=ts,
                )
                t_commit, _ = self.coord_repo.commit_files(
                    {"task_record.json": (canonical_json_bytes(task_rec), "100644")},
                    message=f"TaskRecord {task_id} {next_ver}: attach evidence {run_id}",
                    parents=[prev_oid] if prev_oid else (),
                    author_name="Fixture Operator (synthetic fixture)",
                    author_email="operator@fixture.local",
                    timestamp=ts,
                )
                ok2, err2 = self.coord_repo.create_ref_absent(task_version_ref(task_id, next_ver), t_commit)
                if not ok2:
                    raise RuntimeError(f"Failed advancing task index {task_id}/{next_ver}: {err2}")

        return commit_oid

    def find_prior_acceptance(
        self,
        request_id: str,
        request_digest: str,
    ) -> Optional[Tuple[str, Dict[str, Any], str]]:
        """Search retained control parent chain for prior acceptance of exact (request_id, request_digest)."""
        present_oid = self.coord_repo.resolve_ref(CURRENT_CONTROL_REF)
        if present_oid is None:
            return None
        for cid in self.coord_repo.walk_first_parent_chain(present_oid):
            env = self.coord_repo.read_json_from_commit(cid, "control_envelope.json")
            if env.get("accepted_request_id") == request_id and env.get("accepted_request_digest") == request_digest:
                return cid, env, present_oid
        return None

    def _retain_request_record(self, req_record: Mapping[str, Any], timestamp: str) -> Tuple[bool, str, str]:
        rref = request_ref(str(req_record["request_id"]))
        existing = self.coord_repo.resolve_ref(rref)
        if existing is not None:
            old = self.coord_repo.read_json_from_commit(existing, "request_record.json")
            if (
                old.get("payload_digest") != req_record.get("payload_digest")
                or old.get("principal_binding") != req_record.get("principal_binding")
            ):
                return False, existing, "REFUSE_REQUEST_ID_REUSE"
            return True, existing, "REUSED_IDENTICAL_REQUEST"
        commit_oid, _ = self.coord_repo.commit_files(
            {"request_record.json": (canonical_json_bytes(req_record), "100644")},
            message=f"Retain RequestRecord {req_record['request_id']}",
            author_name=str(req_record["principal_binding"].get("display_name", "Synthetic Fixture")),
            author_email="request@fixture.local",
            timestamp=timestamp,
        )
        ok, _ = self.coord_repo.create_ref_absent(rref, commit_oid)
        if not ok:
            # Concurrent writer created same request_id — verify payload match
            race_oid = self.coord_repo.resolve_ref(rref)
            if race_oid is not None:
                old = self.coord_repo.read_json_from_commit(race_oid, "request_record.json")
                if old.get("payload_digest") == req_record.get("payload_digest"):
                    return True, race_oid, "REUSED_IDENTICAL_REQUEST"
            return False, commit_oid, "REFUSE_REQUEST_ID_REUSE"
        return True, commit_oid, "RETAINED_NEW_REQUEST"

    def submit_publication_request(
        self,
        *,
        request_id: str,
        task_id: str,
        attempt_id: str,
        expected_control_oid: str,
        principal_binding: Mapping[str, Any],
        evidence_oids: Sequence[str],
        label: Optional[str] = None,
        timestamp: Optional[str] = None,
        pre_cas_hook: Optional[Callable[[str, str], None]] = None,
        simulate_lock_io_error: bool = False,
        simulate_lost_ack_after_cas: bool = False,
        allow_attach_receipt: bool = True,
    ) -> Tuple[str, Dict[str, Any]]:
        """Execute §7.2 8-step single-envelope CAS admission algorithm."""
        ts = timestamp or utc_now_iso()
        attempt_oid, attempt = self.read_attempt(task_id, attempt_id)
        candidate_world = attempt["world_manifest"]
        candidate_world_sha = attempt["world_manifest_sha256"]

        req_rec = build_request_record(
            request_id=request_id,
            operation="publication.request",
            principal_binding=principal_binding,
            task_id=task_id,
            attempt_id=attempt_id,
            attempt_oid=attempt_oid,
            candidate_world_sha256=candidate_world_sha,
            expected_control_oid=expected_control_oid,
            evidence_oids=evidence_oids,
            requested_at=ts,
        )

        # Step 1: Retain RequestRecord BEFORE adjudication; refuse ID reuse with differing payload
        req_ok, _req_oid, req_status = self._retain_request_record(req_rec, ts)
        current_state = self.read_current_control()

        def _finish(
            *,
            verdict: str,
            reason_code: str,
            detail: str,
            courts: Sequence[Mapping[str, Any]],
            resulting_oid: Optional[str],
            present_oid: str,
            policy_rev: str,
        ) -> Tuple[str, Dict[str, Any]]:
            rid = f"pub-{request_id}-{sha256_canonical({'v': verdict, 'r': reason_code, 'obs': present_oid, 'res': resulting_oid})[:10]}"
            pub_rec = build_publication_receipt(
                receipt_id=rid,
                task_id=task_id,
                attempt_id=attempt_id,
                attempt_oid=attempt_oid,
                request_id=request_id,
                request_digest=req_rec["payload_digest"],
                principal_binding=principal_binding,
                expected_control_oid=expected_control_oid,
                observed_control_oid=present_oid,
                proposed_world_sha256=candidate_world_sha,
                policy_revision=policy_rev,
                court_results=courts,
                verdict=verdict,
                reason_code=reason_code,
                detail=detail,
                resulting_control_oid=resulting_oid,
                present_control_oid=present_oid,
                assessment_basis=self.assessment_basis,
                adjudicated_at=ts,
            )
            ev_oid = ""
            if allow_attach_receipt:
                ev_oid = self.attach_evidence(
                    run_id=rid,
                    receipt=pub_rec,
                    task_id=task_id,
                    attempt_id=attempt_id,
                    timestamp=ts,
                )
            return ev_oid, pub_rec

        if not req_ok:
            return _finish(
                verdict="REFUSE",
                reason_code="REFUSE_REQUEST_ID_REUSE",
                detail=f"Request ID {request_id!r} already retained with a different payload or principal binding",
                courts=[],
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=current_state.authority_snapshot["policy_revision"],
            )

        # Step 1b: For same request_id + digest, recover prior acceptance from control history BEFORE stale check!
        prior = self.find_prior_acceptance(request_id, req_rec["payload_digest"])
        if prior is not None:
            acc_oid, acc_env, pres_oid = prior
            return _finish(
                verdict="ADMIT",
                reason_code="ADMIT_PRIOR_ACCEPTANCE_RECOVERED",
                detail=(
                    f"Recovered prior acceptance of request {request_id!r} at control {acc_env['label']} ({acc_oid[:12]}); "
                    f"present control is {pres_oid[:12]}"
                ),
                courts=[],
                resulting_oid=acc_oid,
                present_oid=pres_oid,
                policy_rev=str(acc_env["authority_policy_revision"]),
            )

        # Step 2: Compare current control with expected_control_oid
        if current_state.control_oid != expected_control_oid:
            prior_again = self.find_prior_acceptance(request_id, req_rec["payload_digest"])
            if prior_again is not None:
                acc_oid, acc_env, pres_oid = prior_again
                return _finish(
                    verdict="ADMIT",
                    reason_code="ADMIT_PRIOR_ACCEPTANCE_RECOVERED",
                    detail=f"Recovered concurrent acceptance at {acc_env['label']} ({acc_oid[:12]})",
                    courts=[],
                    resulting_oid=acc_oid,
                    present_oid=pres_oid,
                    policy_rev=str(acc_env["authority_policy_revision"]),
                )
            # Determine which axes differed (source vs authority policy)
            axes: List[str] = []
            try:
                exp_state = self.read_control_by_oid(expected_control_oid)
                if exp_state.envelope["world_manifest_sha256"] != current_state.envelope["world_manifest_sha256"]:
                    axes.append("source_world")
                if exp_state.envelope["authority_snapshot_sha256"] != current_state.envelope["authority_snapshot_sha256"]:
                    axes.append("authority_policy")
            except Exception:
                axes.append("unknown_expected_control")
            return _finish(
                verdict="REFUSE",
                reason_code="REFUSE_STALE_CONTROL_CUT",
                detail=(
                    f"Expected control {expected_control_oid[:12]} != current {current_state.envelope['label']} "
                    f"({current_state.control_oid[:12]}); differing axes: {', '.join(axes) or 'control_sequence'}"
                ),
                courts=[],
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=current_state.authority_snapshot["policy_revision"],
            )

        # Step 3 & 5: Resolve authority snapshot & obligation population from pinned expected control
        authority = current_state.authority_snapshot
        obligations = current_state.obligation_manifest
        court_results: List[Dict[str, Any]] = []

        # Determine which repositories changed relative to current control's WorldManifest
        cur_repos = {r["repo_id"]: r["commit_oid"] for r in current_state.envelope["world_manifest"]["repositories"]}
        cand_repos = {r["repo_id"]: r["commit_oid"] for r in candidate_world["repositories"]}
        changed_repo_ids = sorted(rid for rid, cid in cand_repos.items() if cur_repos.get(rid) != cid)

        auth_ok, auth_code, auth_detail = check_principal_authorization(
            authority,
            principal_binding=principal_binding,
            operation="publication.request",
            changed_repo_ids=changed_repo_ids,
        )
        if not auth_ok:
            return _finish(
                verdict="REFUSE",
                reason_code=auth_code,
                detail=auth_detail,
                courts=court_results,
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=authority["policy_revision"],
            )

        # Step 4a (C01 ObligationPopulationCourt): candidate obligation_population_id must match adopted policy
        adopted_ob_id = authority["obligation_population_id"]
        if (
            attempt["obligation_population_id"] != adopted_ob_id
            or candidate_world["obligations_id"] != adopted_ob_id
        ):
            court_results.append({
                "court_id": "C01",
                "name": "ObligationPopulationCourt",
                "verdict": "REFUSE",
                "reason_code": "REFUSE_OBLIGATION_POPULATION_MISMATCH",
                "detail": f"Candidate obligations {attempt['obligation_population_id']!r} != adopted {adopted_ob_id!r}",
            })
            return _finish(
                verdict="REFUSE",
                reason_code="REFUSE_OBLIGATION_POPULATION_MISMATCH",
                detail="Candidate does not carry the adopted governing obligation population",
                courts=court_results,
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=authority["policy_revision"],
            )
        court_results.append({
            "court_id": "C01",
            "name": "ObligationPopulationCourt",
            "verdict": "ADMIT",
            "reason_code": "ADMIT_POLICY_POPULATION_MATCH",
            "detail": f"Candidate adopts {adopted_ob_id}",
        })

        # Step 4b: Verify retained source closure & availability in every named source repo
        for repo_spec in candidate_world["repositories"]:
            rid = str(repo_spec["repo_id"])
            repo = self.source_repos.get(rid)
            if repo is None or not repo.cat_file_exists(str(repo_spec["commit_oid"])):
                return _finish(
                    verdict="UNRESOLVED",
                    reason_code="UNRESOLVED_SOURCE_UNAVAILABLE",
                    detail=f"Required source commit {repo_spec['commit_oid']} unavailable in {rid}",
                    courts=court_results,
                    resulting_oid=None,
                    present_oid=current_state.control_oid,
                    policy_rev=authority["policy_revision"],
                )
            if repo.read_commit_tree(str(repo_spec["commit_oid"])) != str(repo_spec["tree_oid"]):
                return _finish(
                    verdict="REFUSE",
                    reason_code="REFUSE_TREE_OID_MISMATCH",
                    detail=f"Source tree mismatch for {rid}",
                    courts=court_results,
                    resulting_oid=None,
                    present_oid=current_state.control_oid,
                    policy_rev=authority["policy_revision"],
                )

        # Step 4c (C11 DeclaredRangeCourt): evaluate exact finite range against current candidate contracts
        carrier_contract, consumer_reqs = self.read_source_contracts(candidate_world)
        c11 = evaluate_declared_range_court(
            carrier_contract=carrier_contract,
            consumer_requirements=consumer_reqs,
            obligation_manifest=obligations,
        )
        court_results.append(c11)
        if c11["verdict"] != "ADMIT":
            return _finish(
                verdict=c11["verdict"],
                reason_code=c11["reason_code"],
                detail=c11["detail"],
                courts=court_results,
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=authority["policy_revision"],
            )

        # Step 4d (C10 EvidenceBindingCourt & C12 RoundTripBehaviorCourt): verify pinned execution evidence!
        oracle_oid, _oracle_bytes, oracle_meta = self.read_external_oracle()
        expected_min = validate_decimal_int(consumer_reqs["required_min"], "required_min")
        expected_max = validate_decimal_int(consumer_reqs["required_max"], "required_max")
        expected_n = expected_max - expected_min + 1

        admissible_exec_receipt: Optional[Dict[str, Any]] = None
        binding_failure_detail = "No admissible execution receipt supplied"
        binding_failure_code = "REFUSE_MISSING_ADMISSIBLE_EVIDENCE"

        for e_oid in evidence_oids:
            if not self.coord_repo.cat_file_exists(e_oid):
                binding_failure_code = "UNRESOLVED_EVIDENCE_MISSING"
                binding_failure_detail = f"Evidence object {e_oid} unavailable"
                continue
            ev = self.coord_repo.read_json_from_commit(e_oid, "receipt.json")
            if ev.get("schema") != "execution-receipt.v1":
                continue
            if ev.get("world_manifest_sha256") != candidate_world_sha:
                binding_failure_code = "REFUSE_EVIDENCE_WORLD_MISMATCH"
                binding_failure_detail = (
                    f"Receipt {ev.get('run_id')} bound to world {str(ev.get('world_manifest_sha256'))[:12]} "
                    f"!= candidate {candidate_world_sha[:12]}"
                )
                continue
            if ev.get("external_court_identity", {}).get("oracle_sha256") != oracle_meta["oracle_sha256"]:
                binding_failure_code = "REFUSE_EVIDENCE_ORACLE_MISMATCH"
                binding_failure_detail = "Receipt external oracle SHA-256 does not match pinned court harness"
                continue
            if set(PUBLICATION_REQUIRED_COURTS) - set(ev.get("selected_obligations") or ()):
                binding_failure_code = "REFUSE_EVIDENCE_OBLIGATION_OMITTED"
                binding_failure_detail = "Execution receipt omitted required publication obligations"
                continue
            if ev.get("semantic_result") != "ADMIT":
                binding_failure_code = "REFUSE_BEHAVIOR_COURT_FAILED"
                binding_failure_detail = f"Execution receipt {ev.get('run_id')} recorded {ev.get('semantic_result')}"
                continue
            pop = ev.get("executed_population") or {}
            if (
                str(pop.get("expected_n")) != str(expected_n)
                or str(pop.get("checked_codec")) != str(expected_n)
                or str(pop.get("checked_consumer")) != str(expected_n)
            ):
                binding_failure_code = "REFUSE_INCOMPLETE_POPULATION_COVERAGE"
                binding_failure_detail = (
                    f"Receipt checked codec={pop.get('checked_codec')} consumer={pop.get('checked_consumer')} "
                    f"!= expected_n={expected_n}"
                )
                continue
            if ev.get("source_inventory_before") != ev.get("source_inventory_after"):
                binding_failure_code = "REFUSE_SOURCE_MUTATED_DURING_EXECUTION"
                binding_failure_detail = "Materialized source inventory changed during execution"
                continue
            admissible_exec_receipt = ev
            break

        if admissible_exec_receipt is None:
            verdict = "UNRESOLVED" if binding_failure_code.startswith("UNRESOLVED") else "REFUSE"
            court_results.append({
                "court_id": "C10",
                "name": "EvidenceBindingCourt",
                "verdict": verdict,
                "reason_code": binding_failure_code,
                "detail": binding_failure_detail,
            })
            return _finish(
                verdict=verdict,
                reason_code=binding_failure_code,
                detail=binding_failure_detail,
                courts=court_results,
                resulting_oid=None,
                present_oid=current_state.control_oid,
                policy_rev=authority["policy_revision"],
            )

        court_results.append({
            "court_id": "C10",
            "name": "EvidenceBindingCourt",
            "verdict": "ADMIT",
            "reason_code": "ADMIT_EVIDENCE_BOUND",
            "detail": f"Receipt {admissible_exec_receipt['run_id']} matches exact world, recipe, oracle {oracle_oid[:12]}, and obligations",
        })
        court_results.append({
            "court_id": "C12",
            "name": "RoundTripBehaviorCourt",
            "verdict": "ADMIT",
            "reason_code": "ADMIT_EXHAUSTIVE_ROUNDTRIP",
            "detail": f"External Rust oracle verified all {expected_n} codec + {expected_n} consumer inputs ({expected_min}..={expected_max})",
        })

        # Step 6: Build immutable proposed ControlEnvelope whose parent IS expected_control_oid
        next_seq = int(current_state.envelope["sequence"]) + 1
        env_label = label or f"K{next_seq}"
        proposed_envelope = build_control_envelope(
            sequence=next_seq,
            label=env_label,
            world_manifest=candidate_world,
            authority_snapshot=authority,
            authority_snapshot_oid=str(current_state.envelope["authority_snapshot_oid"]),
            obligation_population_id=adopted_ob_id,
            admission_evidence_oids=list(evidence_oids),
            accepted_request_id=request_id,
            accepted_request_digest=req_rec["payload_digest"],
            accepted_attempt_id=attempt_id,
            accepted_attempt_oid=attempt_oid,
            transition_kind="source_publication",
            predecessor_control_oid=expected_control_oid,
            admitted_at=ts,
        )
        proposed_oid, _ = self.coord_repo.commit_files(
            {"control_envelope.json": (canonical_json_bytes(proposed_envelope), "100644")},
            message=f"Publish {env_label}: {task_id}/{attempt_id} (req {request_id})",
            parents=[expected_control_oid],
            author_name=str(principal_binding.get("display_name", "Synthetic Fixture")),
            author_email="publication@fixture.local",
            timestamp=ts,
        )

        # Optional deterministic hook for C05 race barrier or C15 pre-CAS interruption
        if pre_cas_hook is not None:
            pre_cas_hook(proposed_oid, expected_control_oid)

        # Step 7: Single compare-and-swap update on refs/crown/current
        if simulate_lock_io_error:
            cas_ok, cas_err = False, "fatal: Unable to create refs/crown/current.lock: Resource temporarily unavailable"
        else:
            cas_ok, cas_err = self.coord_repo.cas_update_ref(CURRENT_CONTROL_REF, proposed_oid, expected_control_oid)

        if cas_ok:
            if simulate_lost_ack_after_cas:
                raise ConnectionResetError(
                    f"SIMULATED_LOST_ACK_AFTER_CAS: published {proposed_oid} before response delivered"
                )
            return _finish(
                verdict="ADMIT",
                reason_code="ADMIT_PUBLISHED",
                detail=f"Published {env_label} ({proposed_oid[:12]}) from expected {expected_control_oid[:12]}",
                courts=court_results,
                resulting_oid=proposed_oid,
                present_oid=proposed_oid,
                policy_rev=authority["policy_revision"],
            )

        # Step 8: CAS failed — FIRST check retained acceptance history for this exact request_id + digest
        prior_after_cas = self.find_prior_acceptance(request_id, req_rec["payload_digest"])
        if prior_after_cas is not None:
            acc_oid, acc_env, pres_oid = prior_after_cas
            return _finish(
                verdict="ADMIT",
                reason_code="ADMIT_PRIOR_ACCEPTANCE_RECOVERED",
                detail=f"Recovered acceptance {acc_env['label']} ({acc_oid[:12]}) after CAS race",
                courts=court_results,
                resulting_oid=acc_oid,
                present_oid=pres_oid,
                policy_rev=str(acc_env["authority_policy_revision"]),
            )

        # Otherwise reread current control: changed -> REFUSE_STALE_CONTROL_CUT; unchanged -> operational UNRESOLVED
        reread = self.read_current_control()
        if reread.control_oid != expected_control_oid:
            return _finish(
                verdict="REFUSE",
                reason_code="REFUSE_STALE_CONTROL_CUT",
                detail=(
                    f"CAS lost to concurrent publication {reread.envelope['label']} ({reread.control_oid[:12]}); "
                    f"proposal {attempt_id} remains retained"
                ),
                courts=court_results,
                resulting_oid=None,
                present_oid=reread.control_oid,
                policy_rev=reread.authority_snapshot["policy_revision"],
            )

        return _finish(
            verdict="UNRESOLVED",
            reason_code="UNRESOLVED_STORE_LOCK_OR_IO",
            detail=f"Control unchanged at {reread.control_oid[:12]} after lock/I/O error ({cas_err}); safe to retry same expected OID",
            courts=court_results,
            resulting_oid=None,
            present_oid=reread.control_oid,
            policy_rev=reread.authority_snapshot["policy_revision"],
        )

    def update_authority_policy(
        self,
        *,
        request_id: str,
        expected_control_oid: str,
        operator_principal: Mapping[str, Any],
        new_policy_revision: str,
        revoked_principals: Sequence[str] = (),
        revoked_permissions: Optional[Mapping[str, Sequence[str]]] = None,
        extra_grants: Optional[Mapping[str, Sequence[str]]] = None,
        label: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> PinnedControlState:
        """Policy-only control transition (§7.3): advances refs/crown/current even with identical source commits."""
        ts = timestamp or utc_now_iso()
        cur = self.read_current_control()
        if cur.control_oid != expected_control_oid:
            raise RecordValidationError("REFUSE_STALE_CONTROL_CUT", "Expected control changed before policy update")
        ok_auth, code, detail = check_principal_authorization(
            cur.authority_snapshot,
            principal_binding=operator_principal,
            operation="policy.update",
        )
        if not ok_auth:
            raise RecordValidationError(code, detail)

        new_snapshot, new_obligations = build_authority_snapshot(
            policy_revision=new_policy_revision,
            revoked_principals=revoked_principals,
            revoked_permissions=revoked_permissions,
            extra_grants=extra_grants,
            adopted_at=ts,
        )
        new_auth_oid = self.store_authority_snapshot(
            new_snapshot,
            new_obligations,
            parent_oids=[str(cur.envelope["authority_snapshot_oid"])],
        )
        next_seq = int(cur.envelope["sequence"]) + 1
        env_label = label or f"K{next_seq}"
        # Keep the EXACT same source WorldManifest commits while updating authority_snapshot!
        world_copy = dict(cur.envelope["world_manifest"])
        world_copy["obligations_id"] = new_snapshot["obligation_population_id"]
        new_env = build_control_envelope(
            sequence=next_seq,
            label=env_label,
            world_manifest=world_copy,
            authority_snapshot=new_snapshot,
            authority_snapshot_oid=new_auth_oid,
            obligation_population_id=new_snapshot["obligation_population_id"],
            admission_evidence_oids=cur.envelope["admission_evidence_oids"],
            accepted_request_id=request_id,
            accepted_request_digest=sha256_canonical({"policy_update": new_policy_revision, "revoked": list(revoked_principals)}),
            accepted_attempt_id=cur.envelope["accepted_attempt_id"],
            accepted_attempt_oid=cur.envelope["accepted_attempt_oid"],
            transition_kind="policy_update",
            predecessor_control_oid=expected_control_oid,
            admitted_at=ts,
        )
        new_oid, _ = self.coord_repo.commit_files(
            {"control_envelope.json": (canonical_json_bytes(new_env), "100644")},
            message=f"Policy transition {env_label}: {new_policy_revision} (source commits unchanged)",
            parents=[expected_control_oid],
            author_name=str(operator_principal.get("display_name", "Fixture Operator")),
            author_email="operator@fixture.local",
            timestamp=ts,
        )
        cas_ok, cas_err = self.coord_repo.cas_update_ref(CURRENT_CONTROL_REF, new_oid, expected_control_oid)
        if not cas_ok:
            raise RecordValidationError("REFUSE_STALE_CONTROL_CUT", f"Policy CAS failed: {cas_err}")
        return PinnedControlState(
            control_oid=new_oid,
            envelope=new_env,
            authority_snapshot=new_snapshot,
            obligation_manifest=new_obligations,
        )

    def attempt_historical_control_reset(self, target_historical_oid: str) -> Dict[str, Any]:
        """§7.3: Forbid moving refs/crown/current backward to a historical ControlEnvelope (prevents A->B->A reset)."""
        cur = self.read_current_control()
        ancestors = set(self.coord_repo.walk_first_parent_chain(cur.control_oid))
        if target_historical_oid in ancestors:
            return {
                "verdict": "REFUSE",
                "reason_code": "REFUSE_HISTORICAL_CONTROL_RESET",
                "detail": (
                    f"Resetting {CURRENT_CONTROL_REF} backward to historical control {target_historical_oid[:12]} "
                    f"from {cur.envelope['label']} ({cur.control_oid[:12]}) is forbidden; restoring prior source bytes "
                    "must publish a new higher-sequence ControlEnvelope under current authority."
                ),
                "current_control_oid": cur.control_oid,
            }
        return {
            "verdict": "REFUSE",
            "reason_code": "REFUSE_UNADMITTED_CONTROL_TARGET",
            "detail": f"Direct pointer overwrite to {target_historical_oid[:12]} is disallowed; use publication.request.",
            "current_control_oid": cur.control_oid,
        }
