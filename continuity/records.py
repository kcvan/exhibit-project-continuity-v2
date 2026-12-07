"""Canonical JSON serialization, strict identity validators, and immutable durable record constructors.

Rules enforced here (§5.2 of Kite's build brief):
- UTF-8 deterministic key ordering, compact explicit separators (',', ':'), no NaN/Inf.
- Duplicate keys rejected on parse; no implicit Unicode normalization.
- Declared integer bounds and unbounded counters stored as canonical decimal strings.
- Full Git object IDs paired with explicit object_format ('sha256' = 64 hex, 'sha1' = 40 hex).
- Bounded ref segments validated before any Git plumbing invocation.
- No hash cycles: records never embed their own enclosing commit/archive digest.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

CANONICAL_SERIALIZATION_ID = "continuity-canonical-json.v1"

REF_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
OID_PATTERNS = {
    "sha256": re.compile(r"^[0-9a-f]{64}$"),
    "sha1": re.compile(r"^[0-9a-f]{40}$"),
}
DECIMAL_INT_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)$")
ALLOWED_FILE_MODES = frozenset({"100644", "100755"})


class RecordValidationError(ValueError):
    """Raised when a durable record or identifier violates schema or canonicality."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _check_canonical_value(val: Any, path: str = "$") -> None:
    if val is None or type(val) is bool or type(val) is str or type(val) is int:
        return
    if type(val) is float:
        raise RecordValidationError(
            "REFUSE_NON_CANONICAL_FLOAT",
            f"Floating-point values disallowed in canonical records at {path}; use canonical decimal string or int",
        )
    if type(val) is list:
        for idx, item in enumerate(val):
            _check_canonical_value(item, f"{path}[{idx}]")
        return
    if type(val) is dict:
        for k, v in val.items():
            if type(k) is not str:
                raise RecordValidationError("REFUSE_NON_STRING_KEY", f"Non-string JSON key at {path}: {k!r}")
            _check_canonical_value(v, f"{path}.{k}")
        return
    raise RecordValidationError(
        "REFUSE_UNSUPPORTED_JSON_TYPE",
        f"Unsupported type {type(val).__name__} at {path}",
    )


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize obj into exact canonical UTF-8 JSON bytes."""
    _check_canonical_value(obj)
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_json_text(obj: Any) -> str:
    return canonical_json_bytes(obj).decode("utf-8")


def _reject_duplicate_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    seen = set()
    out: Dict[str, Any] = {}
    for k, v in pairs:
        if k in seen:
            raise RecordValidationError("REFUSE_DUPLICATE_JSON_KEY", f"Duplicate JSON key: {k!r}")
        seen.add(k)
        out[k] = v
    return out


def parse_canonical_json_bytes(raw: bytes, *, require_exact_canonical: bool = True) -> Any:
    """Parse UTF-8 JSON rejecting duplicate keys, NaN/Inf, floats, and optional non-canonical formatting."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RecordValidationError("REFUSE_INVALID_UTF8", str(exc)) from exc
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=lambda c: (_ for _ in ()).throw(
                RecordValidationError("REFUSE_NON_FINITE_NUMBER", f"Disallowed JSON constant: {c}")
            ),
        )
    except RecordValidationError:
        raise
    except json.JSONDecodeError as exc:
        raise RecordValidationError("REFUSE_INVALID_JSON", str(exc)) from exc

    re_encoded = canonical_json_bytes(parsed)
    if require_exact_canonical and re_encoded != raw:
        raise RecordValidationError(
            "REFUSE_NON_CANONICAL_BYTES",
            "Received JSON bytes do not match declared canonical serialization",
        )
    return parsed


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_canonical(obj: Any) -> str:
    return sha256_bytes(canonical_json_bytes(obj))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def validate_ref_segment(seg: str, label: str = "segment") -> str:
    if type(seg) is not str or not REF_SEGMENT_RE.match(seg) or ".." in seg or seg.endswith(".lock"):
        raise RecordValidationError(
            "REFUSE_INVALID_REF_SEGMENT",
            f"Invalid bounded ref {label}: {seg!r}",
        )
    return seg


