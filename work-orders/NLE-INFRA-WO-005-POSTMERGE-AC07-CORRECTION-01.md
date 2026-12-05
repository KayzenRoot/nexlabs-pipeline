# NLE-INFRA-WO-005-POSTMERGE-AC07-CORRECTION-01 — reconcile post-squash AC07

- **Classification:** NECESSARY documentary correction
- **Risk:** STANDARD; governance record and synthetic fail-closed regression only
- **Base:** `00e56ebb51d4a5518f9985f4d6dbdc26be9d5f72` · tree `6800e14181f2108b50d5c9e43e01e23af22923c7`
- **Branch:** `codex/nle-infra-wo-005-postmerge-ac07-correction-01`
- **Parent:** `NLE-INFRA-WO-005-POSTMERGE-REANCHOR-01`
- **Mode:** repository-only correction; PR must remain draft; no merge or new implementation increment

## OBJECTIVE

Correct the post-merge AC07 record for PR #38 so it preserves the approved fail-closed behavior in `NLE-INFRA-WO-004-LOCK-REANCHOR-01` AC06. Record candidate validation separately from squash read-back, run the existing synthetic regression, and prepare a fresh local Context Lock candidate for the next substantive quota-gate increment without adding or promoting that candidate in this PR.

## CONTEXT

- Source Check confirms origin `https://github.com/KayzenRoot/nexlabs-pipeline.git`, integrated main `00e56ebb51d4a5518f9985f4d6dbdc26be9d5f72`, tree `6800e14181f2108b50d5c9e43e01e23af22923c7`, and direct parent `76a02e000fee9bf29a1b587a9878ae01cd111f75`.
- PR #38 candidate HEAD `c20d5282c5630d2664e9b2e8bc67bad8bde72550` has the same tree as the squash read-back. The candidate check `py -3.12 -m workflow verify` passed against base `76a02e0`.
- After protected squash, `origin/main` is the new commit `00e56e…`, while the integrated lock retains `base_sha=76a02e…`. `workflow/__main__.py` therefore returns `CONTEXT_LOCK_MAIN_STALE`. This preserves the strict equality guard; it is not candidate-pass evidence.
- The approved WO-004 AC06 explicitly states that the shared lock becomes stale after squash and ordinary `workflow verify` must not be claimed as passing on that read-back. The original WO-005 AC07 conflicts with that decision.
- `tests.test_workflow_adversarial.ContextLockLifecycleTests.test_candidate_gate_strict` already uses synthetic Git fixtures to assert that `verify`, `compile`, `c12`, and `dry-run` all reject after `origin/main` advances. No test or verifier change is in scope.
- Issues #12 and #13 remain OPEN. `docs/Checkpoint.md` SHA-256 at the current main is `38dc3e6de728465725142624ec239bfc976f08d0d7324e2352ad0650970aeb79`. Runtime, checkpoint promotion and issue mutation are excluded.
- The pre-correction SHA-256 of `work-orders/NLE-INFRA-WO-005-POSTMERGE-REANCHOR-01.md` is `6e5fa3e76921ca45312b76a5d178f3949ece281d0469f253533efc4cf45c1d70`.

## SCOPE

- Correct AC07 and add a compact candidate-versus-squash evidence section in `work-orders/NLE-INFRA-WO-005-POSTMERGE-REANCHOR-01.md`.
- Add this corrective Work Order and its candidate Context Lock.
- Generate a fresh Context Lock candidate for `NLE-INFRA-WO-005-QUOTA-GATE-01` outside the repository, anchored to exact main `00e56e…`; retain it locally and do not stage, publish or promote it.

## OUT OF SCOPE

- Changes to `workflow/`, tests, `locks/NLE-WF-WO-001-context-lock.json`, the existing quota-gate lock in Git, Checkpoint, Backlog, issue states or the approved WO-004 contract.
- Any runtime, Paperclip, Docker/WSL, provider, agent/workflow activation, model call, network access, backup/restore, VPS, deploy, secret, real data, checkpoint promotion, merge, or additional spend.
- Any PR whose only purpose is to reanchor the shared lock after this squash.

