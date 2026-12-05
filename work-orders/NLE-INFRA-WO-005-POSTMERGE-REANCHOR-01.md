# NLE-INFRA-WO-005-POSTMERGE-REANCHOR-01 — reanchor the shared workflow lock after PR #37

- **Classification:** NECESSARY governance correction
- **Risk:** STANDARD; repository metadata only, with exact source-fingerprint checks
- **Base:** `76a02e000fee9bf29a1b587a9878ae01cd111f75` · tree `978a52b46aa29309f187bbd8a7012416de5f6d71`
- **Branch:** `codex/nle-infra-wo-005-postmerge-reanchor-01`
- **Parent:** `NLE-INFRA-WO-005-QUOTA-GATE-01`; issue #13 context only
- **Mode:** repository-only governance reanchor; US$0

## OBJECTIVE

Reanchor the shared `NLE-WF-WO-001` Context Lock to the exact integrated `main` after PR #37 so ordinary workflow verification works again after squash, and subsequent repository work can start from a valid baseline. Preserve the historical checkpoint-promotion record and all existing fingerprint maps. This change does not promote the checkpoint or satisfy either operational issue.

## CONTEXT

- Source Check confirms `origin` is `https://github.com/KayzenRoot/nexlabs-pipeline.git` and both remote `main` and integrated PR #37 read-back are `76a02e000fee9bf29a1b587a9878ae01cd111f75`, tree `978a52b46aa29309f187bbd8a7012416de5f6d71`.
- PR #37 squash-merged source HEAD `9edb619e109a89ba59dfefa79a902688d9dd10a3` on base `21574f99ae5729c67c40c2df461563759ff48dd2`; the integrated tree matches the approved source tree.
- On the integrated main, `py -3.12 -m workflow verify` rejects the prior capture `4b7243be02031999b711adb72a280afac7d0b62e` with `CONTEXT_LOCK_CODE_HEAD_NOT_ANCESTOR`. The squash commit is not descended from that source capture. This is the post-squash successor reanchor anticipated by `NLE-INFRA-WO-004-LOCK-REANCHOR-01` AC06, not a code change to the verifier.
- Exact-base audit against `76a02e0` found all 24 canonical and 22 implementation SHA-256/Git-blob fingerprint pairs match; the source-lock SHA-256 remains `a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e` and the source pack has 364 files.
- The raw nested `checkpoint_promotion` object is 529 bytes with SHA-256 `a4a49b0e58c2344bc5b3a5c61a319ab9c88f90af7da0f0d9ef2434e4cb939bcb`.
- Issues #12 and #13 are OPEN. This WO does not authorize runtime activity or close either issue.

## SCOPE

- In `locks/NLE-WF-WO-001-context-lock.json`, update only the top-level `base_sha`, `base_tree_sha`, `head_at_context_capture`, and explanatory `head_note` to the exact integrated main.
- Add this Work Order and its candidate Context Lock.
- Keep all canonical and implementation fingerprint maps, their hash maps/references, the source-lock metadata, and nested historical `checkpoint_promotion` object unchanged.
- Open a separate PR; run the specified local checks, required GitHub CI, and independent exact-HEAD review.

## OUT OF SCOPE

- Changes to `docs/Checkpoint.md`, `docs/Backlog.md`, decisions, implementation code/tests, source archives, issue states, or operational checkpoints.
- Checkpoint promotion, issue closure, Paperclip runtime, Docker/WSL, CAP-01, load, backup/restore, shutdown, VPS, credentials, real data, agent/workflow activation, deployment, or spend.

## FILES AND SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Decisions-Ledger.md`, `docs/Scope.md`, `docs/Definition-of-Done.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Security.md`, and `docs/Backlog.md`.
- `locks/source-lock.json`, `locks/NLE-WF-WO-001-context-lock.json`, `workflow/context_lock.py`, `workflow/__main__.py`, `scripts/validate_sources.py`, and `.github/workflows/docs-validation.yml`.
- `work-orders/NLE-WF-WO-001.md`, `work-orders/NLE-INFRA-WO-004-LOCK-REANCHOR-01.md`, and `work-orders/NLE-INFRA-WO-005-QUOTA-GATE-01.md`.
- PR #37, current issue #12/#13 states, and current `main` branch protection.

## REQUIREMENTS AND ARCHITECTURE RULES

1. The shared lock base, tree, and capture must identify exact `origin/main` at candidate creation; no stale or inferred SHA.
2. All 24 canonical and 22 implementation fingerprint pairs must match that exact base. Do not modify any fingerprint map, reference, source-lock hash, or source-pack count in this reanchor.
3. Preserve the nested historical `checkpoint_promotion` raw JSON object byte-for-byte; it is provenance and is not rewritten as part of reanchoring.
4. Keep the versioned delta limited to the three paths listed under SCOPE; no checkpoint promotion and no issue mutation.
5. Merge only after the exact PR head has required CI/scanners, independent APPROVED review, an updated base, and satisfied GitHub rules; no bypass. Read back `main` and rerun workflow verification after squash.
6. The candidate Context Lock captures immutable source baseline, provenance, and scope. Record changing local-test, CI, reviewer, and merge outcomes in the PR Evidence Bundle against their observed SHAs, not as mutable pending-status claims in the lock.

