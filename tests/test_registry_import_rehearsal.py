"""Regressions for the pinned Paperclip portability rehearsal."""
import contextlib
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from registry.__main__ import main
from registry.core import CEO, ROOT, RegistryError, canonical_bytes, sha256
from registry.import_rehearsal import PAPERCLIP_IMAGE, PAPERCLIP_SOURCE, compile_import_rehearsal
from registry.paperclip_provision import preview_candidates


EXAMPLE = "registry/fixtures/zeus-only.json"
ADAPTER = "codex_local"
MODEL = 'fixture/model "quoted" # preview'


class PaperclipImportRehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.preview = preview_candidates(ADAPTER, MODEL)
        cls.inventory = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))

    def compile(self, inventory=None, adapter_id=ADAPTER):
        if inventory is None:
            inventory = self.inventory
        with patch("registry.import_rehearsal.preview_candidates", return_value=self.preview):
            return compile_import_rehearsal(inventory, adapter_id, MODEL)

    def test_cli_preserves_selection_and_renders_only_missing_agents(self):
        output = io.BytesIO()
        args = ["registry", "rehearse-import", EXAMPLE, "--adapter", ADAPTER, "--model", MODEL]
        with patch.object(sys, "argv", args), patch("sys.stdout", SimpleNamespace(buffer=output)), \
                patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                patch("subprocess.run", side_effect=AssertionError("process")):
            self.assertEqual(main(), 0)
        report = json.loads(output.getvalue())
        files = report["portable_files"]
        self.assertEqual(report["selection"], {"adapter_id": ADAPTER, "model_id": MODEL})
        self.assertEqual(report["paperclip"], {
            "image": PAPERCLIP_IMAGE, "source_revision": PAPERCLIP_SOURCE,
        })
        self.assertEqual(report["candidate_sha256"], self.preview["candidate_sha256"])
        self.assertEqual(report["portable_files_sha256"], sha256(canonical_bytes(files)))
        self.assertEqual(report["preserved_bindings"], {CEO: "fixture-1"})
        missing = self.preview["agents"][1:]
        self.assertEqual(report["planned_creates"], [agent["canonical_id"] for agent in missing])
        self.assertEqual(set(files) - {"COMPANY.md", ".paperclip.yaml"},
                         {f"agents/{agent['canonical_id'].lower()}/AGENTS.md" for agent in missing})
        self.assertEqual(len(missing), 104)
        self.assertEqual(output.getvalue(), canonical_bytes(self.compile()))
        self.assertIs(report["apply_allowed"], False)
        self.assertIs(report["required_pause_automations"], True)
        self.assertEqual(report["required_collision_strategy"], "skip")
        self.assertEqual(report["known_native_create_grants"], ["tasks:assign"])
        extension = files[".paperclip.yaml"]
        self.assertEqual(extension.count(f'      type: "{ADAPTER}"\n'), 104)
        self.assertEqual(extension.count(f"        model: {json.dumps(MODEL)}\n"), 104)
        self.assertEqual(extension.count("        enabled: false\n"), 104)
        self.assertEqual(extension.count("    budgetMonthlyCents: 0\n"), 104)
        self.assertIn('    reportsToExistingAgentSlug: "fixture-1"\n', extension)
        self.assertNotIn("\n    permissions:", extension)

    def test_manager_links_follow_both_existing_and_missing_bindings(self):
        agents = self.preview["agents"]
        existing_manager = next(agent["canonical_id"] for agent in agents[1:]
                                if any(row["reports_to"] == agent["canonical_id"] for row in agents))
        inventory = {**self.inventory, "agents": [
            {"canonical_id": existing_manager, "fixture_id": "fixture-2"},
            *self.inventory["agents"],
        ]}
        report = self.compile(inventory)
        files = report["portable_files"]
        self.assertEqual(len(report["planned_creates"]), 103)
        self.assertNotIn(f"agents/{existing_manager.lower()}/AGENTS.md", files)
        for agent in agents:
            aid, manager = agent["canonical_id"], agent["reports_to"]
            if aid in report["preserved_bindings"]:
                continue
            document = files[f"agents/{aid.lower()}/AGENTS.md"]
            self.assertIn(f"name: {json.dumps(aid)}\n", document)
            if manager in report["preserved_bindings"]:
                fixture = report["preserved_bindings"][manager]
                self.assertIn(f'  {aid.lower()}:\n    reportsToExistingAgentSlug: "{fixture}"\n',
                              files[".paperclip.yaml"])
                self.assertNotIn("\nreportsTo:", document)
            else:
                self.assertIn(f"reportsTo: {json.dumps(manager.lower())}\n", document)
        self.assertEqual(report, self.compile({**inventory, "agents": inventory["agents"][::-1]}))

    def test_complete_inventory_has_no_artifacts_to_import(self):
        inventory = {**self.inventory, "agents": [
            {"canonical_id": row["canonical_id"], "fixture_id": f"fixture-{index}"}
            for index, row in enumerate(self.preview["agents"], 1)
        ]}
        report = self.compile(inventory)
        self.assertEqual(len(report["preserved_bindings"]), 105)
        self.assertEqual(report["planned_creates"], [])
        self.assertEqual(report["portable_files"], {})

    def test_pin_and_unknown_adapter_fail_closed(self):
        with self.assertRaisesRegex(RegistryError, "PAPERCLIP_ADAPTER_MODEL_FIELD_UNVERIFIED"):
            self.compile(adapter_id="process")
        with patch("registry.import_rehearsal.read_json", return_value={"paperclip": {"image": "other"}}):
            with self.assertRaisesRegex(RegistryError, "PAPERCLIP_IMAGE_PIN_CHANGED"):
                self.compile()

    def test_ambiguous_inventory_and_missing_zeus_are_rejected(self):
        zeus = self.inventory["agents"][0]
        for rows, reason in (([], "EXISTING_ZEUS_REQUIRED"), ([zeus, zeus], "AMBIGUOUS_INVENTORY")):
            with self.subTest(reason=reason), self.assertRaisesRegex(RegistryError, reason):
                self.compile({**self.inventory, "agents": rows})

    def test_cli_requires_explicit_model_and_rejects_paths_outside_the_repository(self):
        args = ["registry", "rehearse-import", "../inventory.json", "--adapter", ADAPTER]
        error = io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        output = io.BytesIO()
        with patch.object(sys, "argv", [*args, "--model", MODEL]), \
                patch("sys.stdout", SimpleNamespace(buffer=output)), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        self.assertEqual(output.getvalue(), b"")
