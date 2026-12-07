"""Regressions for Paperclip setup drafts with synthetic bindings."""
import contextlib
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from registry.__main__ import main
from registry.core import CEO, ROOT, RegistryError, canonical_bytes
from registry.import_rehearsal import PAPERCLIP_IMAGE, PAPERCLIP_SOURCE
from registry.paperclip_provision import preview_candidates
from registry.setup_rehearsal import compile_setup_rehearsal


EXAMPLE = "registry/fixtures/zeus-only.json"
ADAPTER = "codex_local"
MODEL = "fixture-model"


class PaperclipSetupRehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
        cls.preview = preview_candidates(ADAPTER, MODEL)

    def compile(self, inventory=None):
        with patch("registry.setup_rehearsal.preview_candidates", return_value=self.preview):
            return compile_setup_rehearsal(
                self.inventory if inventory is None else inventory, ADAPTER, MODEL,
            )

    def test_cli_emits_ordered_drafts_with_paused_expectations(self):
        output = io.BytesIO()
        args = ["registry", "rehearse-setup", EXAMPLE, "--adapter", ADAPTER, "--model", MODEL]
        with patch.object(sys, "argv", args), patch("sys.stdout", SimpleNamespace(buffer=output)), \
                patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                patch("subprocess.run", side_effect=AssertionError("process")):
            self.assertEqual(main(), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(output.getvalue(), canonical_bytes(self.compile()))
        self.assertEqual(report["candidate_sha256"], self.preview["candidate_sha256"])
        self.assertEqual(report["selection"], {"adapter_id": ADAPTER, "model_id": MODEL})
        self.assertEqual(report["paperclip"], {
            "image": PAPERCLIP_IMAGE, "source_revision": PAPERCLIP_SOURCE,
        })
        self.assertIs(report["apply_allowed"], False)
        self.assertIs(report["requires_board_actor"], True)
        self.assertIs(report["requires_readback_on_retry"], True)
        self.assertEqual(report["expected_draft"], {
            "status": "paused", "lifecycleState": "paused", "lifecycleHolds": ["setup"], "grants": [],
        })
        self.assertEqual(report["fixture_environment"]["driver"], "local")
        self.assertIs(report["fixture_environment"]["requires_plugin_preparation"], False)
        zeus = report["preserved_bindings"][CEO]
        self.assertEqual(zeus["fixture_id"], "fixture-1")
        seen = {CEO: zeus["agent_id"]}
        self.assertEqual(len(report["drafts"]), 104)
        for planned, agent in zip(report["drafts"], self.preview["agents"][1:], strict=True):
            aid = agent["canonical_id"]
            self.assertEqual(planned["canonical_id"], aid)
            body = planned["body"]
            self.assertEqual(UUID(body["setupId"]).version, 5)
            self.assertNotIn(body["setupId"], seen.values())
            self.assertEqual(body, {
                "setupId": body["setupId"],
                "name": aid,
                "role": "general",
                "title": agent["role"],
                "reportsTo": seen[agent["reports_to"]],
                "adapterType": ADAPTER,
                "runner": "legacy",
                "adapterConfig": {"model": MODEL, "dangerouslyBypassApprovalsAndSandbox": False},
                "defaultEnvironmentId": report["fixture_environment"]["id"],
                "runtimeConfig": {"heartbeat": {"enabled": False}},
                "desiredSkills": [],
                "budgetMonthlyCents": 0,
                "permissions": {
                    "trustPreset": "low_trust_review", "canCreateAgents": False, "canCreateSkills": False,
                },
            })
            seen[aid] = body["setupId"]

    def test_ids_remain_stable_as_managers_join_the_inventory(self):
        initial = self.compile()
        new_manager = initial["drafts"][0]
        additional = {"canonical_id": new_manager["canonical_id"], "fixture_id": "fixture-2"}
        partial = self.compile({**self.inventory, "agents": [additional, *self.inventory["agents"]]})
        self.assertEqual(partial["preserved_bindings"][additional["canonical_id"]]["agent_id"],
                         new_manager["body"]["setupId"])
        self.assertEqual(partial["drafts"], initial["drafts"][1:])
        complete = self.compile({**self.inventory, "agents": [
            {"canonical_id": row["canonical_id"], "fixture_id": f"fixture-{number}"}
            for number, row in enumerate(self.preview["agents"], 1)
        ]})
        self.assertEqual(complete["drafts"], [])
        self.assertEqual(len(complete["preserved_bindings"]), 105)

    def test_invalid_fixture_fails_closed(self):
        zeus = self.inventory["agents"][0]
        for rows, reason in (([], "EXISTING_ZEUS_REQUIRED"),
                             ([zeus, zeus], "AMBIGUOUS_INVENTORY"),
                             ([dict(zeus, fixture_id="real-id")], "INVALID_FIXTURE_ID")):
            with self.subTest(reason=reason), self.assertRaisesRegex(RegistryError, reason):
                self.compile({**self.inventory, "agents": rows})

    def test_cli_requires_selection_and_refuses_paths_outside_the_repository(self):
        argv = ["registry", "rehearse-setup", "../inventory.json", "--adapter", ADAPTER]
        with patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)
        output = io.BytesIO()
        with patch.object(sys, "argv", [*argv, "--model", MODEL]), \
                patch("sys.stdout", SimpleNamespace(buffer=output)), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        self.assertEqual(output.getvalue(), b"")
