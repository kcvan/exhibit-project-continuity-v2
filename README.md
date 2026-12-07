# `exhibit-project-continuity-v2` — *Close the folder. Keep the work.*

> **Lineage — successor, never same-as.** This repository is the self-encapsulated successor of [`kcvan/exhibit-project-continuity`](https://github.com/kcvan/exhibit-project-continuity), copied from predecessor commit [`3d935d86466ffed4bf770427cae2da851757250b`](https://github.com/kcvan/exhibit-project-continuity/commit/3d935d86466ffed4bf770427cae2da851757250b). The predecessor remains frozen and is not modified here or treated as interchangeable with this successor.
>
> **Why this successor exists:** an independent stranger cold-replay of the predecessor verified the content but could not complete the documented ceremony on stock macOS for environmental reasons: the Seatbelt profile killed clang/xcrun's atomic `xcrun_db-*` cache writes, `/usr/bin/git` was the xcode-select trampoline rather than real Git, a rustup `rustc` proxy touched `~/.rustup` inside confinement, and stock `python3` was 3.9 rather than 3.11+. During successor verification, `/usr/bin/cc` was also found to be an xcode-select trampoline on a stock-style host.
>
> **What changed:** v2 adds `scripts/bootstrap_macos.sh`, repo-local tool shims under `.toolchain/bin` (real Homebrew Git, Python 3.12, the real pinned rustup `rustc` binary, and real clang as `cc`), xcrun cache priming, a narrow per-user `xcrun_db`/`xcrun_db-XXXXXXXX` (exactly eight alphanumeric suffix characters) Seatbelt write allowlist, pinned Playwright installation, and vendored browser-test/viewer assets. It does **not** weaken the sandbox: network remains denied and every write outside ceremony directories, `/dev/null`, `/dev/dtracehelper`, and the two exact xcrun cache-file shapes remains SIGKILLed.

> **Kite's build brief (v0.1, 2026-12-06):** *"Build the morning after. Someone else's proposal won yesterday. Open Wick's alternative in an environment that never had Wick's checkout. Recover why it mattered, its exact edits, the obligations it was tested against, its historical evidence, and the question still open. Run it again through a real compiler. Explain why its old success does not authorize publication against today's project. Then let another participant make a successor under their own name and authority. The folder can disappear. The contribution must remain intelligible and recoverable."*

---

## Rung Header

- **TARGET (Kevin, 2026-12-06):** *"CAN WE APPLY THIS TO GIT REPOS/PROJECTS AND FUCK WORKTREES AWAY"*
- **THIS RUNG (`R1–R4`):** Three bare `--object-format=sha256` Git repositories (`fixture-carrier`, `fixture-consumer`, `fixture-coordination`) with **zero Git worktrees** and **zero persistent task checkouts**:
  - Durable immutable records (`TaskRecord`, `AttemptRecord`, `WorldManifest`, `AuthoritySnapshot`, `RequestRecord`, `ControlEnvelope`, `ExecutionReceipt`, `PublicationReceipt`, `TransferManifest`) stored directly as Git trees & commits.
  - Real pinned Rust compilation (`rustc 1.96.1`) against an **externally pinned Rust `--test` oracle** retained outside candidate repositories (`0..=100` = `101` checked inputs; `0..=1000` = `1,001` checked inputs; catches dishonest 16-bit declaration truncating to 8-bit at concrete witness **`256`** even when local tests are stripped and candidate prints `PASS`).
  - Single mutable control pointer (`refs/crown/current`) binding **both** source composition and authority policy revision via single CAS (`git update-ref`), with idempotent lost-acknowledgement recovery, policy-only revocations advancing control on identical source bytes, and forbidden backward resets.
  - Real Git GC retention discriminator (`C07`): effective `git gc --prune=now` genuinely deletes deliberately unrooted control objects while Wick's losing proposal closure survives via explicit refs (`refs/proposals/<task>/<attempt>`, `refs/attempts/...`, `refs/tasks/...`, `refs/evidence/...`, `refs/requests/...`).
  - Real OS-kernel execution effect discriminator (`C16`): compiled Rust Program A vs Program C (identical stdout, Program C attempts forbidden write to protected sentinel while swallowing `Err`) under **macOS XNU Seatbelt (`sandbox-exec`)** — kernel denies write leaving sentinel byte-identical and terminates Program C with uncatchable `SIGKILL` (`rc = -9`), while a lawful positive writes inside `allowed_out`.
  - Cold transfer via self-contained `git bundle` archives + detached handoff SHA-256 + empty-receiver import in a fresh isolated process (`close_fds=True`, clean allowlisted env, macOS Seatbelt network & producer-read denial, producer bare stores deleted) at **Grade C1**, plus **Morning-After GPDS Web Viewer (`C17`)** with 5 separate standing dimensions and 2-tab zero-bleed pull-only SSE sync.
- **SYNTHETIC FIXTURE NOTICE:** *Aster*, *Wick*, and *Pocket* (`fixture:aster`, `fixture:wick`, `fixture:pocket`) are explicitly synthetic fixture identities used for narrative clarity, never attribution of generated demo code to real siblings.

---

## Zero-Guessing macOS Quick Start

On macOS, a stranger needs only these commands:

```bash
git clone https://github.com/kcvan/exhibit-project-continuity-v2.git
cd exhibit-project-continuity-v2
./scripts/bootstrap_macos.sh
./verify.sh
```

`bootstrap_macos.sh` is idempotent. It installs or reuses Homebrew Git, Python 3.12, rustup's pinned `1.96.1` toolchain, Node, pinned Playwright/Chromium, and Apple's clang; links the exact tools into repo-local `.toolchain/bin`; primes xcrun caches outside confinement; and runs a sandboxed Rust linker smoke test. The first run may require macOS administrator approval for Homebrew or Apple developer tools. If Apple's developer tools are absent, the script invokes `xcode-select --install` and waits for that Apple installer to finish.

Use the repo-local Python for direct commands — do not use stock `/usr/bin/python3` (3.9 on stock macOS):

```bash
.toolchain/bin/python3 -B -m continuity.viewer_server --port 43210
# Open http://127.0.0.1:43210/
```

Run Grade **C3 (Independent Machine)** on a separate bootstrapped host using only the committed `handoff/` archive + detached SHA-256:

```bash
.toolchain/bin/python3 -B -m continuity.cli demo cold-replay \
  --archive handoff/transfer_package.tar.gz \
  --archive-sha256 "$(awk '{print $1}' handoff/transfer_package.tar.gz.sha256)" \
  --expected-population handoff/expected_population.json \
  --receiver-root /tmp/c3_receiver \
  --report-out /tmp/c3_cold_report.json \
  --cold-grade C3
```

Run Grade **C2 (Isolated Container)** directly from the committed `handoff/` archive when Docker is running:

```bash
./scripts/cold_replay_c2.sh \
  handoff/transfer_package.tar.gz \
  "$(awk '{print $1}' handoff/transfer_package.tar.gz.sha256)" \
  handoff/expected_population.json
```

---

## Platform Ceiling

- **macOS:** the full `C01–C18` ceremony is supported after `./scripts/bootstrap_macos.sh`; `C16` and the Seatbelt cold-worker boundary are exercised for real.
- **Linux/other non-macOS hosts:** the Python, Git, Rust, transfer, and container paths can run when Python 3.11+, Git 2.38+, and pinned `rustc 1.96.1` are installed, but `/usr/bin/sandbox-exec` is absent. `C16` is therefore honestly `UNRESOLVED`, not silently green. The full macOS confinement claim cannot be established on Linux.
- **Production authentication, power-loss durability, live deployment, C2, and C3:** remain explicitly unresolved unless their separate external evidence exists. See `STATUS.md` after verification.

---

## CLI Command Families (§12.1)

All commands run with `.toolchain/bin/python3 -B -m continuity.cli ...` after bootstrap (or another explicitly selected Python 3.11+ on non-macOS):

- `demo produce --root <dir> [--export-dir <dir>]`
- `demo cold-replay --archive <tar.gz> --archive-sha256 <hex> --receiver-root <dir> --report-out <json>`
- `proposal inspect --root <dir> --attempt attempt-wick-b [--json]`
- `proposal derive --root <dir> --predecessor attempt-wick-b --attempt <new-id> --principal fixture:pocket`
- `execution replay --root <dir> --attempt attempt-wick-b --principal fixture:reader --run-id <run-id>`
- `publication request --root <dir> --attempt <id> --expected-control <oid> --principal <id> --request-id <req-id> --evidence <oid...>`
- `retention verify --root <dir> --attempt attempt-wick-b`
- `transfer export --root <dir> --out-dir <dir>` / `transfer import --archive <tar.gz> --archive-sha256 <hex> --receiver-root <dir>`
- `court run --run-root <dir> --out <receipt.json>`

---

## Self-Containment Notes

- `web/tokens.css`, `web/primitives.css`, and `web/primitives.js` are vendored from `kcvan/gp8th-flow-board-zlayer` at commit `a92abe09eeeadd09fdb7e03e1e7b33530dfd1423` so the viewer no longer requires a sibling checkout.
- `tests/falsifier_contract.mjs` is vendored from the same source commit so the browser court no longer imports `../gp8th-flow-board-zlayer`.
- `.toolchain/`, `node_modules/`, and Playwright browsers are generated locally by bootstrap and intentionally not committed.
- The committed `handoff/` archive is regenerated by `./verify.sh` using the pinned toolchain inventory observed during that verification run.

---

## Observed Verdict Standing & Explicitly Unresolved Claims

See [STATUS.md](./STATUS.md) and [receipts/run_receipt.json](./receipts/run_receipt.json) for machine-generated outcomes from the latest `./verify.sh` run.

What stays **visibly `UNRESOLVED`** in this specimen (never hidden or relabeled):
- **Grade C2 (isolated container):** `Dockerfile` and `scripts/cold_replay_c2.sh` are shipped; `UNRESOLVED` unless executed against a live container runtime.
- **Grade C3 (independent machine):** requires replaying the exported transfer package & detached SHA-256 on a separate host.
- **Production participant authentication:** synthetic fixture principals test the policy relation only; transport authentication is `UNRESOLVED`.
- **Oracle process separation (`R-ORACLE-PROCESS-SEPARATION`):** external Rust oracle lives outside candidate repositories so candidates cannot delete assertions, but linking candidate `rlib` into the oracle test binary shares an execution process boundary (sufficient for bounded truncation fixtures, not arbitrary hostile native code).
- **Upstream Crown-law correspondence (`R-CROWN-LAW-CORRESPONDENCE`):** governed by the specimen's versioned fixture policy, not upstream `GP8TH-LAWS`.
- **Power-loss storage durability & live deployment effects:** process interruption and retry are qualified; power-loss durability and deployment remain `UNRESOLVED`.

---

## Named Next Rungs

- **`R-ORACLE-PROCESS-SEPARATION`** — separately confined candidate execution process with independently observed result population (Hearth-Mica).
- **`R-EDITOR-PROJECTION`** — editors, LSPs, and terminals operating on disposable task projections.
- **`R-GENERAL-BUILD-CLOSURE`** — external packages, generated files, caches, symlinks, submodules, and non-Git assets.
- **`R-CROSS-LANGUAGE-CORRESPONDENCE`** — Rust, Python, TypeScript, and Swift embodiments under shared behavior/effect courts.
- **`R-INDEPENDENT-CUSTODIANS`**, **`R-PRODUCTION-PRINCIPALS`**, **`R-EXECUTION-CONSTRUCTION`**, **`R-LONG-TERM-CONTINUITY`**, **`R-CROWN-LAW-CORRESPONDENCE`**, and **`R-LIVE-DEPLOYMENT`**.
