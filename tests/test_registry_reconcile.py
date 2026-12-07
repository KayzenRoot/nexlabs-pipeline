"""Exercise identity-only reconciliation with synthetic local inventories."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from registry.__main__ import main
from registry.core import CEO, ROOT, RegistryError, canonical_bytes, sha256
from registry.paperclip_provision import compile_candidates
from registry.reconcile import reconcile_candidates


EXAMPLE = "registry/fixtures/zeus-only.json"
CHOICES = ("fixture-adapter", "fixture-model")


class SyntheticReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = compile_candidates(*CHOICES)
        cls.ids = [row["canonical_id"] for row in cls.candidate["agent_candidates"]]
        cls.example = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))

    def compare(self, agents):
        with patch("registry.reconcile.compile_candidates", return_value=self.candidate):
            return reconcile_candidates({**self.example, "agents": agents}, *CHOICES)

    def test_partial_and_repeated_complete_inventory(self):
        existing = self.example["agents"] + [{"canonical_id": self.ids[7], "fixture_id": "fixture-8"}]
        partial = self.compare(existing[::-1])
        self.assertEqual(partial["matched"], existing)
        self.assertEqual(partial["missing"], [aid for aid in self.ids if aid not in (CEO, self.ids[7])])
        complete = existing + [
            {"canonical_id": aid, "fixture_id": f"fixture-{index}"}
            for index, aid in enumerate(partial["missing"], start=100)
        ]
        result = self.compare(complete)
        self.assertEqual(result["missing"], [])
        self.assertEqual([row["canonical_id"] for row in result["matched"]], self.ids)
        self.assertEqual(result, self.compare(complete[::-1]))
        self.assertEqual(result, self.compare(result["matched"]))

    def test_invalid_bindings_fail_closed(self):
        zeus = self.example["agents"][0]
        cases = [
            ([], "EXISTING_ZEUS_REQUIRED"),
            ([zeus, dict(zeus, fixture_id="fixture-2")], "AMBIGUOUS_INVENTORY"),
            ([zeus, dict(zeus, canonical_id=self.ids[1])], "AMBIGUOUS_INVENTORY"),
            ([dict(zeus, canonical_id="UNKNOWN")], "UNKNOWN_CATALOG_ID"),
            ([dict(zeus, fixture_id="runtime-value")], "INVALID_FIXTURE_ID"),
            ([dict(zeus, fixture_id=True)], "INVALID_FIXTURE_ID"),
            ([dict(zeus, status="paused")], "INVALID_INVENTORY_ROW"),
            ([zeus] * 106, "INVALID_INVENTORY_SIZE"),
        ]
        for agents, code in cases:
            with self.subTest(code=code), self.assertRaisesRegex(RegistryError, code):
                self.compare(agents)

    def run_cli(self, path, options):
        output, error = io.BytesIO(), io.StringIO()
        argv = ["registry", "reconcile-candidates", path, *options]
        with patch.object(sys, "argv", argv), patch("sys.stdout", SimpleNamespace(buffer=output)), \
                contextlib.redirect_stderr(error):
            status = main()
        return status, output.getvalue(), error.getvalue()

    def test_cli_example_uses_exact_selection_and_candidate(self):
        options = ["--adapter", CHOICES[0], "--model", CHOICES[1]]
        status, output, error = self.run_cli(EXAMPLE, options)
        self.assertEqual((status, error), (0, ""))
        report = json.loads(output)
        self.assertEqual(report["candidate_sha256"], sha256(canonical_bytes(self.candidate)))
        self.assertEqual(report["selection"], self.candidate["selection"])
        self.assertIs(report["apply_allowed"], False)
        self.assertEqual(report["matched"], self.example["agents"])
        self.assertEqual(report["missing"], [aid for aid in self.ids if aid != CEO])
        with self.assertRaises(SystemExit):
            self.run_cli(EXAMPLE, options[:-2])

    def test_cli_rejects_unsafe_and_malformed_inputs_without_output(self):
        options = ["--adapter", CHOICES[0], "--model", CHOICES[1]]
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            file = Path(directory) / "invalid.json"
            for raw in ('{"schema":"x","schema":"y"}', '{"schema":"other","agents":[]}',
                        '{"schema":"nexlabs.synthetic-agent-inventory.v1","agents":[]}'):
                file.write_text(raw, encoding="utf-8")
                status, output, error = self.run_cli(file.relative_to(ROOT).as_posix(), options)
                self.assertEqual((status, output, error), (1, b"", "REGISTRY_REJECTED RegistryError\n"))
            self.assertEqual(self.run_cli("../invalid.json", options)[0:2], (1, b""))
