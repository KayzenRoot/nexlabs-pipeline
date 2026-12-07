"""Compare an explicit synthetic identity inventory to an offline candidate."""
import re

from .core import CEO, canonical_bytes, require, sha256
from .paperclip_provision import compile_candidates


def reconcile_candidates(inventory, adapter_id, model_id):
    candidate = compile_candidates(adapter_id, model_id)
    catalog_ids = [row["canonical_id"] for row in candidate["agent_candidates"]]
    matches = synthetic_bindings(inventory, catalog_ids)
    return {
        "schema": "nexlabs.synthetic-agent-reconciliation.v1",
        "mode": "OFFLINE_REVIEW_ONLY",
        "selection": candidate["selection"],
        "candidate_sha256": sha256(canonical_bytes(candidate)),
        "apply_allowed": False,
        "matched": [
            {"canonical_id": aid, "fixture_id": matches[aid]}
            for aid in catalog_ids if aid in matches
        ],
        "missing": [aid for aid in catalog_ids if aid not in matches],
    }


def synthetic_bindings(inventory, catalog_ids):
    """Validate the shared fixture format before resolving any manager links."""
    require(isinstance(inventory, dict) and set(inventory) == {"schema", "agents"}
            and inventory["schema"] == "nexlabs.synthetic-agent-inventory.v1",
            "SYNTHETIC_INVENTORY_REQUIRED")
    agents = inventory["agents"]
    require(isinstance(agents, list) and len(agents) <= len(catalog_ids),
            "INVALID_INVENTORY_SIZE")

    matches = {}
    fixture_ids = set()
    for row in agents:
        require(isinstance(row, dict) and set(row) == {"canonical_id", "fixture_id"},
                "INVALID_INVENTORY_ROW")
        canonical_id, fixture_id = row["canonical_id"], row["fixture_id"]
        require(isinstance(canonical_id, str) and canonical_id in catalog_ids,
                "UNKNOWN_CATALOG_ID")
        require(isinstance(fixture_id, str) and re.fullmatch(r"fixture-[1-9][0-9]{0,8}", fixture_id),
                "INVALID_FIXTURE_ID")
        require(canonical_id not in matches and fixture_id not in fixture_ids,
                "AMBIGUOUS_INVENTORY")
        matches[canonical_id] = fixture_id
        fixture_ids.add(fixture_id)

    require(CEO in matches, "EXISTING_ZEUS_REQUIRED")
    return matches
