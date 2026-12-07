"""Fixture authority policy, ObligationPopulationManifest, and synthetic fixture principal boundary.

Key invariants (§4 & §11 of Kite's build brief):
- Synthetic fixture principals (fixture:aster, fixture:wick, fixture:pocket, fixture:reader, fixture:operator)
  are explicitly tagged synthetic_fixture=True and test the policy RELATION; production transport authentication
  remains visibly UNRESOLVED.
- Required permission is derived strictly from the pinned AuthoritySnapshot by operation name (never client-declared).
- Reading, replaying, deriving, and publishing are strictly separate permissions.
- Each principal carries scoped allowed_repo_changes so a carrier-only proposal cannot alter consumer requirements.
- ObligationPopulationManifest is adopted by the governing fixture policy, never authored by candidates.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from .records import CANONICAL_SERIALIZATION_ID, sha256_canonical

OPERATION_REQUIRED_PERMISSION: Dict[str, str] = {
    "proposal.read": "PERM_READ_PROPOSAL",
    "execution.replay": "PERM_EXECUTE_REPLAY",
    "proposal.derive": "PERM_DERIVE_SUCCESSOR",
    "publication.request": "PERM_PUBLISH_CONTROL",
    "policy.update": "PERM_UPDATE_POLICY",
}

ALL_COURT_SPECS: Tuple[Dict[str, str], ...] = (
    {"court_id": "C01", "name": "ObligationPopulationCourt", "version": "1.0", "scope": "policy-adoption"},
    {"court_id": "C02", "name": "ObjectAlternativeCourt", "version": "1.0", "scope": "source-separation"},
    {"court_id": "C03", "name": "HistoricalExecutionCourt", "version": "1.0", "scope": "rustc-replay"},
    {"court_id": "C04", "name": "StalePublicationCourt", "version": "1.0", "scope": "control-cut"},
    {"court_id": "C05", "name": "PublicationRaceCourt", "version": "1.0", "scope": "cas-concurrency"},
    {"court_id": "C06", "name": "CompositionSelectionCourt", "version": "1.0", "scope": "single-envelope"},
    {"court_id": "C07", "name": "RetentionCourt", "version": "1.0", "scope": "git-gc-pruning"},
    {"court_id": "C08", "name": "TransferClosureCourt", "version": "1.0", "scope": "cold-bundle-closure"},
    {"court_id": "C09", "name": "ColdLosingProposalCourt", "version": "1.0", "scope": "cold-recovery"},
    {"court_id": "C10", "name": "EvidenceBindingCourt", "version": "1.0", "scope": "receipt-binding"},
    {"court_id": "C11", "name": "DeclaredRangeCourt", "version": "1.0", "scope": "finite-interval"},
    {"court_id": "C12", "name": "RoundTripBehaviorCourt", "version": "1.0", "scope": "external-rust-oracle"},
    {"court_id": "C13", "name": "SuccessorAuthorityCourt", "version": "1.0", "scope": "distinct-attribution"},
    {"court_id": "C14", "name": "AuthorityRevisionCourt", "version": "1.0", "scope": "policy-bound-control"},
    {"court_id": "C15", "name": "InterruptionCourt", "version": "1.0", "scope": "idempotent-recovery"},
    {"court_id": "C16", "name": "ExecutionEffectCourt", "version": "1.0", "scope": "seatbelt-confinement"},
    {"court_id": "C17", "name": "ProjectionStandingCourt", "version": "1.0", "scope": "morning-after-viewer"},
    {"court_id": "C18", "name": "DematerializationCourt", "version": "1.0", "scope": "disposable-embodiment"},
)

CLAIM_POPULATIONS: Dict[str, Dict[str, Any]] = {
    "trusted_host_continuity": {
        "title": "Trusted-host continuity and composition admission",
        "required_courts": [f"C{i:02d}" for i in range(1, 16)] + ["C18"],
        "excluded_courts": {
            "C16": "Evaluated separately under qualified_execution_confinement",
            "C17": "Evaluated separately under readable_recovered_work",
        },
        "minimum_cold_grade": "C1",
    },
    "readable_recovered_work": {
        "title": "Readable recovered-work experience",
        "required_courts": [f"C{i:02d}" for i in range(1, 16)] + ["C17", "C18"],
        "excluded_courts": {
            "C16": "Evaluated separately under qualified_execution_confinement",
        },
        "minimum_cold_grade": "C1",
    },
    "qualified_execution_confinement": {
        "title": "Qualified execution confinement (macOS XNU Seatbelt MACF)",
        "required_courts": [f"C{i:02d}" for i in range(1, 17)] + ["C18"],
        "excluded_courts": {
            "C17": "Presentation standing evaluated separately under readable_recovered_work",
        },
        "minimum_cold_grade": "C1",
    },
    "independent_machine_recovery": {
        "title": "Independent-machine morning-after recovery (Grade C3)",
        "required_courts": [f"C{i:02d}" for i in range(1, 16)] + ["C17", "C18"],
        "excluded_courts": {
            "C16": "Execution confinement evaluated separately under qualified_execution_confinement",
        },
        "minimum_cold_grade": "C3",
    },
    "production_crown_conformance": {
        "title": "Production authentication & upstream GP8TH-LAWS correspondence",
        "required_courts": [f"C{i:02d}" for i in range(1, 19)],
        "excluded_courts": {},
        "minimum_cold_grade": "C3",
        "unresolved_upstream": [
            "production_transport_authentication",
            "upstream_gp8th_laws_revision_mapping",
            "oracle_process_separation",
            "live_deployment_effects",
        ],
    },
}

# Required courts for admitting any single publication of a source composition in this specimen
PUBLICATION_REQUIRED_COURTS: Tuple[str, ...] = (
    "C01",  # ObligationPopulationCourt
    "C10",  # EvidenceBindingCourt
    "C11",  # DeclaredRangeCourt
    "C12",  # RoundTripBehaviorCourt
)


def make_synthetic_principal(principal_id: str, display_name: str, role: str) -> Dict[str, Any]:
    """Explicitly labeled synthetic fixture principal (never attributed to real siblings)."""
    return {
        "principal_id": principal_id,
        "display_name": display_name,
        "role": role,
        "synthetic_fixture": True,
        "model": "trusted-harness-fixture-principal.v1",
        "production_auth_standing": "UNRESOLVED",
    }


FIXTURE_PRINCIPALS: Dict[str, Dict[str, Any]] = {
    "fixture:operator": make_synthetic_principal(
        "fixture:operator", "Fixture Operator (synthetic fixture)", "policy-custodian"
    ),
    "fixture:aster": make_synthetic_principal(
        "fixture:aster", "Aster (synthetic fixture)", "consumer-requirements-author"
    ),
    "fixture:wick": make_synthetic_principal(
        "fixture:wick", "Wick (synthetic fixture)", "carrier-refactor-author"
    ),
    "fixture:pocket": make_synthetic_principal(
        "fixture:pocket", "Pocket (synthetic fixture)", "successor-author"
    ),
    "fixture:reader": make_synthetic_principal(
        "fixture:reader", "Cold Receiver Reader (synthetic fixture)", "read-and-replay-only"
    ),
}


def build_obligation_population_manifest(
    *,
    policy_id: str = "fixture-continuity-policy",
    policy_revision: str = "pol-v1",
    adopted_by: str = "fixture:operator",
) -> Dict[str, Any]:
    manifest = {
        "schema": "obligation-population-manifest.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "policy_id": policy_id,
        "policy_revision": policy_revision,
        "adopted_by": adopted_by,
        "obligations": [dict(c) for c in ALL_COURT_SPECS],
        "publication_required_courts": list(PUBLICATION_REQUIRED_COURTS),
        "claim_populations": CLAIM_POPULATIONS,
        "allowed_fixed_widths_bits": ["8", "16"],
        "allowed_encoding_semantics": ["unsigned_fixed_width_be"],
        "unresolved_upstream_mappings": [
            "upstream_gp8th_laws_revision_pin",
            "production_participant_authentication",
            "oracle_process_separation",
            "general_build_system_closure",
            "live_deployment_effects",
        ],
    }
    return manifest


def build_authority_snapshot(
    *,
    policy_revision: str = "pol-v1",
    revoked_principals: Sequence[str] = (),
    revoked_permissions: Optional[Mapping[str, Sequence[str]]] = None,
    extra_grants: Optional[Mapping[str, Sequence[str]]] = None,
    adopted_at: str = "2026-12-06T22:00:00Z",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Construct immutable AuthoritySnapshot + its adopted ObligationPopulationManifest (no secrets archived)."""
    obligations = build_obligation_population_manifest(policy_revision=policy_revision)
    obligations_id = f"{obligations['policy_id']}@{policy_revision}:{sha256_canonical(obligations)[:16]}"

    base_grants: Dict[str, Dict[str, Any]] = {
        "fixture:operator": {
            "permissions": sorted(OPERATION_REQUIRED_PERMISSION.values()),
            "allowed_repo_changes": ["fixture-carrier", "fixture-consumer"],
        },
        "fixture:aster": {
            "permissions": sorted([
                "PERM_READ_PROPOSAL",
                "PERM_EXECUTE_REPLAY",
                "PERM_DERIVE_SUCCESSOR",
                "PERM_PUBLISH_CONTROL",
            ]),
            "allowed_repo_changes": ["fixture-consumer"],
        },
        "fixture:wick": {
            "permissions": sorted([
                "PERM_READ_PROPOSAL",
                "PERM_EXECUTE_REPLAY",
                "PERM_DERIVE_SUCCESSOR",
                "PERM_PUBLISH_CONTROL",
            ]),
            "allowed_repo_changes": ["fixture-carrier"],
        },
        "fixture:pocket": {
            "permissions": sorted([
                "PERM_READ_PROPOSAL",
                "PERM_EXECUTE_REPLAY",
                "PERM_DERIVE_SUCCESSOR",
                "PERM_PUBLISH_CONTROL",
            ]),
            "allowed_repo_changes": ["fixture-carrier"],
        },
        "fixture:reader": {
            "permissions": sorted([
                "PERM_READ_PROPOSAL",
                "PERM_EXECUTE_REPLAY",
            ]),
            "allowed_repo_changes": [],
        },
    }

    revoked_set = set(revoked_principals)
    revocations: List[Dict[str, Any]] = []
    for pid in sorted(revoked_set):
        if pid in base_grants:
            base_grants[pid]["permissions"] = []
        revocations.append({"principal_id": pid, "scope": "ALL"})

    if revoked_permissions:
        for pid, perms in sorted(revoked_permissions.items()):
            if pid in base_grants:
                remaining = sorted(set(base_grants[pid]["permissions"]) - set(perms))
                base_grants[pid]["permissions"] = remaining
            revocations.append({"principal_id": pid, "permissions": sorted(perms)})

    if extra_grants:
        for pid, perms in sorted(extra_grants.items()):
            entry = base_grants.setdefault(pid, {"permissions": [], "allowed_repo_changes": []})
            entry["permissions"] = sorted(set(entry["permissions"]) | set(perms))

    snapshot = {
        "schema": "authority-snapshot.v1",
        "serialization": CANONICAL_SERIALIZATION_ID,
        "policy_id": "fixture-continuity-policy",
        "policy_revision": policy_revision,
        "principal_model": "trusted-harness-fixture-principal.v1",
        "production_auth_standing": "UNRESOLVED",
        "operation_required_permissions": dict(OPERATION_REQUIRED_PERMISSION),
        "grants": base_grants,
        "revocations": revocations,
        "obligation_population_id": obligations_id,
        "obligation_population_sha256": sha256_canonical(obligations),
        "adopted_at": adopted_at,
        "secrets_archived": False,
    }
    return snapshot, obligations