def validate_oid(oid: Any, object_format: str = "sha256", label: str = "oid") -> str:
    if object_format not in OID_PATTERNS:
        raise RecordValidationError("REFUSE_UNKNOWN_OBJECT_FORMAT", f"Unsupported object_format: {object_format!r}")
    if type(oid) is not str or not OID_PATTERNS[object_format].match(oid):
        raise RecordValidationError(
            "REFUSE_INVALID_OID",
            f"Invalid {object_format} {label}: {oid!r}",
        )
    return oid


def validate_decimal_int(val: Any, label: str = "value") -> int:
    if type(val) is not str or not DECIMAL_INT_RE.match(val):
        raise RecordValidationError(
            "REFUSE_INVALID_DECIMAL_INT",
            f"{label} must be a canonical decimal integer string, got {val!r}",
        )
    return int(val)


def zero_oid(object_format: str = "sha256") -> str:
    if object_format == "sha256":
        return "0" * 64
    if object_format == "sha1":
        return "0" * 40
    raise RecordValidationError("REFUSE_UNKNOWN_OBJECT_FORMAT", f"Unsupported object_format: {object_format!r}")


def build_world_manifest(
    *,
    repositories: Sequence[Mapping[str, Any]],
    obligations_id: str,
    recipe_id: str,
    toolchain_id: str,
    contracts: Mapping[str, Any],
    required_inputs: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    norm_repos: List[Dict[str, Any]] = []
    seen_ids = set()
    for r in sorted(repositories, key=lambda x: str(x["repo_id"])):
        rid = validate_ref_segment(str(r["repo_id"]), "repo_id")
        if rid in seen_ids:
            raise RecordValidationError("REFUSE_DUPLICATE_REPO_ID", f"Duplicate repo_id in WorldManifest: {rid}")
        seen_ids.add(rid)
        fmt = str(r.get("object_format", "sha256"))
        norm_repos.append({
            "repo_id": rid,
            "object_format": fmt,
            "commit_oid": validate_oid(r["commit_oid"], fmt, f"{rid}.commit_oid"),
            "tree_oid": validate_oid(r["tree_oid"], fmt, f"{rid}.tree_oid"),
        })
    return {
        "schema": "task-world.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "repositories": norm_repos,
        "obligations_id": str(obligations_id),
        "recipe_id": str(recipe_id),
        "toolchain_id": str(toolchain_id),
        "contracts": dict(contracts),
        "required_inputs": [dict(item) for item in required_inputs],
    }


def build_attempt_record(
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
    created_at: str,
    object_format: str = "sha256",
) -> Dict[str, Any]:
    validate_ref_segment(task_id, "task_id")
    validate_ref_segment(attempt_id, "attempt_id")
    validate_oid(expected_control_oid, object_format, "expected_control_oid")
    return {
        "schema": "attempt-record.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "title": str(title),
        "attribution": dict(attribution),
        "predecessor_attempt_ids": [validate_ref_segment(pid, "predecessor_attempt_id") for pid in predecessor_attempt_ids],
        "predecessor_relationship": str(predecessor_relationship),
        "expected_control_oid": expected_control_oid,
        "expected_control_object_format": object_format,
        "world_manifest": dict(world_manifest),
        "world_manifest_sha256": sha256_canonical(world_manifest),
        "intent": str(intent),
        "behavior_to_preserve": str(behavior_to_preserve),
        "change_description": str(change_description),
        "obligation_population_id": str(obligation_population_id),
        "recipe_locator": dict(recipe_locator),
        "toolchain_locator": dict(toolchain_locator),
        "open_questions": [str(q) for q in open_questions],
        "created_at": str(created_at),
    }


def build_task_record(
    *,
    task_id: str,
    record_version: str,
    title: str,
    human_intent: str,
    originating_attribution: Mapping[str, Any],
    behavior_to_preserve: str,
    obligation_population_id: str,
    open_questions: Sequence[str],
    attempts: Sequence[Mapping[str, Any]],
    evidence_index: Sequence[Mapping[str, Any]],
    updated_at: str,
) -> Dict[str, Any]:
    validate_ref_segment(task_id, "task_id")
    validate_ref_segment(record_version, "record_version")
    return {
        "schema": "task-record.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "task_id": task_id,
        "record_version": record_version,
        "title": str(title),
        "human_intent": str(human_intent),
        "originating_attribution": dict(originating_attribution),
        "behavior_to_preserve": str(behavior_to_preserve),
        "obligation_population_id": str(obligation_population_id),
        "open_questions": [str(q) for q in open_questions],
        "attempts": [dict(a) for a in attempts],
        "evidence_index": [dict(e) for e in evidence_index],
        "updated_at": str(updated_at),
    }


def build_request_record(
    *,
    request_id: str,
    operation: str,
    principal_binding: Mapping[str, Any],
    task_id: str,
    attempt_id: str,
    attempt_oid: str,
    candidate_world_sha256: str,
    expected_control_oid: str,
    evidence_oids: Sequence[str],
    requested_at: str,
    object_format: str = "sha256",
) -> Dict[str, Any]:
    validate_ref_segment(request_id, "request_id")
    validate_ref_segment(task_id, "task_id")
    validate_ref_segment(attempt_id, "attempt_id")
    validate_oid(attempt_oid, object_format, "attempt_oid")
    validate_oid(expected_control_oid, object_format, "expected_control_oid")
    canonical_payload = {
        "operation": str(operation),
        "principal_id": str(principal_binding["principal_id"]),
        "principal_model": str(principal_binding["model"]),
        "task_id": task_id,
        "attempt_id": attempt_id,
        "attempt_oid": attempt_oid,
        "candidate_world_sha256": str(candidate_world_sha256),
        "expected_control_oid": expected_control_oid,
        "evidence_oids": [validate_oid(e, object_format, "evidence_oid") for e in evidence_oids],
    }
    return {
        "schema": "request-record.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "request_id": request_id,
        "payload": canonical_payload,
        "payload_digest": sha256_canonical(canonical_payload),
        "principal_binding": dict(principal_binding),
        "requested_at": str(requested_at),
    }


def build_control_envelope(
    *,
    sequence: int,
    label: str,
    world_manifest: Mapping[str, Any],
    authority_snapshot: Mapping[str, Any],
    authority_snapshot_oid: str,
    obligation_population_id: str,
    admission_evidence_oids: Sequence[str],
    accepted_request_id: str,
    accepted_request_digest: str,
    accepted_attempt_id: Optional[str],
    accepted_attempt_oid: Optional[str],
    transition_kind: str,
    predecessor_control_oid: Optional[str],
    admitted_at: str,
    object_format: str = "sha256",
) -> Dict[str, Any]:
    if type(sequence) is not int or sequence < 0:
        raise RecordValidationError("REFUSE_INVALID_SEQUENCE", f"sequence must be non-negative int, got {sequence!r}")
    if predecessor_control_oid is not None:
        validate_oid(predecessor_control_oid, object_format, "predecessor_control_oid")
    validate_oid(authority_snapshot_oid, object_format, "authority_snapshot_oid")
    return {
        "schema": "control-envelope.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "sequence": str(sequence),
        "label": str(label),
        "transition_kind": str(transition_kind),
        "world_manifest": dict(world_manifest),
        "world_manifest_sha256": sha256_canonical(world_manifest),
        "authority_policy_id": str(authority_snapshot["policy_id"]),
        "authority_policy_revision": str(authority_snapshot["policy_revision"]),
        "authority_snapshot_oid": authority_snapshot_oid,
        "authority_snapshot_sha256": sha256_canonical(authority_snapshot),
        "obligation_population_id": str(obligation_population_id),
        "admission_evidence_oids": [validate_oid(e, object_format, "evidence_oid") for e in admission_evidence_oids],
        "accepted_request_id": str(accepted_request_id),
        "accepted_request_digest": str(accepted_request_digest),
        "accepted_attempt_id": accepted_attempt_id,
        "accepted_attempt_oid": accepted_attempt_oid,
        "predecessor_control_oid": predecessor_control_oid,
        "admitted_at": str(admitted_at),
    }


def build_execution_receipt(
    *,
    run_id: str,
    attempt_oid: Optional[str],
    attempt_id: str,
    task_id: str,
    world_manifest_sha256: str,
    selected_obligations: Sequence[str],
    recipe_identity: Mapping[str, Any],
    external_court_identity: Mapping[str, Any],
    toolchain_inventory: Mapping[str, Any],
    environment_grade: str,
    confinement_profile: Mapping[str, Any],
    slot_substitutions: Mapping[str, str],
    actual_invocations: Sequence[Mapping[str, Any]],
    observed_outputs: Mapping[str, Any],
    observed_effects: Mapping[str, Any],
    semantic_result: str,
    executed_population: Mapping[str, Any],
    result_scope: str,
    runner_provenance: Mapping[str, Any],
    source_inventory_before: Mapping[str, Any],
    source_inventory_after: Mapping[str, Any],
    replay_of_receipt_oid: Optional[str],
    started_at: str,
    finished_at: str,
    exit_status: int,
) -> Dict[str, Any]:
    validate_ref_segment(run_id, "run_id")
    return {
        "schema": "execution-receipt.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "run_id": run_id,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "attempt_oid": attempt_oid,
        "world_manifest_sha256": str(world_manifest_sha256),
        "selected_obligations": [str(o) for o in selected_obligations],
        "recipe_identity": dict(recipe_identity),
        "external_court_identity": dict(external_court_identity),
        "toolchain_inventory": dict(toolchain_inventory),
        "environment_grade": str(environment_grade),
        "confinement_profile": dict(confinement_profile),
        "slot_substitutions": dict(slot_substitutions),
        "actual_invocations": [dict(inv) for inv in actual_invocations],
        "observed_outputs": dict(observed_outputs),
        "observed_effects": dict(observed_effects),
        "semantic_result": str(semantic_result),
        "executed_population": dict(executed_population),
        "result_scope": str(result_scope),
        "runner_provenance": dict(runner_provenance),
        "source_inventory_before": dict(source_inventory_before),
        "source_inventory_after": dict(source_inventory_after),
        "replay_of_receipt_oid": replay_of_receipt_oid,
        "started_at": str(started_at),
        "finished_at": str(finished_at),
        "exit_status": str(exit_status),
    }


def build_publication_receipt(
    *,
    receipt_id: str,
    task_id: str,
    attempt_id: str,
    attempt_oid: str,
    request_id: str,
    request_digest: str,
    principal_binding: Mapping[str, Any],
    expected_control_oid: str,
    observed_control_oid: str,
    proposed_world_sha256: str,
    policy_revision: str,
    court_results: Sequence[Mapping[str, Any]],
    verdict: str,
    reason_code: str,
    detail: str,
    resulting_control_oid: Optional[str],
    present_control_oid: Optional[str],
    assessment_basis: str,
    adjudicated_at: str,
) -> Dict[str, Any]:
    validate_ref_segment(receipt_id, "receipt_id")
    return {
        "schema": "publication-receipt.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "receipt_id": receipt_id,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "attempt_oid": attempt_oid,
        "request_id": request_id,
        "request_digest": request_digest,
        "principal_binding": dict(principal_binding),
        "expected_control_oid": expected_control_oid,
        "observed_control_oid": observed_control_oid,
        "proposed_world_sha256": proposed_world_sha256,
        "policy_revision": policy_revision,
        "court_results": [dict(c) for c in court_results],
        "verdict": str(verdict),
        "reason_code": str(reason_code),
        "detail": str(detail),
        "resulting_control_oid": resulting_control_oid,
        "present_control_oid": present_control_oid,
        "assessment_basis": str(assessment_basis),
        "adjudicated_at": str(adjudicated_at),
    }
