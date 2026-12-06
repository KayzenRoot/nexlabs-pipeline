"""Compile user-selected agent setup into a local, non-executable candidate.

This module deliberately has no Paperclip transport, process, credential, or
runtime mutation code. A generated candidate is not a Paperclip API payload.
"""
from __future__ import annotations

from .core import CEO, RegistryError, canonical_bytes, provision_plan, require, sha256


SCHEMA = "nexlabs.paperclip-provision-candidate.v1"
BLOCKING_GATES = [
    "ISSUE_12_RECOVERY_ACCEPTED",
    "RUNTIME_IDENTITY_RECONCILIATION",
    "PAPERCLIP_API_VERSION_PIN",
    "MODEL_ADAPTER_RUNTIME_COMPATIBILITY",
    "BOARD_APPROVAL_FLOW_VERIFIED",
    "LEAST_PRIVILEGE_GRANTS",
    "POST_AUTH_BACKUP",
    "C12",
    "EXPLICIT_OWNER_APPROVAL",
]


def _selection(value, error_code):
    require(isinstance(value, str) and 1 <= len(value) <= 256,
            error_code)
    require(value == value.strip() and value.isprintable(), error_code)
    return value


def compile_candidates(adapter_id, model_id):
    """Compile all catalog identities using explicit owner-selected IDs.

    The same selected adapter/model is recorded for each candidate. Neither is
    inferred or defaulted. The CEO identity is marked for reconciliation only;
    no duplicate CEO candidate is created.
    """
    adapter_id = _selection(adapter_id, "ADAPTER_SELECTION_REQUIRED")
    model_id = _selection(model_id, "MODEL_SELECTION_REQUIRED")
    return _compile_candidates(provision_plan(), adapter_id, model_id)


def _compile_candidates(plan, adapter_id, model_id):
    intents = plan.get("agent_intents")
    require(isinstance(intents, list) and len(intents) == 105,
            "AGENT_CATALOG_COUNT_DRIFT")

    candidates = []
    seen = set()
    for intent in intents:
        require(isinstance(intent, dict), "AGENT_INTENT_INVALID")
        canonical_id = intent.get("canonical_id")
        require(isinstance(canonical_id, str) and canonical_id not in seen,
                "AGENT_ID_DUPLICATE_OR_INVALID")
        seen.add(canonical_id)
        candidates.append({
            "canonical_id": canonical_id,
            "operation": "RECONCILE_EXISTING" if canonical_id == CEO
                         else "CREATE_IF_ABSENT",
            "source_lock_sha256": intent["lock_sha256"],
            "runtime_id": None,
            "runtime_match_verified": False,
            "desired_state": {
                "status": "paused",
                "enabled": False,
                "heartbeat_enabled": False,
                "skills": [],
                "tool_grants": [],
                "credential_grants": [],
                "workflows_enabled": False,
                "external_effects": "DENY",
                "max_additional_spend_usd": 0,
            },
        })

    return {
        "schema": SCHEMA,
        "mode": "OFFLINE_CANDIDATE_ONLY",
        "registry_sha256": plan["registry_sha256"],
        "selection": {"adapter_id": adapter_id, "model_id": model_id},
        "candidate_count": len(candidates),
        "native_api_payloads_emitted": 0,
        "runtime_calls": 0,
        "apply_allowed": False,
        "blocking_gates": list(BLOCKING_GATES),
        "agent_candidates": candidates,
    }


def preview_candidates(adapter_id, model_id):
    """Show the candidate identities and reporting lines for offline review."""
    adapter_id = _selection(adapter_id, "ADAPTER_SELECTION_REQUIRED")
    model_id = _selection(model_id, "MODEL_SELECTION_REQUIRED")
    plan = provision_plan()
    candidate = _compile_candidates(plan, adapter_id, model_id)
    rows = [
        {
            "canonical_id": entry["canonical_id"],
            "department": intent["department"],
            "role": intent["role"],
            "reports_to": intent["reports_to"],
            "operation": entry["operation"],
            "desired_status": entry["desired_state"]["status"],
        }
        for intent, entry in zip(plan["agent_intents"], candidate["agent_candidates"], strict=True)
    ]
    return {
        "schema": "nexlabs.paperclip-agent-preview.v1",
        "mode": "OFFLINE_REVIEW_ONLY",
        "selection": candidate["selection"],
        "candidate_count": len(rows),
        "candidate_sha256": sha256(canonical_bytes(candidate)),
        "apply_allowed": False,
        "agents": rows,
    }


def validate_candidate(document, expected_adapter_id, expected_model_id):
    """Recompile against explicit owner choices outside the candidate file."""
    expected_adapter_id = _selection(expected_adapter_id,
                                     "ADAPTER_SELECTION_REQUIRED")
    expected_model_id = _selection(expected_model_id, "MODEL_SELECTION_REQUIRED")
    require(isinstance(document, dict) and document.get("schema") == SCHEMA,
            "CANDIDATE_SCHEMA_INVALID")
    selection = document.get("selection")
    require(isinstance(selection, dict), "CANDIDATE_SELECTION_INVALID")
    require(selection == {"adapter_id": expected_adapter_id,
                          "model_id": expected_model_id},
            "CANDIDATE_SELECTION_MISMATCH")
    expected = compile_candidates(expected_adapter_id, expected_model_id)
    try:
        matches = canonical_bytes(document) == canonical_bytes(expected)
    except (TypeError, ValueError, RecursionError) as exc:
        raise RegistryError("CANDIDATE_CONTENT_MISMATCH") from exc
    require(matches, "CANDIDATE_CONTENT_MISMATCH")
    return True
