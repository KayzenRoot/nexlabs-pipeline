"""Synthetic regressions for owner-selected offline agent candidates."""
import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from registry.__main__ import main
from registry.core import CEO, ROOT, RegistryError, canonical_bytes, provision_plan, sha256
from registry.paperclip_provision import (
    BLOCKING_GATES,
    compile_candidates,
    preview_candidates,
    validate_candidate,
)


class PaperclipProvisionCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = provision_plan()
        cls.candidate = compile_candidates("fixture-adapter", "fixture-model")

    def test_explicit_selection_is_preserved_for_all_agents(self):
        candidate = compile_candidates("custom_adapter/v1", "vendor/model-large")
        self.assertEqual(candidate["selection"], {
            "adapter_id": "custom_adapter/v1", "model_id": "vendor/model-large"})
        self.assertEqual(candidate["candidate_count"], 105)
        self.assertEqual(len(candidate["agent_candidates"]), 105)
        self.assertEqual(candidate["registry_sha256"], self.plan["registry_sha256"])
        self.assertEqual([item["canonical_id"] for item in candidate["agent_candidates"]],
                         [item["canonical_id"] for item in self.plan["agent_intents"]])
        self.assertEqual(sum(item["operation"] == "CREATE_IF_ABSENT"
                             for item in candidate["agent_candidates"]), 104)

    def test_all_agents_are_paused_and_have_no_capabilities(self):
        candidate = self.candidate
        for item in candidate["agent_candidates"]:
            self.assertIsNone(item["runtime_id"])
            self.assertFalse(item["runtime_match_verified"])
            self.assertEqual(item["desired_state"], {
                "status": "paused", "enabled": False, "heartbeat_enabled": False,
                "skills": [], "tool_grants": [], "credential_grants": [],
                "workflows_enabled": False, "external_effects": "DENY",
                "max_additional_spend_usd": 0,
            })
        self.assertFalse(candidate["apply_allowed"])
        self.assertEqual(candidate["native_api_payloads_emitted"], 0)
        self.assertEqual(candidate["runtime_calls"], 0)
        self.assertEqual(candidate["blocking_gates"], BLOCKING_GATES)

    def test_zeus_is_reconciled_not_created(self):
        candidate = self.candidate
        zeus = next(item for item in candidate["agent_candidates"]
                    if item["canonical_id"] == CEO)
        self.assertEqual(zeus["operation"], "RECONCILE_EXISTING")
        self.assertEqual(sum(item["operation"] == "RECONCILE_EXISTING"
                             for item in candidate["agent_candidates"]), 1)

    def test_missing_or_invalid_model_selection_fails_closed(self):
        cases = ((None, "model", "ADAPTER_SELECTION_REQUIRED"),
                 ("adapter", None, "MODEL_SELECTION_REQUIRED"),
                 ("", "model", "ADAPTER_SELECTION_REQUIRED"),
                 ("adapter", " \n", "MODEL_SELECTION_REQUIRED"),
                 ("bad\x01adapter", "model", "ADAPTER_SELECTION_REQUIRED"),
                 ("adapter", "model\ninvalid", "MODEL_SELECTION_REQUIRED"),
                 ("adapter", "m" * 257, "MODEL_SELECTION_REQUIRED"))
        for adapter, model, code in cases:
            with self.subTest(adapter=adapter, model=model):
                with self.assertRaisesRegex(RegistryError, code):
                    compile_candidates(adapter, model)

    def test_schema_selection_patterns_reject_control_characters(self):
        schema_path = ROOT / "registry/schemas/paperclip-provision-candidate-v1.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        properties = schema["properties"]["selection"]["properties"]
        for field in ("adapter_id", "model_id"):
            pattern = re.compile(properties[field]["pattern"])
            self.assertIsNotNone(pattern.fullmatch("provider/model-v1"))
            self.assertIsNone(pattern.fullmatch("model\ninvalid"))
            self.assertIsNone(pattern.fullmatch("bad\x01value"))

    def test_tampered_candidate_fails_closed(self):
        document = copy.deepcopy(self.candidate)
        document["agent_candidates"][0]["desired_state"]["enabled"] = True
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_CONTENT_MISMATCH"):
            validate_candidate(document, "fixture-adapter", "fixture-model")
        document = copy.deepcopy(self.candidate)
        document["unrecognized"] = True
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_CONTENT_MISMATCH"):
            validate_candidate(document, "fixture-adapter", "fixture-model")
        document = copy.deepcopy(self.candidate)
        document["selection"]["model_id"] = "different-model"
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_SELECTION_MISMATCH"):
            validate_candidate(document, "fixture-adapter", "fixture-model")

    def test_candidate_validation_checks_json_value_types(self):
        document = copy.deepcopy(self.candidate)
        document["apply_allowed"] = 0
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_CONTENT_MISMATCH"):
            validate_candidate(document, "fixture-adapter", "fixture-model")

    def test_cli_validates_saved_candidate_against_explicit_selection(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            file = Path(directory) / "candidate.json"
            file.write_text(json.dumps(self.candidate), encoding="utf-8")
            args = ["registry", "validate-candidate", file.relative_to(ROOT).as_posix(),
                    "--adapter", "fixture-adapter", "--model"]
            with patch.object(sys, "argv", args + ["fixture-model"]), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(), 0)
            self.assertEqual(output.getvalue(), "REGISTRY_CANDIDATE_OK\n")
            with patch.object(sys, "argv", args + ["different-model"]), \
                    contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(), 1)
            self.assertEqual(error.getvalue(), "REGISTRY_REJECTED RegistryError\n")

    def test_preview_matches_candidate_digest_and_catalog_hierarchy(self):
        preview = preview_candidates("fixture-adapter", "fixture-model")
        self.assertEqual(preview["candidate_sha256"], sha256(canonical_bytes(self.candidate)))
        self.assertEqual(preview["candidate_count"], 105)
        self.assertIs(preview["apply_allowed"], False)
        seen = set()
        for row, intent in zip(preview["agents"], self.plan["agent_intents"], strict=True):
            self.assertEqual(row["canonical_id"], intent["canonical_id"])
            self.assertEqual(row["reports_to"], intent["reports_to"])
            self.assertEqual(row["desired_status"], "paused")
            if row["canonical_id"] == CEO:
                self.assertIsNone(row["reports_to"])
                self.assertEqual(row["operation"], "RECONCILE_EXISTING")
            else:
                self.assertIn(row["reports_to"], seen)
                self.assertEqual(row["operation"], "CREATE_IF_ABSENT")
            seen.add(row["canonical_id"])

    def test_cli_previews_explicit_selection(self):
        output = io.BytesIO()
        args = ["registry", "preview-candidates", "--adapter", "user-adapter", "--model", "user/model"]
        with patch.object(sys, "argv", args), patch("sys.stdout", SimpleNamespace(buffer=output)):
            self.assertEqual(main(), 0)
        preview = json.loads(output.getvalue())
        self.assertEqual(preview["selection"], {"adapter_id": "user-adapter", "model_id": "user/model"})
        self.assertEqual(len(preview["agents"]), 105)
        with patch.object(sys, "argv", args[:-2]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)

    def test_candidate_validation_is_deterministic(self):
        candidate = copy.deepcopy(self.candidate)
        self.assertTrue(validate_candidate(candidate, "fixture-adapter", "fixture-model"))
        self.assertEqual(candidate, self.candidate)

    def test_compiler_uses_no_network_or_process_calls(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                patch("subprocess.run", side_effect=AssertionError("process")):
            candidate = compile_candidates("fixture-adapter", "fixture-model")
            self.assertEqual(candidate["runtime_calls"], 0)

    def test_cli_requires_user_selection_and_emits_candidate(self):
        output = io.BytesIO()
        with patch.object(sys, "argv", ["registry", "candidates",
                                         "--adapter", "chosen-adapter",
                                         "--model", "chosen-model"]), \
                patch("sys.stdout", SimpleNamespace(buffer=output)):
            self.assertEqual(main(), 0)
        candidate = json.loads(output.getvalue().decode("utf-8"))
        self.assertEqual(candidate["selection"], {
            "adapter_id": "chosen-adapter", "model_id": "chosen-model"})
        with patch.object(sys, "argv", ["registry", "candidates", "--adapter", "x"]), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main()


if __name__ == "__main__":
    unittest.main()