## FILES AND SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Decisions-Ledger.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Security.md`, and `docs/Backlog.md`.
- `work-orders/NLE-INFRA-WO-004-LOCK-REANCHOR-01.md`, `work-orders/NLE-INFRA-WO-005-POSTMERGE-REANCHOR-01.md`, and `work-orders/NLE-INFRA-WO-005-QUOTA-GATE-01.md`.
- `locks/NLE-WF-WO-001-context-lock.json`, both relevant NLE-INFRA-WO-005 Context Locks, `locks/source-lock.json`, `workflow/__main__.py`, `scripts/workflow_ci_scope.py`, and `tests/test_workflow_adversarial.py`.
- PR #38, current main protection, and issue #12/#13 state.

## REQUIREMENTS AND ARCHITECTURE RULES

1. Preserve the fail-closed `origin/main == base_sha` rule. Do not weaken code, simulate a stale ref, or call `CONTEXT_LOCK_MAIN_STALE` a PASS.
2. Distinguish the PR candidate gate from the protected squash read-back. Candidate validation is evaluated against the pinned base; squash read-back is evaluated by exact parent, tree, diff paths, fingerprint maps, historical object and issue state.
3. Align the corrected AC07 with WO-004 AC06. The post-squash ordinary verify result is expected to be stale; the next substantive Work Order must reanchor to the current main within its own scope.
4. Keep candidate locks immutable: record provenance, source baseline and scope; omit changing test/CI/review/merge status fields.
5. The next quota-gate lock candidate remains local evidence only and does not authorize or begin implementation.
6. Maintain US$0 and preserve all operational boundaries.

## ACCEPTANCE CRITERIA

- **AC01:** Source Check confirms the exact origin/main/tree/parent, checkpoint fingerprint, PR #38 merge and #12/#13 OPEN before editing.
- **AC02:** The corrected AC07 matches WO-004 AC06 and makes no claim that ordinary workflow verification passes on the squash read-back.
- **AC03:** The evidence section binds candidate PASS evidence to `c20d528…` and read-back evidence to `00e56e…`; it records the identical tree, direct parent, exactly three scoped paths, 24 canonical and 22 implementation fingerprint pairs, source-pack count, and historical object digest.
- **AC04:** The existing synthetic `test_candidate_gate_strict` passes and proves the verifier remains fail-closed after a synthetic main advance. Production `workflow verify` on `00e56e…` remains an expected exit 1 with `CONTEXT_LOCK_MAIN_STALE` and is never marked PASS.
- **AC05:** This PR changes only the three paths in SCOPE. The main checkpoint and issue states remain unchanged.
- **AC06:** The correction Context Lock is pinned to base/tree `00e56e…` and fingerprints the required canonical sources; it contains no mutable candidate-gate statuses.
- **AC07:** A fresh local quota-gate Context Lock candidate is tied to `00e56e…`, refreshes its source fingerprints and issue observations, removes mutable gate-status fields, has a recorded digest, and remains outside Git and GitHub.
- **AC08:** Required CI, Source Check and independent review are evaluated on the exact PR HEAD. The PR remains draft; no merge occurs.

## TESTS AND DELIVERABLES

- `py -3.12 -m unittest tests.test_workflow_adversarial.ContextLockLifecycleTests.test_candidate_gate_strict -v`
- `py -3.12 -m workflow verify` on integrated `00e56e…` with the expected fail-closed result `CONTEXT_LOCK_MAIN_STALE` (record as FAIL for ordinary verification, not PASS).
- `py -3.12 scripts/validate_sources.py`, `py -3.12 scripts/security/scan_repository.py`, JSON parsing, and `git diff --check`.
- `py -3.12 scripts/workflow_ci_scope.py --base 00e56e… --head <PR_HEAD>`; the documentation-only correction must not silently bypass a required gate. Record the actual selector output and CI checks.
- Evidence Bundle with exact base/head/tree, source fingerprints, candidate and squash outcomes, log hashes, CI, independent review, issue states, checkpoint hash, and local-only next-lock digest.

## REVIEW FORMAT

Return `APPROVED`, `CORRECTION REQUIRED`, or `BLOCKED`; map AC01–AC08 to exact evidence, inspect the diff, verify the synthetic failure-path test, and confirm the PR remains draft and unmerged.

## STOP CONDITION

Stop if origin/main, tree, checkpoint or issue state changes; the synthetic test does not prove fail-closed rejection; the proposed text conflicts with WO-004 AC06; any scope-excluded file changes; CI or independent review is missing; or the next-lock candidate cannot be bound to exact main. A request to weaken the approved verifier contract requires a separate owner decision before any such change.