## ACCEPTANCE CRITERIA

- **AC01:** Source Check confirms repository identity, exact `main`/tree, PR #37 merge, #12/#13 OPEN, and active branch protection.
- **AC02:** All 24 canonical and 22 implementation SHA-256/Git-blob fingerprint pairs match exact base `76a02e0`; source-lock SHA-256 and source-pack count remain unchanged.
- **AC03:** The shared-lock diff changes only its top-level base SHA, tree SHA, capture SHA, and note. All fingerprint maps and the raw 529-byte `checkpoint_promotion` object remain byte-for-byte identical to base.
- **AC04:** The new Context Lock records the exact base/tree/capture, base source fingerprints, allowed paths, zero-spend repository-only limits, open issue states, and historical-object digest; it contains no mutable candidate-gate status fields.
- **AC05:** JSON validation, fingerprint and historical-object audit, `py -3.12 -m workflow verify`, the relevant lock-lifecycle regression, `py -3.12 scripts/validate_sources.py`, `py -3.12 scripts/security/scan_repository.py`, and `git diff --check` pass on the exact candidate.
- **AC06:** Required GitHub checks/scanners and independent review pass on the exact PR HEAD; any base movement requires safe recompile/rebase and rerunning affected gates.
- **AC07:** If integrated, squash follows branch protection without bypass; main read-back is a direct child of `76a02e0` and its tree equals the approved candidate tree; the historical object remains unchanged and issues #12/#13 remain OPEN. On that post-squash read-back, ordinary `py -3.12 -m workflow verify` is expected to reject with `CONTEXT_LOCK_MAIN_STALE`: squash advances `origin/main` while the committed candidate lock remains anchored to its authorized base. Do not report this read-back command as PASS. Candidate validation must pass on the exact PR HEAD; the next substantive Work Order must capture the fresh integrated main in its Context Lock and include any shared-lock reanchor within its own scope. Do not create a lock-only PR. No checkpoint promotion is claimed.

## Post-merge reconciliation evidence — PR #38

| Stage | SHA/tree | Evidence and result |
|---|---|---|
| Candidate before merge | `c20d5282c5630d2664e9b2e8bc67bad8bde72550` / `6800e14181f2108b50d5c9e43e01e23af22923c7` | `py -3.12 -m workflow verify` passed with `WORKFLOW_OK workflows=62 c12=5 events=1 runs=1 nonces=0`; lifecycle regression passed 1/1; source validation and security scan passed; the independent review approved this exact candidate; PR checks passed in run `47570163500`. |
| Protected squash read-back | `00e56ebb51d4a5518f9985f4d6dbdc26be9d5f72` / `6800e14181f2108b50d5c9e43e01e23af22923c7` | Direct parent is `76a02e000fee9bf29a1b587a9878ae01cd111f75`; the base-to-main diff is exactly the three scoped paths. The same ordinary workflow command exits 1 with `WORKFLOW_REJECTED SecurityError:CONTEXT_LOCK_MAIN_STALE`, because `workflow/__main__.py` requires `origin/main == base_sha`. This is the expected fail-closed post-squash state, not candidate verification evidence. |

The candidate source audit confirmed all 24 canonical and 22 implementation fingerprint pairs, source-lock SHA-256 `a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e` and source pack count 364. The nested historical `checkpoint_promotion` object remains 529 bytes with SHA-256 `a4a49b0e58c2344bc5b3a5c61a319ab9c88f90af7da0f0d9ef2434e4cb939bcb`. The read-back left `docs/Checkpoint.md` unchanged, and issues #12/#13 remain OPEN.

## TESTS AND DELIVERABLES

- `py -3.12 -m workflow verify`
- `py -3.12 -m unittest tests.test_workflow_adversarial.ContextLockLifecycleTests.test_checkpoint_successor_fingerprint_metadata_is_bound -v`
- `py -3.12 scripts/validate_sources.py`
- `py -3.12 scripts/security/scan_repository.py`
- `git diff --check`, JSON parse, exact-base fingerprint comparison, and byte-level historical-object comparison.
- Exact-SHA GitHub CI/scanners, independent review, protected squash merge/read-back only if every gate passes.
- Evidence Bundle with base/head/tree, changed paths, fingerprint and preservation proofs, commands/results, CI, independent review, GitHub rules and read-back.

## REVIEW FORMAT

Report `APPROVED`, `CORRECTION REQUIRED`, or `BLOCKED`; cite exact base/head/tree, AC01–AC07, each fingerprint-map result, historical-object digest, tests, CI, independent review, branch-protection/read-back evidence, and remaining operational gates.

## STOP CONDITION

Stop if origin/base/tree move unexpectedly, any fingerprint differs, the historical object or any scope-excluded file changes, issue state changes, a required check fails, review is missing, or GitHub protection cannot be satisfied without bypass. Preserve #12/#13 as OPEN and the operational checkpoint as-is.
