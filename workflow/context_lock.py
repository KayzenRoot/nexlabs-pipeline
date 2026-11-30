"""Lifecycle-aware verification for the NLE-WF-WO-001 Context Lock.

Three mutually exclusive states are supported:

* PRE_MERGE_CANDIDATE - the strict candidate checks used by PR CI. This
  module intentionally does *not* perform them; ``workflow.verify`` keeps
  the existing strict implementation. No flag or JSON field here can turn a
  candidate into an integrated state.
* INTEGRATED - a squash merge with an approved tree and a single authorized
  parent, backed by an explicit external attestation anchored to the exact
  approved HEAD. The offline verifier checks local Git objects and lock
  fingerprints; it does not authenticate the owner, GitHub or the auditor.
* CHECKPOINT_PROMOTED - a canonical successor with an explicit allowlist,
  a new base and re-verifiable fingerprints. The historical lock stays
  intact and remains verifiable in the earlier states.

Every path is fail-closed: missing, ambiguous or unknown evidence rejects.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
from typing import Callable

from security.contracts import require

SOURCE_LOCK_SHA256 = "a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e"
WORK_ORDER = "NLE-WF-WO-001"
ATTESTATION_SCHEMA = "nle-wf-integration-attestation.v1"
ALLOWLIST_SCHEMA = "nle-wf-checkpoint-allowlist.v1"
ATTESTATION_FIELDS = (
    "work_order", "approved_head", "approved_tree", "authorized_base",
    "merge_commit", "merge_tree", "merge_parent", "main_readback",
    "evidence_ref",
)

CANONICAL_PATHS = frozenset({
    ".github/workflows/docs-validation.yml", "docs/Architecture.md",
    "docs/Backlog.md", "docs/Checkpoint.md", "docs/Decisions-Ledger.md",
    "docs/Definition-of-Done.md", "docs/Requirements.md", "docs/Scope.md",
    "docs/Security.md", "docs/decisions-index.json", "locks/source-lock.json",
    "registry/core.py", "scripts/validate_sources.py", "security/approval.py",
    "security/authorization.py", "security/contracts.py", "security/core.py",
    "security/policy.json", "sources/NexLabs_Workflows/README.md",
    "sources/NexLabs_Workflows/VALIDATION.txt",
    "sources/NexLabs_Workflows/catalogo-workflows.md",
    "sources/NexLabs_Workflows/spec.txt",
    "sources/NexLabs_Workflows/summary.json",
    "sources/NexLabs_Workflows/workflows.json",
})
IMPLEMENTATION_PATHS = frozenset({
    ".github/workflows/docs-validation.yml",
    "evidence/NLE-WF-WO-001-CD02-EXECUTION.md",
    "evidence/NLE-WF-WO-001-CD03-EXECUTION.md",
    "tests/test_workflow_adversarial.py", "tests/test_workflow_controls.py",
    "work-orders/NLE-WF-WO-001.md", "workflow/README.md", "workflow/__init__.py",
    "workflow/__main__.py", "workflow/authorization.py", "workflow/commands.py",
    "workflow/compiler.py", "workflow/context_lock.py", "workflow/contracts.py",
    "workflow/ledger.py", "workflow/migrations.py", "workflow/outcomes.py",
    "workflow/schema_validation.py", "workflow/schemas/command-v1.json",
    "workflow/schemas/event-v1.json", "workflow/schemas/plan-v1.json",
    "workflow/schemas/run-v1.json",
})


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(["git", "-C", str(root), *args],
                               capture_output=True, check=False)
    if check:
        require(completed.returncode == 0, "CONTEXT_LOCK_GIT_OBJECT_UNAVAILABLE")
    return completed


def _git_value(root: Path, *args: str) -> str:
    return _git(root, *args).stdout.decode("ascii").strip()


def _git_ok(root: Path, *args: str) -> bool:
    return _git(root, *args, check=False).returncode == 0


def _git_blob(root: Path, ref: str, path: str) -> bytes:
    return _git(root, "show", f"{ref}:{path}").stdout


def _blob_id(root: Path, data: bytes) -> str:
    completed = subprocess.run(["git", "-C", str(root), "hash-object", "--stdin"],
                               input=data, capture_output=True, check=True)
    return completed.stdout.decode("ascii").strip()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require_sha(value: object, label: str) -> str:
    require(isinstance(value, str) and len(value) == 40
            and all(char in "0123456789abcdef" for char in value), label)
    return value


def evidence_path(value: object, label: str) -> Path:
    """Validate an external evidence path supplied on the command line."""
    require(isinstance(value, str) and value and "\x00" not in value, label)
    candidate = Path(value)
    require(".." not in candidate.parts, f"{label}_TRAVERSAL")
    resolved = candidate.resolve()
    require(resolved.is_file() and not resolved.is_symlink(), f"{label}_INVALID")
    return resolved


def _load_json(path: object) -> dict:
    resolved = evidence_path(path, "EVIDENCE_PATH")
    try:
        document = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("CONTEXT_LOCK_EVIDENCE_UNREADABLE") from exc
    require(isinstance(document, dict), "CONTEXT_LOCK_EVIDENCE_INVALID")
    return document


def _verify_lock_shape(document: dict) -> None:
    require(document.get("work_order") == WORK_ORDER, "CONTEXT_LOCK_WORK_ORDER")
    require(document.get("source_pack_files") == 364, "CONTEXT_LOCK_SOURCE_COUNT")
    require(document.get("source_lock_sha256") == SOURCE_LOCK_SHA256,
            "BASELINE_LOCK_DRIFT")
    require(set(document.get("canonical_fingerprints_sha256", {})) == CANONICAL_PATHS,
            "CONTEXT_LOCK_CANONICAL_SET_MISMATCH")
    require(set(document.get("implementation_fingerprints_sha256", {})) == IMPLEMENTATION_PATHS,
            "CONTEXT_LOCK_IMPLEMENTATION_SET_MISMATCH")
    require(set(document.get("canonical_git_blob_fingerprints", {})) == CANONICAL_PATHS
            and set(document.get("implementation_git_blob_fingerprints", {}))
            == IMPLEMENTATION_PATHS, "CONTEXT_LOCK_BLOB_SET_MISMATCH")


def _verify_worktree_clean(root: Path) -> None:
    require(_git(root, "diff", "--quiet", "HEAD", "--", "sources",
                 check=False).returncode == 0, "CONTEXT_LOCK_WORKTREE_SOURCE_DRIFT")
    require(_git(root, "diff", "--quiet", "HEAD", "--",
                 *sorted(CANONICAL_PATHS), check=False).returncode == 0,
            "CONTEXT_LOCK_WORKTREE_CANONICAL_DRIFT")
    require(_git(root, "diff", "--quiet", "HEAD", "--",
                 *sorted(IMPLEMENTATION_PATHS), check=False).returncode == 0,
            "CONTEXT_LOCK_WORKTREE_IMPLEMENTATION_DRIFT")


def _verify_historical_pairs(root: Path, document: dict, implementation_ref: str) -> None:
    """Verify the 364 sources and both historical fingerprint sets."""
    base = _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
    require(_git_ok(root, "merge-base", "--is-ancestor", base, "HEAD"),
            "CONTEXT_LOCK_BASE_NOT_ANCESTOR")
    _verify_worktree_clean(root)
    for relative, expected in document["canonical_fingerprints_sha256"].items():
        data = _git_blob(root, base, relative)
        require(_sha256(data) == expected, "CONTEXT_LOCK_CANONICAL_MISMATCH")
        require(_blob_id(root, data)
                == document["canonical_git_blob_fingerprints"][relative],
                "CONTEXT_LOCK_CANONICAL_BLOB_MISMATCH")
    for relative, expected in document["implementation_fingerprints_sha256"].items():
        data = _git_blob(root, implementation_ref, relative)
        require(_sha256(data) == expected, "CONTEXT_LOCK_IMPLEMENTATION_MISMATCH")
        require(_blob_id(root, data)
                == document["implementation_git_blob_fingerprints"][relative],
                "CONTEXT_LOCK_IMPLEMENTATION_BLOB_MISMATCH")


def verify_integrated(document: dict, root: Path, attestation_path: object,
                      verify_sources: Callable[[], None]) -> dict:
    """Verify a legitimate squash-integrated state; never infer one silently."""
    _verify_lock_shape(document)
    attestation = _load_json(attestation_path)
    require(attestation.get("schema") == ATTESTATION_SCHEMA,
            "INTEGRATION_ATTESTATION_SCHEMA")
    for field in ATTESTATION_FIELDS:
        require(field in attestation and isinstance(attestation[field], str)
                and attestation[field] != "", "INTEGRATION_ATTESTATION_INCOMPLETE")
    require(attestation["work_order"] == WORK_ORDER, "INTEGRATION_ATTESTATION_WORK_ORDER")
    require(attestation["evidence_ref"].startswith("https://github.com/"),
            "INTEGRATION_EVIDENCE_REF_INVALID")

    base = _require_sha(attestation["authorized_base"], "INTEGRATION_BASE_INVALID")
    approved_head = _require_sha(attestation["approved_head"], "INTEGRATION_HEAD_INVALID")
    approved_tree = _require_sha(attestation["approved_tree"], "INTEGRATION_TREE_INVALID")
    merge = _require_sha(attestation["merge_commit"], "INTEGRATION_MERGE_INVALID")
    merge_tree = _require_sha(attestation["merge_tree"], "INTEGRATION_MERGE_TREE_INVALID")
    merge_parent = _require_sha(attestation["merge_parent"], "INTEGRATION_MERGE_PARENT_INVALID")
    require(base == document["base_sha"], "INTEGRATION_BASE_NOT_AUTHORIZED")
    require(_git_ok(root, "cat-file", "-e", f"{approved_head}^{{commit}}"),
            "INTEGRATION_APPROVED_HEAD_MISSING")
    require(_git_ok(root, "cat-file", "-e", f"{merge}^{{commit}}"),
            "INTEGRATION_MERGE_MISSING")
    require(_git_value(root, "rev-parse", f"{approved_head}^{{tree}}") == approved_tree,
            "INTEGRATION_APPROVED_TREE_DIVERGENT")
    require(_git_value(root, "rev-parse", f"{merge}^{{tree}}") == merge_tree
            == approved_tree, "INTEGRATION_MERGE_TREE_DIVERGENT")
    parents = _git_value(root, "rev-list", "--parents", "-n", "1", merge).split()
    require(parents == [merge, merge_parent] and merge_parent == base,
            "INTEGRATION_MERGE_PARENT_INVALID")
    require(_git_value(root, "rev-parse", "HEAD") == merge, "INTEGRATION_HEAD_NOT_MERGE")
    require(_git_value(root, "rev-parse", "refs/remotes/origin/main") == merge
            == attestation["main_readback"], "INTEGRATION_MAIN_READBACK_MISMATCH")
    # A squash commit is intentionally not a descendant of the PR head:
    # provenance comes from the attested approved HEAD/tree plus exact tree
    # and single-parent equality, never from ancestry.
    _verify_historical_pairs(root, document, approved_head)
    verify_sources()
    return {"state": "INTEGRATED", "base": base, "approved_head": approved_head,
            "approved_tree": approved_tree, "merge_commit": merge,
            "evidence_ref": attestation["evidence_ref"]}


def verify_checkpoint(document: dict, historical: dict, root: Path,
                      allowlist_path: object, verify_sources: Callable[[], None]) -> dict:
    """Verify an authorized canonical successor without mutating history."""
    _verify_lock_shape(document)
    _verify_lock_shape(historical)
    allowlist = _load_json(allowlist_path)
    require(allowlist.get("schema") == ALLOWLIST_SCHEMA, "CHECKPOINT_ALLOWLIST_SCHEMA")
    require(allowlist.get("work_order") == WORK_ORDER, "CHECKPOINT_ALLOWLIST_WORK_ORDER")
    paths = allowlist.get("paths")
    require(isinstance(paths, list) and paths and all(
        isinstance(path, str) and path in CANONICAL_PATHS for path in paths),
        "CHECKPOINT_ALLOWLIST_PATHS_INVALID")
    allowed = set(paths)
    base = _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
    head = _git_value(root, "rev-parse", "HEAD")
    parents = _git_value(root, "rev-list", "--parents", "-n", "1", head).split()
    require(parents == [head, base], "CHECKPOINT_BASE_NOT_SINGLE_PARENT")
    require(_git_value(root, "rev-parse", "refs/remotes/origin/main") == head,
            "CHECKPOINT_MAIN_NOT_PROMOTION")
    require(document["source_lock_sha256"] == historical["source_lock_sha256"],
            "CHECKPOINT_SOURCE_LOCK_CHANGED")
    require(document["implementation_fingerprints_sha256"]
            == historical["implementation_fingerprints_sha256"]
            and document["implementation_git_blob_fingerprints"]
            == historical["implementation_git_blob_fingerprints"],
            "CHECKPOINT_IMPLEMENTATION_CHANGED")
    _verify_worktree_clean(root)
    for relative, expected in document["canonical_fingerprints_sha256"].items():
        if relative in allowed:
            data = _git_blob(root, "HEAD", relative)
            require(_sha256(data) == expected,
                    f"CHECKPOINT_CANONICAL_MISMATCH:{relative}")
            require(_blob_id(root, data)
                    == document["canonical_git_blob_fingerprints"][relative],
                    "CHECKPOINT_CANONICAL_BLOB_MISMATCH")
        else:
            require(expected == historical["canonical_fingerprints_sha256"][relative],
                    "CHECKPOINT_CANONICAL_CHANGE_UNAUTHORIZED")
            # Paths in both sets are checked at HEAD by the implementation
            # fingerprints below, exactly as the historical verifier does.
            if relative not in IMPLEMENTATION_PATHS:
                require(_git_blob(root, base, relative)
                        == _git_blob(root, "HEAD", relative),
                        "CHECKPOINT_CANONICAL_CHANGE_UNAUTHORIZED")
    for relative, expected in historical["implementation_fingerprints_sha256"].items():
        require(_sha256(_git_blob(root, "HEAD", relative)) == expected,
                "CHECKPOINT_IMPLEMENTATION_DIVERGENT")
    verify_sources()
    return {"state": "CHECKPOINT_PROMOTED", "base": base, "head": head,
            "allowed_paths": sorted(allowed)}
