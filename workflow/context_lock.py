"""Lifecycle-aware verification for the NLE-WF-WO-001 Context Lock.

Four mutually exclusive states are supported, all fail-closed:

* PRE_MERGE_CANDIDATE - strict checks used by PR CI, with no fallback.
* CHECKPOINT_PROMOTION_CANDIDATE - pre-merge validation on a GitHub PR merge ref.
* INTEGRATED - a squash merge backed by an explicit external attestation.
* CHECKPOINT_PROMOTED - a canonical successor with an explicit allowlist and
  a verifiable link to its predecessor.

The offline verifier checks local Git objects and declared evidence
structure. It never authenticates the owner, GitHub or an external auditor:
every result carries an explicit ``trust=STRUCTURAL_ONLY`` boundary.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import stat
import subprocess
from typing import Callable

from security.contracts import require

SOURCE_LOCK_SHA256 = "a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e"
WORK_ORDER = "NLE-WF-WO-001"
CONTEXT_LOCK_PATH = "locks/NLE-WF-WO-001-context-lock.json"
ORIGIN_MAIN_REF = "refs/remotes/origin/main"
CHECKPOINT_PROMOTION_KEY = "checkpoint_promotion"
ATTESTATION_SCHEMA = "nle-wf-integration-attestation.v1"
ALLOWLIST_SCHEMA = "nle-wf-checkpoint-allowlist.v1"
ANCHOR_SCHEMA = "nle-wf-historical-anchor.v1"
PROMOTION_CANDIDATE_SCHEMA = "nle-wf-checkpoint-promotion-candidate.v1"
CHECKPOINT_CANDIDATE_MERGE_HEAD_MISMATCH = (
    "CHECKPOINT_CANDIDATE_MERGE_HEAD_MISMATCH")
ATTESTATION_FIELDS = (
    "work_order", "approved_head", "approved_tree", "authorized_base",
    "merge_commit", "merge_tree", "merge_parent", "main_readback",
    "evidence_ref",
)
ALLOWLIST_FIELDS = (
    "work_order", "base_sha", "candidate_sha", "paths",
    "expected_fingerprints_sha256", "expected_git_blob_fingerprints",
)
ANCHOR_FIELDS = ("schema", "work_order", "commit", "path", "sha256", "git_blob_id")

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
# Only these canonical documents may be promoted. Security, CI, policy,
# infrastructure and the 364 sources are never promotion-eligible.
PROMOTION_ELIGIBLE_PATHS = frozenset({
    "docs/Checkpoint.md", "docs/Backlog.md", "docs/Decisions-Ledger.md",
})
TRANSITION_ARTIFACTS = frozenset({CONTEXT_LOCK_PATH})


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


def _require_regular_git_file(root: Path, revision: str, relative: str,
                              error: str) -> None:
    """Require a tracked path to remain a regular, non-executable Git blob."""
    entry = _git_value(root, "ls-tree", revision, "--", relative)
    metadata, separator, path = entry.partition("\t")
    fields = metadata.split()
    require(separator and path == relative and len(fields) == 3
            and fields[0] == "100644" and fields[1] == "blob",
            f"{error}:{relative}")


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


def _is_link_or_reparse(path: Path) -> bool:
    """Inspect the original path, including Windows reparse points."""
    try:
        info = path.lstat()
    except OSError:
        return True
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def evidence_path(value: object, label: str) -> Path:
    """Validate an external evidence path *before* resolving it."""
    require(isinstance(value, str) and value and "\x00" not in value, label)
    candidate = Path(value)
    require(".." not in candidate.parts, f"{label}_TRAVERSAL")
    for component in (candidate, *candidate.parents):
        require(not _is_link_or_reparse(component), f"{label}_LINK")
    try:
        require(candidate.is_file(), f"{label}_INVALID")
        resolved = candidate.resolve()
        require(resolved.is_file() and not _is_link_or_reparse(resolved),
                f"{label}_INVALID")
    except OSError as exc:
        raise ValueError(f"{label}_FILESYSTEM_ERROR") from exc
    return resolved


def _load_json(path: object) -> dict:
    document = json.loads(evidence_path(path, "EVIDENCE_PATH").read_text(
        encoding="utf-8"))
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
    refs = document.get("implementation_fingerprint_refs", {})
    require(isinstance(refs, dict)
            and set(refs).issubset(IMPLEMENTATION_PATHS),
            "CONTEXT_LOCK_IMPLEMENTATION_REFS_INVALID")


def _verify_worktree_clean(root: Path) -> None:
    require(_git(root, "diff", "--quiet", "HEAD", "--", "sources",
                 check=False).returncode == 0, "CONTEXT_LOCK_WORKTREE_SOURCE_DRIFT")
    require(_git(root, "diff", "--quiet", "HEAD", "--",
                 *sorted(CANONICAL_PATHS), check=False).returncode == 0,
            "CONTEXT_LOCK_WORKTREE_CANONICAL_DRIFT")
    require(_git(root, "diff", "--quiet", "HEAD", "--",
                 *sorted(IMPLEMENTATION_PATHS), check=False).returncode == 0,
            "CONTEXT_LOCK_WORKTREE_IMPLEMENTATION_DRIFT")


def resolve_implementation_ref(document: dict, relative: str, default: str,
                        evidence_ref: str = "HEAD") -> str:
    """Resolve the Git revision that actually owns an implementation path."""
    refs = document.get("implementation_fingerprint_refs", {})
    label = refs.get(relative, "CODE_HEAD")
    if label in ("CODE_HEAD", "code_head"):
        return default
    if label in ("FINAL_EVIDENCE_HEAD", "HEAD"):
        return evidence_ref
    return _require_sha(label, "CONTEXT_LOCK_FINGERPRINT_REF_INVALID")


def _verify_historical_pairs(root: Path, document: dict, implementation_ref: str,
                             skip_transition_artifacts: bool = False,
                             canonical_ref: str | None = None,
                             evidence_ref: str = "HEAD",
                             compare_head_implementation: bool = True) -> None:
    base = _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
    require(_git_ok(root, "merge-base", "--is-ancestor", base, "HEAD"),
            "CONTEXT_LOCK_BASE_NOT_ANCESTOR")
    code_head = _require_sha(document.get("head_at_context_capture"),
                             "CONTEXT_LOCK_CODE_HEAD_INVALID")
    require(_git_ok(root, "cat-file", "-e", f"{code_head}^{{commit}}"),
            "CONTEXT_LOCK_CODE_HEAD_MISSING")
    for ref, label in ((implementation_ref, "IMPLEMENTATION_HEAD"),
                       (evidence_ref, "EVIDENCE_HEAD")):
        require(_git_ok(root, "cat-file", "-e", f"{ref}^{{commit}}"),
                f"CONTEXT_LOCK_{label}_INVALID")
    require(_git_ok(root, "merge-base", "--is-ancestor", code_head,
                    implementation_ref),
            "CONTEXT_LOCK_CODE_HEAD_NOT_ANCESTOR")
    require(_git_ok(root, "merge-base", "--is-ancestor", evidence_ref, "HEAD"),
            "CONTEXT_LOCK_EVIDENCE_HEAD_NOT_ANCESTOR")
    expected_tree = document.get("base_tree_sha")
    if expected_tree:
        require(_git_value(root, "rev-parse", f"{base}^{{tree}}")
                == _require_sha(expected_tree, "CONTEXT_LOCK_BASE_TREE_INVALID"),
                "CONTEXT_LOCK_BASE_TREE_MISMATCH")
    _verify_worktree_clean(root)
    canonical_ref = canonical_ref or base
    for relative, expected in document["canonical_fingerprints_sha256"].items():
        if canonical_ref != base and relative in IMPLEMENTATION_PATHS:
            # Dual-set paths keep their base-derived canonical value; their
            # current value is covered by the implementation set.
            continue
        data = _git_blob(root, canonical_ref, relative)
        require(_sha256(data) == expected, f"CONTEXT_LOCK_CANONICAL_MISMATCH:{relative}")
        require(_blob_id(root, data)
                == document["canonical_git_blob_fingerprints"][relative],
                "CONTEXT_LOCK_CANONICAL_BLOB_MISMATCH")
    for relative, expected in document["implementation_fingerprints_sha256"].items():
        if skip_transition_artifacts and relative in TRANSITION_ARTIFACTS:
            continue
        ref = resolve_implementation_ref(document, relative, implementation_ref,
                                 evidence_ref)
        require(_git_ok(root, "cat-file", "-e", f"{ref}^{{commit}}"),
                "CONTEXT_LOCK_IMPLEMENTATION_REF_INVALID")
        ref_label = document.get("implementation_fingerprint_refs", {}).get(
            relative, "CODE_HEAD")
        reference_head = (evidence_ref if ref_label in ("FINAL_EVIDENCE_HEAD", "HEAD")
                          else implementation_ref)
        require(_git_ok(root, "merge-base", "--is-ancestor", ref, reference_head),
                "CONTEXT_LOCK_IMPLEMENTATION_REF_NOT_ANCESTOR")
        data = _git_blob(root, ref, relative)
        require(_sha256(data) == expected, f"CONTEXT_LOCK_IMPLEMENTATION_MISMATCH:{relative}")
        require(_blob_id(root, data)
                == document["implementation_git_blob_fingerprints"][relative],
                "CONTEXT_LOCK_IMPLEMENTATION_BLOB_MISMATCH")
        if compare_head_implementation:
            head_data = _git_blob(root, "HEAD", relative)
            require(_sha256(head_data) == expected,
                    f"CONTEXT_LOCK_IMPLEMENTATION_HEAD_MISMATCH:{relative}")
            require(_blob_id(root, head_data)
                    == document["implementation_git_blob_fingerprints"][relative],
                    "CONTEXT_LOCK_IMPLEMENTATION_HEAD_BLOB_MISMATCH")


def verify_integrated(document: dict, root: Path, attestation_path: object,
                      verify_sources: Callable[[], None]) -> dict:
    """Verify a legitimate squash-integrated state, structurally only."""
    _verify_lock_shape(document)
    attestation = _load_json(attestation_path)
    require(attestation.get("schema") == ATTESTATION_SCHEMA,
            "INTEGRATION_ATTESTATION_SCHEMA")
    for field in ATTESTATION_FIELDS:
        require(field in attestation and isinstance(attestation[field], str)
                and attestation[field] != "", "INTEGRATION_ATTESTATION_INCOMPLETE")
    require(attestation["work_order"] == WORK_ORDER, "INTEGRATION_ATTESTATION_WORK_ORDER")
    base = _require_sha(attestation["authorized_base"], "INTEGRATION_BASE_INVALID")
    approved_head = _require_sha(attestation["approved_head"], "INTEGRATION_HEAD_INVALID")
    approved_tree = _require_sha(attestation["approved_tree"], "INTEGRATION_TREE_INVALID")
    merge = _require_sha(attestation["merge_commit"], "INTEGRATION_MERGE_INVALID")
    merge_tree = _require_sha(attestation["merge_tree"], "INTEGRATION_MERGE_TREE_INVALID")
    merge_parent = _require_sha(attestation["merge_parent"], "INTEGRATION_MERGE_PARENT_INVALID")
    require(base == document["base_sha"], "INTEGRATION_BASE_NOT_AUTHORIZED")
    require(_git_ok(root, "merge-base", "--is-ancestor", base, approved_head),
            "INTEGRATION_APPROVED_HEAD_BASE_MISMATCH")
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
    require(_git_value(root, "rev-parse", ORIGIN_MAIN_REF) == merge,
            "INTEGRATION_MAIN_READBACK_MISMATCH")
    _verify_historical_pairs(root, document, approved_head, evidence_ref="HEAD")
    for relative, expected in document["canonical_fingerprints_sha256"].items():
        if relative not in IMPLEMENTATION_PATHS:
            require(_sha256(_git_blob(root, "HEAD", relative)) == expected,
                    "INTEGRATION_CANONICAL_DOC_DIVERGENT")
    verify_sources()
    return {"state": "INTEGRATED", "base": base, "approved_head": approved_head,
            "approved_tree": approved_tree, "merge_commit": merge,
            "evidence_ref": attestation["evidence_ref"],
            "trust": "STRUCTURAL_ONLY", "external_approval_verified": False}


def _verify_anchor_document(root: Path, anchor: dict, historical: dict,
                            successor_base: str) -> str:
    """Bind a historical lock to a real, already validated Git revision."""
    require(anchor.get("schema") == ANCHOR_SCHEMA, "CHAIN_ANCHOR_SCHEMA")
    for field in ANCHOR_FIELDS:
        require(field in anchor, "CHAIN_ANCHOR_INCOMPLETE")
    require(anchor["work_order"] == WORK_ORDER, "CHAIN_ANCHOR_WORK_ORDER")
    commit = _require_sha(anchor["commit"], "CHAIN_ANCHOR_COMMIT_INVALID")
    require(_git_ok(root, "cat-file", "-e", f"{commit}^{{commit}}"),
            "CHAIN_ANCHOR_COMMIT_MISSING")
    require(_git_ok(root, "merge-base", "--is-ancestor", commit, "HEAD"),
            "CHAIN_ANCHOR_NOT_ANCESTOR")
    path = anchor["path"]
    require(path == CONTEXT_LOCK_PATH and isinstance(path, str),
            "CHAIN_ANCHOR_PATH_INVALID")
    data = _git_blob(root, commit, path)
    require(_sha256(data) == anchor["sha256"]
            and _blob_id(root, data) == anchor["git_blob_id"],
            "CHAIN_ANCHOR_FINGERPRINT_MISMATCH")
    require(json.loads(data.decode("utf-8")) == historical,
            "CHAIN_ANCHOR_DOCUMENT_MISMATCH")
    require(commit == successor_base, "CHAIN_PREDECESSOR_MISMATCH")
    parent = _git_value(root, "rev-list", "--parents", "-n", "1", commit).split()
    require(len(parent) == 2 and parent[1] == historical["base_sha"],
            "CHAIN_DOCUMENTAL_LINK_INVALID")
    return commit


def _verify_anchor(root: Path, anchor_path: object, historical: dict,
                   successor_base: str) -> str:
    return _verify_anchor_document(root, _load_json(anchor_path), historical,
                                   successor_base)


def _git_delta(root: Path, base: str, head: str) -> list[tuple[str, str]]:
    output = _git(root, "diff", "--no-renames", "--name-status", base, head).stdout
    result = []
    for line in output.decode("utf-8").splitlines():
        parts = line.split("\t")
        require(len(parts) == 2 and parts[0] in {"A", "M", "D"},
                "CHECKPOINT_DELTA_AMBIGUOUS")
        status, path = parts
        require(path and ".." not in Path(path).parts and not Path(path).is_absolute(),
                "CHECKPOINT_DELTA_PATH_INVALID")
        result.append((status, path))
    return result


def _checkpoint_allowlist(root: Path, allowlist_path: object, base: str,
                          head: str) -> tuple[dict, set[str]]:
    allowlist = _load_json(allowlist_path)
    require(allowlist.get("schema") == ALLOWLIST_SCHEMA, "CHECKPOINT_ALLOWLIST_SCHEMA")
    for field in ALLOWLIST_FIELDS:
        require(field in allowlist, "CHECKPOINT_ALLOWLIST_INCOMPLETE")
    require(allowlist["work_order"] == WORK_ORDER, "CHECKPOINT_ALLOWLIST_WORK_ORDER")
    paths = allowlist["paths"]
    require(isinstance(paths, list) and paths
            and all(isinstance(path, str) and path in PROMOTION_ELIGIBLE_PATHS
                    for path in paths), "CHECKPOINT_ALLOWLIST_PATHS_INVALID")
    candidate = _require_sha(allowlist["candidate_sha"], "CHECKPOINT_CANDIDATE_INVALID")
    require(base == _require_sha(allowlist["base_sha"], "CHECKPOINT_BASE_INVALID"),
            "CHECKPOINT_ALLOWLIST_BASE_MISMATCH")
    parents = _git_value(root, "rev-list", "--parents", "-n", "1", head).split()
    require(parents == [head, base] and candidate == head,
            "CHECKPOINT_CANDIDATE_MISMATCH")
    return allowlist, set(paths)


def _checkpoint_fingerprints(document: dict, historical: dict, root: Path,
                             allowlist: dict, allowed: set[str], base: str,
                             evidence_ref: str) -> None:
    require(document["source_lock_sha256"] == historical["source_lock_sha256"],
            "CHECKPOINT_SOURCE_LOCK_CHANGED")
    require(document["implementation_fingerprints_sha256"]
            == historical["implementation_fingerprints_sha256"],
            "CHECKPOINT_IMPLEMENTATION_CHANGED")
    require(document["implementation_git_blob_fingerprints"]
            == historical["implementation_git_blob_fingerprints"],
            "CHECKPOINT_IMPLEMENTATION_BLOB_METADATA_CHANGED")
    require(document.get("implementation_fingerprint_refs", {})
            == historical.get("implementation_fingerprint_refs", {}),
            "CHECKPOINT_IMPLEMENTATION_REFS_CHANGED")
    _verify_worktree_clean(root)
    for relative, expected in document["canonical_fingerprints_sha256"].items():
        if relative in allowed:
            blob_expected = allowlist["expected_git_blob_fingerprints"].get(relative)
            sha_expected = allowlist["expected_fingerprints_sha256"].get(relative)
            require(sha_expected == expected and blob_expected
                    == document["canonical_git_blob_fingerprints"][relative],
                    "CHECKPOINT_ALLOWLIST_FINGERPRINT_MISMATCH")
            data = _git_blob(root, "HEAD", relative)
            require(_sha256(data) == expected
                    and _blob_id(root, data) == blob_expected,
                    f"CHECKPOINT_CANONICAL_MISMATCH:{relative}")
        else:
            require(expected == historical["canonical_fingerprints_sha256"][relative],
                    "CHECKPOINT_CANONICAL_CHANGE_UNAUTHORIZED")
            require(document["canonical_git_blob_fingerprints"][relative]
                    == historical["canonical_git_blob_fingerprints"][relative],
                    "CHECKPOINT_CANONICAL_BLOB_METADATA_CHANGED")
            if relative not in IMPLEMENTATION_PATHS:
                require(_git_blob(root, base, relative)
                        == _git_blob(root, "HEAD", relative),
                        "CHECKPOINT_CANONICAL_CHANGE_UNAUTHORIZED")
    for relative, expected in historical["implementation_fingerprints_sha256"].items():
        if relative in TRANSITION_ARTIFACTS:
            continue
        ref = resolve_implementation_ref(historical, relative,
                                 historical["head_at_context_capture"],
                                 evidence_ref)
        ref_data = _git_blob(root, ref, relative)
        require(_sha256(ref_data) == expected,
                "CHECKPOINT_IMPLEMENTATION_DIVERGENT")
        require(_blob_id(root, ref_data)
                == historical["implementation_git_blob_fingerprints"][relative],
                "CHECKPOINT_IMPLEMENTATION_BLOB_DIVERGENT")
        head_data = _git_blob(root, "HEAD", relative)
        require(_sha256(head_data) == expected,
                f"CHECKPOINT_IMPLEMENTATION_HEAD_MISMATCH:{relative}")
        require(_blob_id(root, head_data)
                == historical["implementation_git_blob_fingerprints"][relative],
                "CHECKPOINT_IMPLEMENTATION_HEAD_BLOB_MISMATCH")


def verify_checkpoint(document: dict, historical: dict, root: Path,
                      allowlist_path: object, verify_sources: Callable[[], None],
                      anchor_path: object | None = None) -> dict:
    """Verify an authorized canonical successor without mutating history."""
    _verify_lock_shape(document)
    _verify_lock_shape(historical)
    base = _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
    head = _git_value(root, "rev-parse", "HEAD")
    allowlist, allowed = _checkpoint_allowlist(root, allowlist_path, base, head)
    _require_regular_git_file(root, base, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    _require_regular_git_file(root, head, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    for relative in allowed:
        _require_regular_git_file(root, base, relative,
                                  "CHECKPOINT_PROMOTION_PATH_TYPE_INVALID")
        _require_regular_git_file(root, head, relative,
                                  "CHECKPOINT_PROMOTION_PATH_TYPE_INVALID")
    require(_git_value(root, "rev-parse", ORIGIN_MAIN_REF) == head,
            "CHECKPOINT_MAIN_NOT_PROMOTION")
    if anchor_path is not None:
        anchor_commit = _verify_anchor(root, anchor_path, historical, base)
    else:
        current = _git_blob(root, base, CONTEXT_LOCK_PATH)
        require(json.loads(current.decode("utf-8")) == historical,
                "CHAIN_IMPLICIT_ANCHOR_INVALID")
        anchor_commit = head
    _verify_historical_pairs(root, historical,
                             historical["head_at_context_capture"],
                             skip_transition_artifacts=True,
                             canonical_ref=(anchor_commit if anchor_path is not None
                                            else historical["base_sha"]),
                             evidence_ref=(anchor_commit if anchor_path is not None
                                           else "HEAD"),
                             compare_head_implementation=False)
    delta = _git_delta(root, base, head)
    changed = {path for _status, path in delta}
    for _status, path in delta:
        require(path in allowed or path in TRANSITION_ARTIFACTS,
                f"CHECKPOINT_DELTA_OUT_OF_SCOPE:{path}")
    require(allowed == {path for path in changed if path not in TRANSITION_ARTIFACTS},
            "CHECKPOINT_ALLOWLIST_DELTA_MISMATCH")
    require(set(allowlist["expected_fingerprints_sha256"]) == allowed
            and set(allowlist["expected_git_blob_fingerprints"]) == allowed,
            "CHECKPOINT_ALLOWLIST_FINGERPRINT_SET_MISMATCH")
    artifact_ref = "HEAD"
    committed = _git_blob(root, artifact_ref, CONTEXT_LOCK_PATH)
    require(json.loads(committed.decode("utf-8")) == document,
            "CHECKPOINT_SUCCESSOR_ARTIFACT_MISMATCH")
    _require_regular_git_file(root, artifact_ref, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    _checkpoint_fingerprints(document, historical, root, allowlist, allowed,
                             base, artifact_ref)
    verify_sources()
    return {"state": "CHECKPOINT_PROMOTED", "base": base, "head": head,
            "anchor_commit": anchor_commit, "allowed_paths": sorted(allowed),
            "trust": "STRUCTURAL_ONLY", "external_approval_verified": False}


def verify_checkpoint_candidate(document: dict, historical: dict, root: Path,
                                candidate_head: object, merge_ref: object,
                                verify_sources: Callable[[], None]) -> dict:
    """Preflight a checkpoint successor in a protected GitHub PR merge ref.

    GitHub's PR merge ref has two parents (base and PR head); the final squash
    read-back remains the responsibility of ``verify_checkpoint`` after merge.
    """
    _verify_lock_shape(document)
    _verify_lock_shape(historical)
    base = _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
    candidate = _require_sha(candidate_head, "CHECKPOINT_PR_HEAD_INVALID")
    merge = _require_sha(merge_ref, "CHECKPOINT_PR_MERGE_INVALID")
    require(base == _git_value(root, "rev-parse", ORIGIN_MAIN_REF),
            "CHECKPOINT_CANDIDATE_BASE_MISMATCH")
    require(merge == _git_value(root, "rev-parse", "HEAD"),
            CHECKPOINT_CANDIDATE_MERGE_HEAD_MISMATCH)
    for revision, error in ((base, "CHECKPOINT_CANDIDATE_BASE_MISSING"),
                            (candidate, "CHECKPOINT_PR_HEAD_MISSING"),
                            (merge, "CHECKPOINT_PR_MERGE_MISSING")):
        require(_git_ok(root, "cat-file", "-e", f"{revision}^{{commit}}"), error)
    require(_git_ok(root, "merge-base", "--is-ancestor", base, candidate),
            "CHECKPOINT_CANDIDATE_BASE_NOT_ANCESTOR")
    parents = _git_value(root, "rev-list", "--parents", "-n", "1", merge).split()
    require(parents == [merge, base, candidate],
            "CHECKPOINT_PR_MERGE_PARENTS_INVALID")
    candidate_tree = _git_value(root, "rev-parse", f"{candidate}^{{tree}}")
    merge_tree = _git_value(root, "rev-parse", f"{merge}^{{tree}}")
    require(candidate_tree == merge_tree, "CHECKPOINT_PR_MERGE_TREE_MISMATCH")
    require(base == _require_sha(document.get("base_sha"), "CONTEXT_LOCK_BASE_INVALID")
            and _git_value(root, "rev-parse", f"{base}^{{tree}}")
            == document.get("base_tree_sha"), "CHECKPOINT_CANDIDATE_BASE_TREE_MISMATCH")

    manifest = document.get(CHECKPOINT_PROMOTION_KEY)
    require(isinstance(manifest, dict)
            and manifest.get("schema") == PROMOTION_CANDIDATE_SCHEMA,
            "CHECKPOINT_PROMOTION_MANIFEST_INVALID")
    require(manifest.get("base_sha") == base,
            "CHECKPOINT_PROMOTION_MANIFEST_BASE_MISMATCH")
    paths = manifest.get("paths")
    require(isinstance(paths, list) and paths
            and all(isinstance(path, str) and path in PROMOTION_ELIGIBLE_PATHS
                    for path in paths)
            and paths == sorted(set(paths)),
            "CHECKPOINT_PROMOTION_ALLOWLIST_INVALID")
    anchor = manifest.get("anchor")
    require(isinstance(anchor, dict), "CHECKPOINT_PROMOTION_ANCHOR_INVALID")
    anchor_commit = _verify_anchor_document(root, anchor, historical, base)

    historical_bytes = _git_blob(root, base, CONTEXT_LOCK_PATH)
    require(json.loads(historical_bytes.decode("utf-8")) == historical,
            "CHECKPOINT_HISTORICAL_LOCK_MISMATCH")
    delta = _git_delta(root, base, candidate)
    changed = {path for _status, path in delta}
    require(delta and all(status == "M" for status, _path in delta),
            "CHECKPOINT_CANDIDATE_DELTA_INVALID")
    allowed = set(paths)
    for _status, path in delta:
        require(path in allowed or path in TRANSITION_ARTIFACTS,
                f"CHECKPOINT_DELTA_OUT_OF_SCOPE:{path}")
    require(CONTEXT_LOCK_PATH in changed,
            "CHECKPOINT_SUCCESSOR_ARTIFACT_MISSING")
    require(allowed == changed - TRANSITION_ARTIFACTS,
            "CHECKPOINT_ALLOWLIST_DELTA_MISMATCH")
    for relative in allowed:
        for revision in (base, candidate, merge):
            _require_regular_git_file(root, revision, relative,
                                      "CHECKPOINT_PROMOTION_PATH_TYPE_INVALID")
    _require_regular_git_file(root, base, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    _require_regular_git_file(root, candidate, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    _require_regular_git_file(root, merge, CONTEXT_LOCK_PATH,
                              "CHECKPOINT_TRANSITION_ARTIFACT_MODE_INVALID")
    require(document["source_lock_sha256"] == historical["source_lock_sha256"],
            "CHECKPOINT_SOURCE_LOCK_CHANGED")

    committed = _git_blob(root, merge, CONTEXT_LOCK_PATH)
    require(json.loads(committed.decode("utf-8")) == document,
            "CHECKPOINT_SUCCESSOR_ARTIFACT_MISMATCH")
    _verify_worktree_clean(root)
    _verify_historical_pairs(
        root, historical, historical["head_at_context_capture"],
        skip_transition_artifacts=True, canonical_ref=base, evidence_ref=base,
        compare_head_implementation=False)

    allowlist = {
        "schema": ALLOWLIST_SCHEMA,
        "work_order": WORK_ORDER,
        "base_sha": base,
        "candidate_sha": candidate,
        "paths": paths,
        "expected_fingerprints_sha256": {
            path: document["canonical_fingerprints_sha256"][path]
            for path in paths
        },
        "expected_git_blob_fingerprints": {
            path: document["canonical_git_blob_fingerprints"][path]
            for path in paths
        },
    }
    _checkpoint_fingerprints(document, historical, root, allowlist, allowed,
                             base, merge)
    verify_sources()
    return {"state": "CHECKPOINT_PROMOTION_CANDIDATE", "base": base,
            "candidate_head": candidate, "merge_ref": merge,
            "anchor_commit": anchor_commit, "allowed_paths": sorted(allowed),
            "trust": "STRUCTURAL_ONLY", "external_approval_verified": False}
