"""Render Paperclip portability files for a synthetic existing-company rehearsal."""
import json

from .core import ROOT, canonical_bytes, read_json, require, safe_path, sha256
from .paperclip_provision import BLOCKING_GATES, preview_candidates
from .reconcile import synthetic_bindings


PAPERCLIP_IMAGE = (
    "ghcr.io/paperclipai/paperclip:2026.1117.0@"
    "sha256:bdf38d10544dc6c831e16dc027f23ad586353ef3be1a1b2c6979e63b956aceb1"
)
PAPERCLIP_SOURCE = "c0f132898d2a2677312d8c72096187b27a3d9a38"
MODEL_ADAPTERS = frozenset({"claude_local", "codex_local", "gemini_local", "opencode_local"})


def pinned_paperclip(adapter_id):
    require(adapter_id in MODEL_ADAPTERS, "PAPERCLIP_ADAPTER_MODEL_FIELD_UNVERIFIED")
    image_lock = read_json(safe_path(ROOT, "deploy/image-lock.json"), ROOT)
    require(image_lock["paperclip"]["image"] == PAPERCLIP_IMAGE, "PAPERCLIP_IMAGE_PIN_CHANGED")
    return {"image": PAPERCLIP_IMAGE, "source_revision": PAPERCLIP_SOURCE}


def _agent_files(missing_agents, bindings, adapter_id, model_id):
    if not missing_agents:
        return {}

    files = {
        "COMPANY.md": (
            '---\nkind: "company"\nname: "NexLabs Synthetic Rehearsal"\n'
            'slug: "nexlabs-synthetic-rehearsal"\n---\n\nSynthetic identity fixtures.\n'
        ),
    }
    extension = ['schema: "paperclip/v1"', "schemaVersion: 7", "agents:"]
    for agent in missing_agents:
        canonical_id = agent["canonical_id"]
        slug = canonical_id.lower()
        manager = agent["reports_to"]
        frontmatter = [
            "---",
            'kind: "agent"',
            f"name: {json.dumps(canonical_id)}",
            f"slug: {json.dumps(slug)}",
            f"title: {json.dumps(agent['role'])}",
            'role: "agent"',
        ]
        extension.append(f"  {slug}:")
        if manager in bindings:
            extension.append(f"    reportsToExistingAgentSlug: {json.dumps(bindings[manager])}")
        else:
            frontmatter.append(f"reportsTo: {json.dumps(manager.lower())}")
        files[f"agents/{slug}/AGENTS.md"] = "\n".join(
            [*frontmatter, "---", "", "Synthetic instructions for identity review.", ""]
        )
        extension.extend([
            "    adapter:",
            f"      type: {json.dumps(adapter_id)}",
            "      config:",
            f"        model: {json.dumps(model_id)}",
            "    runtime:",
            "      heartbeat:",
            "        enabled: false",
            "    budgetMonthlyCents: 0",
        ])
    files[".paperclip.yaml"] = "\n".join(extension) + "\n"
    return files


def compile_import_rehearsal(inventory, adapter_id, model_id):
    """Bind a portable file set to the catalog, runtime pin and synthetic bindings."""
    preview = preview_candidates(adapter_id, model_id)
    paperclip = pinned_paperclip(adapter_id)

    catalog_ids = [agent["canonical_id"] for agent in preview["agents"]]
    bindings = synthetic_bindings(inventory, catalog_ids)
    missing = [agent for agent in preview["agents"] if agent["canonical_id"] not in bindings]
    files = _agent_files(missing, bindings, adapter_id, model_id)
    return {
        "schema": "nexlabs.paperclip-import-rehearsal.v1",
        "mode": "SYNTHETIC_REHEARSAL_ONLY",
        "apply_allowed": False,
        "paperclip": paperclip,
        "candidate_sha256": preview["candidate_sha256"],
        "selection": preview["selection"],
        "preserved_bindings": bindings,
        "planned_creates": [agent["canonical_id"] for agent in missing],
        "required_collision_strategy": "skip",
        "required_pause_automations": True,
        "known_native_create_grants": ["tasks:assign"],
        "blocking_gates": list(BLOCKING_GATES),
        "portable_files": files,
        "portable_files_sha256": sha256(canonical_bytes(files)),
    }
