# Offline workflow controls | NLE-WF-WO-001

This package is an offline workflow contract, not a dispatcher or runtime.

```sh
python -m workflow verify
python -m workflow c12
```

- `workflow/contracts.py` defines strict events, state transitions, retry decisions and C12.
- `workflow/ledger.py` is a durable SQLite ledger: WAL, full synchronous writes, append-only event triggers, unique event/idempotency, nonces, leases, outbox, DLQ and recovery.
- `workflow/authorization.py` reuses the approved exact-scope security authorization and durable nonce store.
- `workflow/__main__.py` performs a deterministic offline verification with a temporary ledger.

No Paperclip API/DB writes, network, WireGuard, VPS/SSH, secrets, agents, workflows, model calls or external effects exist in this package. All workflows remain DISABLED; C12 dispatch is a contract only. Approval and identity providers remain production gates from the security work order.

## CD-02 additions

```sh
python -m workflow verify
python -m workflow compile
python -m workflow dry-run --workflow NLE-WF-GOV-03 --tenant tenant-1
```

`WorkflowCommands` is the only mutation boundary. It binds security authorization,
approval, durable nonce and the ledger transition in one transaction. Ledger mutation
primitives are private storage methods. Versioned migrations are in `workflow/migrations.py`;
event/run/command schemas are under `workflow/schemas/`; the deterministic 62-workflow
compiler and per-run DAG are in `workflow/compiler.py`. SQLite remains local/offline,
not a production isolation boundary.

## CD-03 additions

`WorkflowCommands` binds the full persisted resource scope (tenant/project/task/workflow/run)
inside the ledger transaction, validates the canonical workflow/version/activation/gate/risk,
uses state-specific action names, and persists approvals only after effective verification.
Recovery is scoped to the authorized workflow/project/task; outbox, flags, DLQ and lease
operations require revision and, where applicable, lease/fencing.

`workflow/outcomes.py` classifies transaction outcomes; `workflow/schema_validation.py`
validates produced event/run/plan documents against the versioned schemas. `compile_run`
emits `nexlabs.workflow-plan.v1`; persisted runs use the expanded `run-v1.json` contract.
SQLite remains local/offline and is not a production isolation boundary.

## INT-PF-01/CD-01 — Context Lock lifecycle

`workflow/context_lock.py` separates four mutually exclusive states, all
fail-closed. `verify`, `compile`, `c12` and `dry-run` keep the strict
PRE_MERGE_CANDIDATE checks and never fall back to an integrated state. CI uses
the explicit `pr` state on GitHub's synthetic merge ref:

```sh
python -m workflow verify
python -m workflow verify --state pr
python -m workflow verify-integrated --attestation <external-evidence.json>
python -m workflow verify-checkpoint --lock <successor-lock.json> \
    --allowlist <authorized-paths.json> [--historical <previous-lock.json>]
```

The `pr` state requires `NLE_WORKFLOW_PR_HEAD_SHA` and
`NLE_WORKFLOW_PR_MERGE_SHA` from the `pull_request` event. It binds the merge
ref's ordered base/head parents and tree to those values. Ordinary PRs still run
the strict candidate Context Lock. A promotion PR must declare the transition
manifest and exact canonical allowlist; it receives pre-merge structural checks,
while `verify-checkpoint` remains the post-squash `origin/main` read-back gate.
GitHub Actions supplies both event values; a local invocation without them
fails closed.

Every `--state pr` command emits the structural trust boundary, including an
ordinary PR that stays on the strict candidate path. A successor lock must
preserve the historical implementation SHA-256, Git blob and reference maps;
canonical blob fingerprints outside the declared allowlist must also match the
historical lock. Both sides of an eligible canonical change and the transition
lock must remain regular `100644` Git blobs in the base, candidate and merge
trees; the post-squash verifier repeats these type and mode checks.

INTEGRATED requires an explicit external attestation anchored to the exact
approved HEAD/tree: a squash commit with the approved tree, one parent equal
to the authorized base, HEAD and `origin/main` at that merge, both historical
fingerprint sets, 364 sources and a clean worktree. The offline verifier
checks Git objects and declared evidence structure only — it does not
authenticate the owner, GitHub or an auditor. CHECKPOINT_PROMOTED requires a
successor lock with its own base and an explicit canonical-path allowlist;
the historical lock stays intact and remains verifiable. No bypass flag,
self-declared state or automatic fallback exists.
