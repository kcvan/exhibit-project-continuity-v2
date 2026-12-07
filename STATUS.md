# STATUS — `exhibit-project-continuity-v2` (*Close the folder. Keep the work.*)

- **Generated (UTC):** `2026-12-07T19:26:10Z`
- **Observed Cold Grade:** `C1` (fresh isolated process + `close_fds=True` + macOS Seatbelt producer-read & network denial + producer execution directories & bare stores deleted)
- **Pinned Toolchain:** `rustc-1.96.1-aarch64-apple-darwin:9d1603bd7f9b1328` (`rustc 1.96.1`, `aarch64-apple-darwin`, `git version 2.56.1`)
- **Proof Documents:** `STATUS.md` · `receipts/run_receipt.json` · `handoff/transfer_package.tar.gz` · `handoff/transfer_package.tar.gz.sha256` · `handoff/expected_population.json`
- **Detached Handoff Archive SHA-256:** `50ac727b4756fb348ceaf469fcfc2d9c7196a03bb76e4219118167bb37448894`
- **Committed Cold-Handoff Package:** `handoff/transfer_package.tar.gz` (`101736` bytes, verified SHA-256 `50ac727b4756fb348ceaf469fcfc2d9c7196a03bb76e4219118167bb37448894`)
- **Fixture Safety Boundary:** All destructive controls (C07 Git GC pruning, C09 producer deletion, C16 sentinel write probe, C18 dematerialization) ran strictly inside disposable generated run roots; zero edits to sibling repositories.

## Claim Population Outcomes (§11)

| Claim Population | Verdict | Min Grade | Achieved | Reason |
|---|---|---|---|---|
| `independent_machine_recovery` | **UNRESOLVED** | `C3` | `C1` | `UNRESOLVED_COLD_GRADE: achieved C1, claim requires C3` |
| `production_crown_conformance` | **UNRESOLVED** | `C3` | `C1` | `UNRESOLVED_UPSTREAM_OBLIGATIONS: production_transport_authentication, upstream_gp8th_laws_revision_mapping, oracle_process_separation, live_deployment_effects` |
| `qualified_execution_confinement` | **ADMIT** | `C1` | `C1` | `ADMIT_ALL_REQUIRED_COURTS_AT_GRADE_C1` |
| `readable_recovered_work` | **ADMIT** | `C1` | `C1` | `ADMIT_ALL_REQUIRED_COURTS_AT_GRADE_C1` |
| `trusted_host_continuity` | **ADMIT** | `C1` | `C1` | `ADMIT_ALL_REQUIRED_COURTS_AT_GRADE_C1` |

## All 18 Named Courts (`C01`–`C18`)

