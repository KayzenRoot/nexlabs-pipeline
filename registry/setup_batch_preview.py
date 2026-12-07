"""Preview a bounded setup batch from a supplied Paperclip inventory."""

from uuid import UUID, uuid5

from .core import CEO, RegistryError, canonical_bytes, require, sha256
from .import_rehearsal import pinned_paperclip
from .paperclip_provision import preview_candidates


INVENTORY_SCHEMA = "nexlabs.paperclip-setup-inventory.v1"
PREVIEW_SCHEMA = "nexlabs.paperclip-setup-batch-preview.v1"


def _inventory_uuid(value):
    require(isinstance(value, str) and len(value) == 36, "INVALID_INVENTORY_UUID")
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise RegistryError("INVALID_INVENTORY_UUID") from exc
    require(parsed.int != 0 and str(parsed) == value, "INVALID_INVENTORY_UUID")
    return parsed


def _existing_bindings(rows, catalog):
    require(isinstance(rows, list) and len(rows) <= len(catalog), "INVALID_INVENTORY_SIZE")
    bindings = {}
    runtime_ids = set()
    for row in rows:
        require(isinstance(row, dict)
                and set(row) == {"canonical_id", "runtime_id", "reports_to_id", "status"},
                "INVALID_INVENTORY_ROW")
        canonical_id = row["canonical_id"]
        require(isinstance(canonical_id, str) and canonical_id in catalog, "UNKNOWN_CATALOG_ID")
        runtime_id = str(_inventory_uuid(row["runtime_id"]))
        require(canonical_id not in bindings and runtime_id not in runtime_ids, "AMBIGUOUS_INVENTORY")
        require(row["status"] == "paused", "EXISTING_AGENT_NOT_PAUSED")
        bindings[canonical_id] = dict(row)
        runtime_ids.add(runtime_id)

    require(CEO in bindings, "EXISTING_ZEUS_REQUIRED")
    for canonical_id, row in bindings.items():
        manager = catalog[canonical_id]["reports_to"]
        require(manager is None or manager in bindings, "EXISTING_MANAGER_NOT_BOUND")
        expected = None if manager is None else bindings[manager]["runtime_id"]
        require(row["reports_to_id"] == expected, "EXISTING_MANAGER_MISMATCH")
    return bindings


def preview_setup_batch(inventory, adapter_id, model_id, limit):
    """Plan absent identities while retaining all supplied paused bindings."""
    require(type(limit) is int and limit > 0, "INVALID_SETUP_BATCH_LIMIT")
    preview = preview_candidates(adapter_id, model_id)
    catalog = {row["canonical_id"]: row for row in preview["agents"]}
    require(limit < len(catalog), "INVALID_SETUP_BATCH_LIMIT")
    paperclip = pinned_paperclip(adapter_id)
    require(isinstance(inventory, dict)
            and set(inventory) == {"schema", "paperclip", "company_id", "environment", "agents"}
            and inventory["schema"] == INVENTORY_SCHEMA,
            "SETUP_INVENTORY_REQUIRED")
    require(inventory["paperclip"] == paperclip, "PAPERCLIP_INVENTORY_PIN_MISMATCH")
    company = _inventory_uuid(inventory["company_id"])
    environment = inventory["environment"]
    require(isinstance(environment, dict)
            and set(environment) == {"id", "driver", "requires_plugin_preparation"}
            and environment["driver"] == "local"
            and environment["requires_plugin_preparation"] is False,
            "LOCAL_ENVIRONMENT_REQUIRED")
    if environment["id"] is not None:
        _inventory_uuid(environment["id"])

    existing = _existing_bindings(inventory["agents"], catalog)
    pending = [canonical_id for canonical_id in catalog if canonical_id not in existing]
    effective_ids = {canonical_id: row["runtime_id"] for canonical_id, row in existing.items()}
    for canonical_id in pending:
        effective_ids[canonical_id] = str(uuid5(company, "nexlabs:paperclip:setup:v1:" + canonical_id))
    require(len(set(effective_ids.values())) == len(catalog), "SETUP_ID_COLLISION")

    batch = []
    available = set(existing)
    for canonical_id in pending[:limit]:
        manager = catalog[canonical_id]["reports_to"]
        require(manager in available, "BATCH_MANAGER_NOT_AVAILABLE")
        batch.append({
            "canonical_id": canonical_id,
            "planned_setup_id": effective_ids[canonical_id],
            "reports_to_id": effective_ids[manager],
            "desired_status": "paused",
        })
        available.add(canonical_id)

    preserved = [existing[canonical_id] for canonical_id in catalog if canonical_id in existing]
    return {
        "schema": PREVIEW_SCHEMA,
        "mode": "OFFLINE_BATCH_PREVIEW_ONLY",
        "apply_allowed": False,
        "runtime_calls": 0,
        "paperclip": paperclip,
        "selection": preview["selection"],
        "company_id": str(company),
        "environment_id": environment["id"],
        "candidate_sha256": preview["candidate_sha256"],
        "inventory_sha256": sha256(canonical_bytes({**inventory, "agents": preserved})),
        "batch_limit": limit,
        "preserved": preserved,
        "batch": batch,
        "remaining_count": len(pending) - len(batch),
    }
