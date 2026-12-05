# NLE-INFRA-WO-004-AGENT-PROVISIONER-01 — explicit model selection for local agent setup

**Classification:** NECESSARY offline preparation
**Risk:** ELEVATED for this offline compiler; any future runtime provisioning remains HIGH_ASSURANCE
**Base:** `2379ca7eddd7b25d59c644ec46e63b1c6193e2c0` · tree `60c58e66065436dc9e23349c161692cb3a7c6cca`
**Branch:** `codex/nle-infra-wo-004-agent-provisioner-01`
**Parent issue:** #13, whose live provisioning entry remains dependent on recovery acceptance in #12
**Mode:** local candidate compilation only; no runtime writes

## OBJECTIVE

Let the owner select the Paperclip adapter and LLM model explicitly and compile a reviewable paused candidate for the complete 105-agent catalog, without a default provider/model or any runtime call. This offline preparation does not claim that agents are installed or bypass issue #12.

## CONTEXT

- NLE-SR-WO-001 produces 105 disabled intentions and explicitly has no live Paperclip API or database integration.
- The current registry leaves `adapter` and `model_id` unresolved. The owner requested the freedom to choose the LLM.
- The existing Zeus identity must be reconciled before any CEO creation. Runtime compatibility and identities are not verified by this offline increment.
- Issue #12 remains open with operational acceptance unproven. Issue #13 says live entry follows #12 recovery acceptance; this Work Order only prepares code and synthetic tests.

## SCOPE

- A pure compiler that requires explicit adapter and model IDs and emits 105 paused candidate records.
- A strict schema, CLI command, deterministic validation and synthetic regression tests.
- Zeus is represented as `RECONCILE_EXISTING`; the candidate cannot create a duplicate.

## OUT OF SCOPE

- Paperclip API or database access; agent create/update/hire/import/enable operations; tasks or heartbeats.
- Default model, provider fallback, setup IDs, approval bypass, runtime grants, skills, credentials, workflows or external effects.
- Docker, WSL, backup/restore, host inspection, issue #12 evidence changes, deploy, VPS or spend.

## FILES AND SOURCES TO READ

- `docs/Checkpoint.md`, `docs/Scope.md`, `docs/Requirements.md`, `docs/Architecture.md`, `docs/Security.md`, `docs/Definition-of-Done.md`, `docs/Decisions-Ledger.md`.
- `work-orders/NLE-SR-WO-001.md`, `work-orders/NLE-INFRA-WO-003-OPS-01.md`, `deploy/local/agents/README.md`.
- `registry/core.py`, `registry/policy.json`, `registry/schemas/provision-plan-v1.json`, `registry/__main__.py`, `tests/test_registry.py`, and source lock.

## REQUIREMENTS AND ARCHITECTURE RULES

1. Adapter and model selection must be explicit, preserved byte-for-byte, and have no default or fallback.
2. Candidate compilation is deterministic and local. Output is not a native API payload; no transport or process invocation exists.
3. Every candidate stays paused, disabled, without heartbeat, skills, grants, workflows or external effects, with additional spend at USD 0.
4. Zeus must be reconciled, never duplicated by this compiler.
5. Runtime identity, model/adapter availability, Paperclip API compatibility, board approval, least-privilege grants, C12, POST_AUTH_BACKUP, issue #12 acceptance and explicit owner approval remain blocking gates.
6. Keep issue #12 and its operational evidence unchanged. Do not advance live issue #13 work before its dependency is accepted.

## CONSTRAINTS

Offline and synthetic only; USD 0. Do not access Paperclip runtime, Docker, WSL, credentials, private data or the network. Do not arm or execute a runtime provisioner.

## ACCEPTANCE CRITERIA

- **AC01:** CLI requires `--adapter` and `--model`; empty, missing, malformed or control-character values fail closed.
- **AC02:** output covers all 105 canonical identities, preserves the owner selection and is byte-deterministic.
- **AC03:** Zeus is reconcile-only; all desired states are paused with no capabilities and USD 0.
- **AC04:** candidate schema and exact recompilation reject unknown or tampered content; validation requires adapter/model choices supplied separately from the artifact and rejects a model-only substitution; output states zero API payloads, zero runtime calls and `apply_allowed=false`.
- **AC05:** synthetic regressions cover selection, control-character rejection in code/schema, determinism, identity, state, tampering and absence of network/process calls.
- **AC06:** no runtime or issue #12 status changes; source validation, registry validation, tests, CI and independent review pass on the exact candidate SHA.

## TESTS AND DELIVERABLES

- `python -m unittest tests.test_registry_paperclip_provision -v`
- `python -m registry verify`
- `python scripts/validate_sources.py`
- `python scripts/security/scan_repository.py`
- Full repository tests and required CI on the PR SHA, followed by independent SHA-bound review.
- Deliver the compiler, schema, CLI, tests, Context Lock and a PR. Keep the PR in draft until all implementation and review evidence is ready.

## REVIEW FORMAT

Report base/head/tree, changed paths, AC01–AC06, exact commands/results, CI, independent audit, unchanged issue #12 state, blockers and verdict `APPROVED`, `CORRECTION REQUIRED` or `BLOCKED`.

## STOP CONDITION

Stop on stale base/source, unexpected runtime access, any network/process side effect, changed issue #12 acceptance, hidden model fallback, enabled capability, spend, failed check, or missing independent review. No runtime provisioning, issue closure or checkpoint promotion is authorized by this Work Order.
