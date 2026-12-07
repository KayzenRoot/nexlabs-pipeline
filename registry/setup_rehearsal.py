"""Build an offline fixture for the pinned Paperclip setup-draft contract."""
from uuid import NAMESPACE_URL, uuid5

from .import_rehearsal import pinned_paperclip
from .paperclip_provision import BLOCKING_GATES, preview_candidates
from .reconcile import synthetic_bindings


FIXTURE_COMPANY = uuid5(NAMESPACE_URL, "urn:nexlabs:synthetic:paperclip-setup:company")
FIXTURE_ENVIRONMENT = uuid5(FIXTURE_COMPANY, "environment:local-without-plugin-setup")
ADAPTER_SETTINGS = {
    "codex_local": {"dangerouslyBypassApprovalsAndSandbox": False},
    "claude_local": {"dangerouslySkipPermissions": False},
}


def compile_setup_rehearsal(inventory, adapter_id, model_id):
    """Prepare the missing identities as ordered drafts for a synthetic company."""
    preview = preview_candidates(adapter_id, model_id)
    paperclip = pinned_paperclip(adapter_id)
    ids = {
        row["canonical_id"]: str(uuid5(FIXTURE_COMPANY, "agent:" + row["canonical_id"]))
        for row in preview["agents"]
    }
    bindings = synthetic_bindings(inventory, ids)
    drafts = []
    for row in preview["agents"]:
        canonical_id = row["canonical_id"]
        if canonical_id in bindings:
            continue
        drafts.append({
            "canonical_id": canonical_id,
            "body": {
                "setupId": ids[canonical_id],
                "name": canonical_id,
                "role": "general",
                "title": row["role"],
                "reportsTo": ids[row["reports_to"]],
                "adapterType": adapter_id,
                "runner": "legacy",
                "adapterConfig": {"model": model_id, **ADAPTER_SETTINGS.get(adapter_id, {})},
                "defaultEnvironmentId": str(FIXTURE_ENVIRONMENT),
                "runtimeConfig": {"heartbeat": {"enabled": False}},
                "desiredSkills": [],
                "budgetMonthlyCents": 0,
                "permissions": {
                    "trustPreset": "low_trust_review",
                    "canCreateAgents": False,
                    "canCreateSkills": False,
                },
            },
        })
    return {
        "schema": "nexlabs.paperclip-setup-rehearsal.v1",
        "mode": "SYNTHETIC_REHEARSAL_ONLY",
        "apply_allowed": False,
        "paperclip": paperclip,
        "candidate_sha256": preview["candidate_sha256"],
        "selection": preview["selection"],
        "fixture_company_id": str(FIXTURE_COMPANY),
        "fixture_environment": {
            "id": str(FIXTURE_ENVIRONMENT),
            "driver": "local",
            "requires_plugin_preparation": False,
        },
        "requires_board_actor": True,
        "expected_draft": {
            "status": "paused", "lifecycleState": "paused", "lifecycleHolds": ["setup"], "grants": [],
        },
        "requires_readback_on_retry": True,
        "preserved_bindings": {
            aid: {"fixture_id": label, "agent_id": ids[aid]} for aid, label in bindings.items()
        },
        "drafts": drafts,
        "blocking_gates": list(BLOCKING_GATES),
    }