def derive_required_permission(authority_snapshot: Mapping[str, Any], operation: str) -> Optional[str]:
    op_map = authority_snapshot.get("operation_required_permissions") or {}
    perm = op_map.get(operation)
    return str(perm) if isinstance(perm, str) else None


def check_principal_authorization(
    authority_snapshot: Mapping[str, Any],
    *,
    principal_binding: Mapping[str, Any],
    operation: str,
    changed_repo_ids: Sequence[str] = (),
) -> Tuple[bool, str, str]:
    """Check current authority snapshot strictly against established principal_id (never display_name)."""
    if principal_binding.get("model") != authority_snapshot.get("principal_model"):
        return False, "REFUSE_UNTRUSTED_PRINCIPAL_MODEL", "Principal binding model does not match pinned authority snapshot"
    pid = str(principal_binding.get("principal_id", ""))
    req_perm = derive_required_permission(authority_snapshot, operation)
    if req_perm is None:
        return False, "REFUSE_UNKNOWN_OPERATION", f"Operation {operation!r} not in authority policy"

    grants = authority_snapshot.get("grants") or {}
    grant = grants.get(pid)
    if not isinstance(grant, Mapping):
        return False, "REFUSE_PRINCIPAL_UNGRANTED", f"Principal {pid!r} has no active grant in {authority_snapshot['policy_revision']}"

    granted_perms: FrozenSet[str] = frozenset(grant.get("permissions") or ())
    if req_perm not in granted_perms:
        return (
            False,
            "REFUSE_INSUFFICIENT_SCOPE",
            f"Principal {pid!r} lacks authority-derived permission {req_perm} for {operation} under {authority_snapshot['policy_revision']}",
        )

    if changed_repo_ids:
        allowed_repos = frozenset(grant.get("allowed_repo_changes") or ())
        disallowed = sorted(set(changed_repo_ids) - allowed_repos)
        if disallowed:
            return (
                False,
                "REFUSE_REPO_SCOPE_VIOLATION",
                f"Principal {pid!r} cannot modify repositories {disallowed} (allowed: {sorted(allowed_repos)})",
            )

    return True, "ADMIT_AUTHORIZED", f"Principal {pid!r} holds {req_perm} under {authority_snapshot['policy_revision']}"
