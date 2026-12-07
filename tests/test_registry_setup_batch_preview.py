"""Exercise batch planning against the pinned setup inventory contract."""

import contextlib
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from registry.__main__ import main
from registry.core import CEO, ROOT, RegistryError, canonical_bytes
from registry.paperclip_provision import preview_candidates
from registry.setup_batch_preview import preview_setup_batch


EXAMPLE = "registry/fixtures/paperclip-setup-inventory.json"
ADAPTER = "codex_local"
MODEL = "fixture-model"


def observed(row):
    return {
        "canonical_id": row["canonical_id"],
        "runtime_id": row["planned_setup_id"],
        "reports_to_id": row["reports_to_id"],
        "status": "paused",
    }


class SetupBatchPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
        cls.catalog = preview_candidates(ADAPTER, MODEL)

    def preview(self, inventory=None, limit=104):
        with patch("registry.setup_batch_preview.preview_candidates", return_value=self.catalog):
            return preview_setup_batch(
                self.inventory if inventory is None else inventory, ADAPTER, MODEL, limit,
            )

    def test_cli_previews_a_bounded_paused_batch_offline(self):
        output = io.BytesIO()
        args = ["registry", "preview-setup-batch", EXAMPLE, "--adapter", ADAPTER,
                "--model", MODEL, "--limit", "3"]
        with patch.object(sys, "argv", args), patch("sys.stdout", SimpleNamespace(buffer=output)), \
                patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                patch("subprocess.run", side_effect=AssertionError("process")):
            self.assertEqual(main(), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(output.getvalue(), canonical_bytes(self.preview(limit=3)))
        self.assertEqual(report["paperclip"], self.inventory["paperclip"])
        self.assertEqual(report["candidate_sha256"], self.catalog["candidate_sha256"])
        self.assertEqual(report["company_id"], self.inventory["company_id"])
        self.assertEqual(report["environment_id"], self.inventory["environment"]["id"])
        self.assertEqual(report["selection"], {"adapter_id": ADAPTER, "model_id": MODEL})
        self.assertIs(report["apply_allowed"], False)
        self.assertEqual(report["runtime_calls"], 0)
        self.assertEqual(report["preserved"], self.inventory["agents"])
        self.assertEqual(len(report["batch"]), 3)
        self.assertEqual(report["remaining_count"], 101)

    def test_hierarchy_and_partial_or_complete_readback_preserve_ids(self):
        first = self.preview()
        zeus = self.inventory["agents"][0]
        available = {CEO: zeus["runtime_id"]}
        for identity, planned in zip(self.catalog["agents"][1:], first["batch"], strict=True):
            self.assertEqual(planned["canonical_id"], identity["canonical_id"])
            self.assertEqual(planned["reports_to_id"], available[identity["reports_to"]])
            self.assertEqual(planned["desired_status"], "paused")
            self.assertNotIn(planned["planned_setup_id"], available.values())
            available[planned["canonical_id"]] = planned["planned_setup_id"]

        imported = [zeus, *(observed(row) for row in first["batch"][:12])]
        partial = self.preview({**self.inventory, "agents": imported}, limit=10)
        reordered = self.preview({**self.inventory, "agents": list(reversed(imported))}, limit=10)
        self.assertEqual(partial, reordered)
        self.assertNotEqual(partial["inventory_sha256"], first["inventory_sha256"])
        self.assertEqual(partial["batch"], first["batch"][12:22])
        self.assertEqual(partial["preserved"], imported)
        self.assertEqual(partial["remaining_count"], 82)

        complete = self.preview({
            **self.inventory, "agents": [zeus, *(observed(row) for row in first["batch"])],
        })
        self.assertEqual(len(complete["preserved"]), 105)
        self.assertEqual(complete["batch"], [])
        self.assertEqual(complete["remaining_count"], 0)

    def test_ids_are_company_scoped_and_model_selection_is_not_an_identity(self):
        first = self.preview(limit=1)
        other_selection = preview_setup_batch(self.inventory, "claude_local", "fixture-other", 1)
        self.assertEqual(other_selection["batch"], first["batch"])
        self.assertNotEqual(other_selection["candidate_sha256"], first["candidate_sha256"])
        self.assertEqual(other_selection["selection"], {
            "adapter_id": "claude_local", "model_id": "fixture-other",
        })

        other_company = self.preview({
            **self.inventory, "company_id": "10000000-0000-4000-8000-000000000004",
        }, limit=1)
        self.assertNotEqual(other_company["batch"][0]["planned_setup_id"],
                            first["batch"][0]["planned_setup_id"])

    def test_accepts_implicit_local_environment_with_null_id(self):
        report = self.preview({
            **self.inventory, "environment": {**self.inventory["environment"], "id": None},
        }, limit=1)
        self.assertIsNone(report["environment_id"])

    def test_invalid_artifacts_fail_closed(self):
        zeus = self.inventory["agents"][0]
        batch = self.preview()["batch"]
        existing = observed(batch[0])
        child = next(row for row in batch if row["reports_to_id"] != zeus["runtime_id"])
        cases = [
            ("EXISTING_ZEUS_REQUIRED", {"agents": []}),
            ("AMBIGUOUS_INVENTORY", {"agents": [zeus, zeus]}),
            ("AMBIGUOUS_INVENTORY", {"agents": [zeus, {**existing, "runtime_id": zeus["runtime_id"]}]}),
            ("EXISTING_AGENT_NOT_PAUSED", {"agents": [{**zeus, "status": "idle"}]}),
            ("UNKNOWN_CATALOG_ID", {"agents": [zeus, {**existing, "canonical_id": "OTHER"}]}),
            ("EXISTING_MANAGER_NOT_BOUND", {"agents": [zeus, observed(child)]}),
            ("EXISTING_MANAGER_MISMATCH", {"agents": [zeus, {**existing, "reports_to_id": None}]}),
            ("SETUP_ID_COLLISION", {"agents": [{**zeus, "runtime_id": batch[0]["planned_setup_id"]}]}),
            ("INVALID_INVENTORY_UUID", {"company_id": "example"}),
            ("PAPERCLIP_INVENTORY_PIN_MISMATCH", {"paperclip": {}}),
            ("LOCAL_ENVIRONMENT_REQUIRED", {
                "environment": {**self.inventory["environment"], "requires_plugin_preparation": True},
            }),
        ]
        for reason, delta in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(RegistryError, reason):
                self.preview({**self.inventory, **delta})
        for limit in (0, -1, True, 105):
            with self.subTest(limit=limit), self.assertRaisesRegex(RegistryError, "INVALID_SETUP_BATCH_LIMIT"):
                self.preview(limit=limit)

    def test_cli_rejects_missing_choices_and_path_escapes(self):
        args = ["registry", "preview-setup-batch", "../inventory.json", "--adapter", ADAPTER]
        with patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)
        output = io.BytesIO()
        with patch.object(sys, "argv", [*args, "--model", MODEL, "--limit", "1"]), \
                patch("sys.stdout", SimpleNamespace(buffer=output)), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        self.assertEqual(output.getvalue(), b"")