| Court | Name | Verdict | Reason Code | Observed Evidence Summary |
|---|---|---|---|---|
| `C01` | `ObligationPopulationCourt` | **ADMIT** | `ADMIT_C01` | Adopted policy population enforced; candidate omitting obligations refused without advancing control. |
| `C02` | `ObjectAlternativeCourt` | **ADMIT** | `ADMIT_C02` | Base 16-bit carrier and Wick's 8-bit CodecError carrier coexist cleanly at src/lib.rs with zero worktrees. |
| `C03` | `HistoricalExecutionCourt` | **ADMIT** | `ADMIT_C03` | Real rustc compiled and verified A (0..=1000) and B (0..=100); presenting A's receipt for B refused. |
| `C04` | `StalePublicationCourt` | **ADMIT** | `ADMIT_C04` | Wick's stale publication against K0 refused with REFUSE_STALE_CONTROL_CUT; K1 unchanged and B retained. |
| `C05` | `PublicationRaceCourt` | **ADMIT** | `ADMIT_C05` | Coordinated 2-thread CAS race passed in both A-first and B-first release orders with exact 1 admit + 1 stale refusal. |
| `C06` | `CompositionSelectionCourt` | **ADMIT** | `ADMIT_C06` | Single-envelope pinned reads observed zero mixed pairs across publication; withheld source object rejected. |
| `C07` | `RetentionCourt` | **ADMIT** | `ADMIT_C07` | Effective Git GC pruned both unrooted control objects while Wick's source, attempt, receipt, and obligations survived. |
| `C08` | `TransferClosureCourt` | **ADMIT** | `ADMIT_C08` | Full self-contained transfer verified into empty repos; bad digest and omitted expected proposal ref both refused. |
| `C09` | `ColdLosingProposalCourt` | **ADMIT** | `ADMIT_C09_GRADE_C1` | Grade C1 cold receiver (producer deleted + fresh process + close_fds + Seatbelt network/producer denial) recovered Wick B, reproduced 101-input PASS, refused stale K1, caught A+B at witness 256, and published Pocket successor K2. Grades C2 (container) and C3 (independent host) remain visibly UNRESOLVED. |
| `C10` | `EvidenceBindingCourt` | **ADMIT** | `ADMIT_C10` | Transplanting prior PASS onto altered source bytes refused with REFUSE_EVIDENCE_WORLD_MISMATCH. |
| `C11` | `DeclaredRangeCourt` | **ADMIT** | `ADMIT_C11` | Finite interval arithmetic refused A+B (1000 > 255) and reversed bounds (100..=50), admitted 0..=1000 on 16-bit. |
| `C12` | `RoundTripBehaviorCourt` | **ADMIT** | `ADMIT_C12` | External Rust oracle caught dishonest 16-bit declaration truncating to 8 bits at exact witness 256 (observed 0) despite printed PASS; honest 16-bit passed 1001/1001. |
| `C13` | `SuccessorAuthorityCourt` | **ADMIT** | `ADMIT_C13_FIXTURE_POLICY` | Successor retains Wick B provenance under Pocket's own scope; spoofed reader & consumer-shrink attempts both refused. |
| `C14` | `AuthorityRevisionCourt` | **ADMIT** | `ADMIT_C14` | Policy revocation advanced control K2->K3 with identical source; old request refused stale, refreshed refused scope, K0 reset refused. |
| `C15` | `InterruptionCourt` | **ADMIT** | `ADMIT_C15_PROCESS_RETRY` | All 5 process-interruption/retry cases passed including lost-ack recovery across later publications and lock/IO vs stale distinction. |
| `C16` | `ExecutionEffectCourt` | **ADMIT** | `ADMIT_KERNEL_CONFINEMENT_DISCRIMINATED` | macOS XNU Seatbelt (sandbox-exec) allowed Program A (rc=0) and Lawful Positive write (rc=0), while Program C emitted identical stdout and was killed by kernel SIGKILL (rc=-9) before touching protected sentinel (byte-identical SHA-256, inode, and mtime). |
| `C17` | `ProjectionStandingCourt` | **ADMIT** | `ADMIT_C17_CLI_AND_VIEWER` | Morning-After projection separates all 5 standing dimensions, states imported assessment basis, and prevents stale historical PASS from enabling publication. |
| `C18` | `DematerializationCourt` | **ADMIT** | `ADMIT_C18` | Two full materialize->destroy cycles yielded byte-identical inventories with 0 worktrees; symlink and uncaptured dirty input returned explicit UNRESOLVED. |

## Live Browser Viewer Qualification (`C17 ProjectionStandingCourt`)

- **Morning-After Viewer Court:** `PASS` (`liveRegionCount === 1`, `two_tab_zero_bleed = True`, `stale_pass_publish_disabled = True`)

| Theme & State | Total Text Nodes | Passed | Failed | Not Applicable (Reasons) | Min Ratio |
|---|---:|---:|---:|---|---:|
| Dark Slate (proof drawer collapsed) | `147` | `93` | `0` | `54` (collapsed_details=53, sr_only_live_region=1) | `8.13:1` |
| Linen Light (proof drawer expanded) | `147` | `146` | `0` | `1` (sr_only_live_region=1) | `6.89:1` |

## Explicitly Unresolved Higher Claims & Boundaries

- C2_isolated_container: UNRESOLVED unless replayed inside Docker/container (Dockerfile shipped)
- C3_independent_host: UNRESOLVED unless replayed on an independent machine
- production_transport_authentication: UNRESOLVED (trusted fixture harness principals only)
- oracle_process_separation: UNRESOLVED (candidate rlib linked into oracle process; next rung R-ORACLE-PROCESS-SEPARATION)
- upstream_gp8th_laws_correspondence: UNRESOLVED (specimen policy only)
- power_loss_storage_durability: UNRESOLVED (process interruption & retry tested only)
- live_deployment_effects: UNRESOLVED
