# NLE-INFRA-WO-005-QUOTA-GATE-01 — offline quota policy evaluator

**Classification:** NECESSARY offline preparation  
**Risk:** HIGH_ASSURANCE (quota and spend policy; evaluator only)  
**Base:** `21574f99ae5729c67c40c2df461563759ff48dd2` · tree `96d3230aef4c073b02a78c6a316d6c9a961bb9f2`  
**Branch:** `codex/nle-infra-wo-005-quota-gate-01`  
**Parent:** NLE-INFRA-WO-005 / issue #13  
**Mode:** deterministic local evaluation with synthetic fixtures; no dispatch or runtime admission

## OBJECTIVE

Add a small, reusable offline evaluator for the quota policy so missing, mismatched, stale, or near-limit evidence is classified consistently. Its result is advisory policy output only and must never authorize an LLM call, enqueue, provider fallback, or spend.

## CONTEXT

- `docs/Architecture.md` specifies pausing background work at 70%, stopping at 90%, blocking when quota is unknown, and no paid fallback. The 20/10 split has no sufficiently precise semantics in the approved sources and is excluded.
- `workflow/contracts.py` currently carries an optional model ID and an integer quota field; `workflow/commands.py` only validates that integer. The workflow package is explicitly an offline contract, not a dispatcher.
- The queue and lease logic already lives in `workflow/ledger.py`. This increment must not add a second queue or alter persistence.
- Issue #12 is OPEN with operational acceptance still NOT_RUN. Issue #13 remains OPEN; its live execution entry gate is not satisfied. This offline child does not satisfy or bypass either issue.

## SCOPE

- Add a strict versioned quota-evidence schema and a pure evaluator in `workflow/quota.py`.
- Add an explicit `quota-check` CLI command that requires an input file, evaluation timestamp, and freshness limit; it performs no network or process calls and emits only a sanitized decision record.
- Add synthetic boundary, mismatch, unknown, stale/future, invalid, and no-fallback regression coverage.
- Document the evaluator's offline-only limits in `workflow/README.md`.

## OUT OF SCOPE

- Provider adapters, authentication or proof of quota-source provenance, billing checks, live quota reads, model calls, dispatch, queue admission, global concurrency reservation, runtime integration, or claims of readiness under load.
- Changes to the existing queue, leases, migrations, workflow run contract, Paperclip, Docker, WSL, providers, agents, or workflows.
- Backup/restore, issue mutation/closure, checkpoint promotion, deployment, VPS, credentials, real data, external effects, or additional spend.

## FILES AND SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Backlog.md`, `docs/Architecture.md`, `docs/Requirements.md`, `docs/Scope.md`, `docs/Decisions-Ledger.md`, `docs/Security.md`, and `docs/Definition-of-Done.md`.
- `workflow/README.md`, `workflow/contracts.py`, `workflow/commands.py`, `workflow/ledger.py`, `workflow/schema_validation.py`, `workflow/__main__.py`, and the existing workflow tests.
- `locks/source-lock.json` and issue #13, plus issue #12 only for its current state and dependency.

## REQUIREMENTS AND ARCHITECTURE RULES

1. Provider and model selection must be explicit and match the supplied evidence exactly; no default or model/provider substitution is permitted.
2. Unknown, missing, mismatched, malformed, future-dated, expired, or stale quota evidence fails closed. Evaluation time and maximum age are explicit inputs with no defaults.
3. Apply thresholds with integer arithmetic: at 90% or above return STOP; at 70% or above return PAUSE_BACKGROUND; below 70% return CONDITIONAL_ONLY.
4. The evaluator does not authenticate evidence provenance. Every result must state `source_authenticated=false` and `runtime_admission_allowed=false`, including below-threshold results.
5. No fallback provider/model is selected. Every result must state `paid_fallback_allowed=false` and `additional_spend_allowed=false`.
6. Do not infer the meaning of 20/10 from the `70/20/10` note.
7. Keep the implementation pure and local; do not add persistence, network, subprocess, credentials, or provider dependencies.

## CONSTRAINTS

Synthetic fixtures only; offline; US$0. Preserve issue #12/#13 states and all historical locks. A future live quota integration needs a separate authorized Work Order, provider-specific provenance verification, and acceptance of the issue #12 prerequisite before live issue #13 execution.

## ACCEPTANCE CRITERIA

- **AC01:** The schema and evaluator reject missing/implicit selection, unknown fields, invalid types, and provider/model mismatches.
- **AC02:** Unknown, future, stale, expired, or malformed evidence returns a fail-closed reason code without echoing evidence contents.
- **AC03:** Integer boundary cases prove `<70%`, `70%`, `<90%`, `90%`, and over-limit behavior without rounding ambiguity.
- **AC04:** Every output permanently denies runtime admission, provider calls, paid fallback, and additional spend; the evaluator never claims source authentication.
- **AC05:** The `quota-check` command requires all evaluation inputs explicitly, emits deterministic sanitized JSON, and performs no network calls or subprocesses.
- **AC06:** Synthetic regression tests, workflow verification, source validation, security scan, full repository test suite, CI, and independent review pass on the exact candidate HEAD; no production or live-readiness claim is added.
- **AC07:** Issues #12 and #13 stay OPEN and unchanged; no queue/ledger/migration/runtime files are changed.

## TESTS AND DELIVERABLES

- `py -3.12 -m unittest tests.test_workflow_quota -v`
- `py -3.12 -m workflow quota-check --help`
- `py -3.12 -m workflow verify` (candidate lock verification is tracked separately if the canonical workflow lock cannot be reused)
- `py -3.12 scripts/validate_sources.py`
- `py -3.12 scripts/security/scan_repository.py`
- Full repository test suite and required GitHub CI; independent review on exact HEAD.
- Deliver evaluator, schema, CLI, tests, this Work Order, fresh Context Lock, and a draft PR. Do not merge until all repository gates pass; no bypass.

## REVIEW FORMAT

Report base/head/tree, changed paths, AC01–AC07, exact commands/results, CI, independent audit, issue states, limitations, and verdict `APPROVED`, `CORRECTION REQUIRED`, or `BLOCKED`.

## STOP CONDITION

Stop on stale source/context, need for provider/runtime access, uncertain evidence provenance presented as authenticated, any fallback/spend possibility, change to issue #12/#13, edits outside the allowlist, failed checks, or missing independent review. This Work Order cannot release the live gate in issue #13 or close either issue.
