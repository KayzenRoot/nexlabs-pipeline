# NLE-INFRA-WO-004-LOCK-REANCHOR-01 — reanchor the shared Workflow Context Lock

- **Classification:** NECESSARY governance correction
- **Risk:** STANDARD; repository metadata only, with exact source-fingerprint checks
- **Base:** `92685939c6babfad0d87f4ace30a01840b9fa9b7` · tree `180ae7a3d50998b6b6af0ef3e317f7c43361afe9`
- **Branch:** `codex/nle-infra-wo-004-lock-reanchor-01`
- **Parent:** NLE-INFRA-WO-004-AGENT-PROVISIONER-01; issue #13 context only
- **Mode:** repository-only governance repair; PR and required GitHub checks permitted; US$0

## OBJECTIVE

Refresh the shared `NLE-WF-WO-001` Context Lock to the exact integrated main after PR #34 so ordinary workflow verification passes on the protected PR merge ref, and a later checkpoint-documentation successor can be prepared on the correct parent chain.

## CONTEXT

- `origin` is `https://github.com/KayzenRoot/nexlabs-pipeline.git`.
- Source Check confirmed `main` at `92685939c6babfad0d87f4ace30a01840b9fa9b7`, tree `180ae7a3d50998b6b6af0ef3e317f7c43361afe9`; PR #34 is merged with five successful checks on code HEAD `4a7fd22749c1058897b24e471b0b81148af8a686`.
- The current `locks/NLE-WF-WO-001-context-lock.json` still points at base `2953681b5d56a869f2703e45707d526b5ede0809`, causing `py -3.12 -m workflow verify` to fail with `CONTEXT_LOCK_MAIN_STALE`.
- Exact base comparison found only two fingerprinted files changed since that old capture: `.github/workflows/docs-validation.yml` and `tests/test_workflow_controls.py`. No locked paths are missing; the Source Pack remains 364 files and `source_lock_sha256` remains `a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e`.
- Issues #12 and #13 are open. This WO does not satisfy their operational criteria or authorize runtime activity.

## SCOPE

- Update only top-level base/tree/capture values, notes and the four affected fingerprint-map entries in `locks/NLE-WF-WO-001-context-lock.json`.
- Add this Work Order and its Context Lock.
- Preserve the existing nested `checkpoint_promotion` object byte-for-byte, including its historical base `2953681…`, anchor and paths.
- Open a separate PR and run repository-required checks and independent review.

## OUT OF SCOPE

- Editing `docs/Checkpoint.md`, `docs/Backlog.md`, issues #12/#13, operational status or any historical audit evidence.
- Checkpoint promotion, runtime access, Docker/WSL, CAP-01, load, backup/restore, shutdown, deployment, VPS, credentials, real data, agent/workflow activation or spend.

## FILES AND SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Backlog.md`, `docs/Decisions-Ledger.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Security.md`.
- `locks/NLE-WF-WO-001-context-lock.json`, `locks/source-lock.json`, `workflow/context_lock.py`, `workflow/__main__.py`, `scripts/validate_sources.py`.
- `work-orders/NLE-WF-WO-001.md` and `work-orders/NLE-INFRA-WO-004-AGENT-PROVISIONER-01.md`.

## REQUIREMENTS AND ARCHITECTURE RULES

1. The new anchor must identify exact `origin/main` SHA/tree; no stale or inferred base.
2. Every SHA-256 and Git blob fingerprint in the existing shared lock must match that exact base. Keep map cardinality at 24 canonical and 22 implementation entries; source pack count 364 and source-lock hash unchanged.
3. Preserve the nested `checkpoint_promotion` JSON substring byte-for-byte. It records historical promotion provenance and is not rewritten to conceal drift.
4. Keep the allowed delta limited to the shared Context Lock and these two new governance files; do not edit Checkpoint or Backlog in this WO.
5. Merge only after the exact PR head has required CI/scanners, independent APPROVED review, updated base and satisfied GitHub branch protections; no bypass. Then read back main and re-run the applicable verification.

## ACCEPTANCE CRITERIA

- **AC01:** Source Check confirms the repository, exact main/tree, PR #34 merge and open #12/#13 states.
- **AC02:** All 24 canonical and 22 implementation fingerprints match the pinned base; only two paths drifted from the prior lock: `.github/workflows/docs-validation.yml` (updated in both categories and both hash maps) and `tests/test_workflow_controls.py` (updated in the implementation maps).
- **AC03:** The historical nested `checkpoint_promotion` object is byte-for-byte identical to the base version; Checkpoint, Backlog and issue states are unchanged.
- **AC04:** `py -3.12 -m workflow verify`, `py -3.12 scripts/validate_sources.py`, JSON parsing and `git diff --check` pass on the exact candidate.
- **AC05:** Required GitHub checks and independent review pass on the exact PR HEAD; any base movement requires a safe rebase/recompile and rerun.
- **AC06:** If integrated, branch protection is honored without bypass; the main read-back confirms the squash is a direct child of the pinned base and its tree equals the approved candidate tree. The shared lock is expected to become stale after that squash because main advances to a new SHA; do not claim ordinary `workflow verify` passes on that read-back. A separate successor must anchor to the new main for the checkpoint promotion. This WO does not promote the checkpoint or close #12/#13.

## TESTS AND DELIVERABLES

- `py -3.12 -m workflow verify`
- `py -3.12 scripts/validate_sources.py`
- Fingerprint-map comparison against exact `origin/main`; historical object byte comparison; JSON parse; `git diff --check`.
- Exact-SHA GitHub CI and required scanners, independent review, protected merge/read-back if all gates pass.
- Deliver an evidence bundle with base/head/tree, changed paths, fingerprint proof, command outcomes, CI, review and read-back.

## REVIEW FORMAT

Report `APPROVED`, `CORRECTION REQUIRED` or `BLOCKED`; include exact SHA, AC01–AC06, fingerprint-map results, preservation hash for `checkpoint_promotion`, tests, CI, independent review, branch-protection evidence and remaining checkpoint/operational gates.

## STOP CONDITION

Stop if origin/base/tree move unexpectedly, any fingerprint drift is unexplained, the historical manifest changes, Checkpoint/Backlog or issue #12/#13 changes, a required check fails, review is missing, or GitHub protection cannot be satisfied without bypass.
