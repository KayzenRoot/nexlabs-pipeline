"""Synthetic regressions for owner-selected offline agent candidates."""
import contextlib
import copy
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from registry.__main__ import main
from registry.core import CEO, RegistryError, provision_plan
from registry.paperclip_provision import (
    BLOCKING_GATES,
    compile_candidates,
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

    def test_tampered_candidate_fails_closed(self):
        document = copy.deepcopy(self.candidate)
        document["agent_candidates"][0]["desired_state"]["enabled"] = True
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_CONTENT_MISMATCH"):
            validate_candidate(document)
        document = copy.deepcopy(self.candidate)
        document["unrecognized"] = True
        with self.assertRaisesRegex(RegistryError, "CANDIDATE_CONTENT_MISMATCH"):
            validate_candidate(document)

    def test_candidate_validation_is_deterministic(self):
        candidate = copy.deepcopy(self.candidate)
        self.assertTrue(validate_candidate(candidate))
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
