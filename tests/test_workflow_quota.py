from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from workflow.quota import QuotaInputError, evaluate_quota_policy, load_quota_evidence

NOW = datetime(2026, 12, 5, 12, 1, tzinfo=timezone.utc)


def evidence(used: int = 69) -> dict:
    return {
        "schema_version": "nexlabs.quota-evidence.v1",
        "selection": {
            "provider_id": "provider-any",
            "model_id": "vendor/model-with-slash",
            "fallback_policy": "DENY",
        },
        "status": "PRESENT",
        "evidence": {
            "source_ref": "synthetic:fixture-1",
            "provider_id": "provider-any",
            "model_id": "vendor/model-with-slash",
            "unit": "requests",
            "period_id": "synthetic-period-1",
            "observed_at": "2026-12-05T12:00:00Z",
            "window_start": "2026-12-05T00:00:00Z",
            "window_end": "2026-12-06T00:00:00Z",
            "limit_units": 100,
            "used_units": used,
        },
    }


def evaluate(document: dict, *, now: datetime = NOW, max_age: int = 120) -> dict:
    return evaluate_quota_policy(document, now=now, max_age_seconds=max_age)


def unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


class QuotaPolicyTests(unittest.TestCase):
    def test_quota_context_lock_has_unique_source_fingerprint_paths(self):
        lock = json.loads(
            Path("locks/NLE-INFRA-WO-005-QUOTA-GATE-01-context-lock.json").read_text(
                encoding="utf-8"),
            object_pairs_hook=unique_json_object,
        )
        fingerprints = lock["critical_source_fingerprints"]
        self.assertIn("tests/test_workflow_controls.py", fingerprints)
        self.assertIn("tests/test_workflow_adversarial.py", fingerprints)

    def test_below_pause_threshold_is_conditional_only(self):
        result = evaluate(evidence(used=69))
        self.assertEqual(result["decision"], "CONDITIONAL_ONLY")
        self.assertEqual(result["reason_code"], "QUOTA_BELOW_PAUSE_THRESHOLD")
        self.assert_non_authorizing(result)

    def test_exact_pause_and_between_thresholds_pause_background(self):
        for used in (70, 89):
            with self.subTest(used=used):
                result = evaluate(evidence(used=used))
                self.assertEqual(result["decision"], "PAUSE_BACKGROUND")
                self.assert_non_authorizing(result)

    def test_exact_stop_and_over_limit_stop(self):
        for used in (90, 100, 101):
            with self.subTest(used=used):
                result = evaluate(evidence(used=used))
                self.assertEqual(result["decision"], "STOP")
                self.assert_non_authorizing(result)

    def test_unknown_quota_fails_closed(self):
        document = evidence()
        document["status"] = "UNKNOWN"
        document["evidence"] = {key: None for key in document["evidence"]}
        result = evaluate(document)
        self.assertEqual(result["reason_code"], "QUOTA_UNKNOWN")
        self.assertEqual(result["decision"], "BLOCK")
        self.assert_non_authorizing(result)

    def test_unknown_with_claimed_values_is_invalid(self):
        document = evidence()
        document["status"] = "UNKNOWN"
        result = evaluate(document)
        self.assertEqual(result["reason_code"], "QUOTA_UNKNOWN_PAYLOAD_INVALID")

    def test_provider_and_model_must_match_explicit_selection(self):
        for field, value in (("provider_id", "other-provider"), ("model_id", "other-model")):
            document = evidence()
            document["evidence"][field] = value
            result = evaluate(document)
            self.assertEqual(result["reason_code"], "QUOTA_SELECTION_MISMATCH")

    def test_future_and_stale_observations_fail_closed(self):
        future = evidence()
        future["evidence"]["observed_at"] = "2026-12-05T12:02:00Z"
        stale = evidence()
        stale["evidence"]["observed_at"] = "2026-12-05T11:00:00Z"
        self.assertEqual(evaluate(future)["reason_code"], "QUOTA_OBSERVATION_IN_FUTURE")
        self.assertEqual(evaluate(stale)["reason_code"], "QUOTA_EVIDENCE_STALE")

    def test_outside_or_invalid_quota_window_fails_closed(self):
        expired = evidence()
        expired["evidence"]["window_end"] = "2026-12-05T12:00:30Z"
        invalid = evidence()
        invalid["evidence"]["window_end"] = "2026-12-05T00:00:00Z"
        not_started = evidence()
        not_started["evidence"]["window_start"] = "2026-12-05T12:02:00Z"
        not_started["evidence"]["observed_at"] = "2026-12-05T12:02:30Z"
        self.assertEqual(evaluate(expired)["reason_code"], "QUOTA_WINDOW_EXPIRED")
        self.assertEqual(evaluate(invalid)["reason_code"], "QUOTA_WINDOW_INVALID")
        self.assertEqual(evaluate(not_started)["reason_code"], "QUOTA_WINDOW_NOT_STARTED")

    def test_missing_selection_unknown_fields_and_fallback_are_rejected(self):
        missing = evidence()
        missing["selection"].pop("model_id")
        unknown_field = evidence()
        unknown_field["unexpected"] = "ignored-is-not-allowed"
        fallback = evidence()
        fallback["selection"]["fallback_policy"] = "ALLOW"
        invalid_provider_type = evidence()
        invalid_provider_type["selection"]["provider_id"] = 7
        invalid_units_type = evidence()
        invalid_units_type["evidence"]["used_units"] = True
        invalid_timestamp_type = evidence()
        invalid_timestamp_type["evidence"]["observed_at"] = 1764936000
        for document in (
            missing,
            unknown_field,
            fallback,
            invalid_provider_type,
            invalid_units_type,
            invalid_timestamp_type,
        ):
            with self.subTest(document=document):
                self.assertEqual(evaluate(document)["reason_code"], "QUOTA_SCHEMA_INVALID")

    def test_timestamp_and_freshness_inputs_are_explicit(self):
        self.assertEqual(
            evaluate(evidence(), now=datetime(2026, 12, 5, 12, 1), max_age=120)["reason_code"],
            "QUOTA_EVALUATION_TIME_INVALID",
        )
        self.assertEqual(evaluate(evidence(), max_age=0)["reason_code"], "QUOTA_MAX_AGE_INVALID")
        boundary_now = datetime(2026, 12, 5, 12, 2, tzinfo=timezone.utc)
        self.assertEqual(
            evaluate(evidence(), now=boundary_now, max_age=120)["decision"],
            "CONDITIONAL_ONLY",
        )

    def test_large_positive_freshness_limit_is_supported(self):
        result = evaluate(evidence(), max_age=10**20)
        self.assertEqual(result["decision"], "CONDITIONAL_ONLY")
        self.assert_non_authorizing(result)

    def test_fractional_second_past_freshness_limit_is_stale(self):
        after_boundary = datetime(2026, 12, 5, 12, 2, 0, 1, tzinfo=timezone.utc)
        result = evaluate(evidence(), now=after_boundary, max_age=120)
        self.assertEqual(result["reason_code"], "QUOTA_EVIDENCE_STALE")

    def test_output_is_deterministic_sanitized_and_never_authorizes(self):
        document = evidence()
        first = evaluate(document)
        second = evaluate(document)
        self.assertEqual(first, second)
        rendered = json.dumps(first, sort_keys=True)
        self.assertNotIn("provider-any", rendered)
        self.assertNotIn("vendor/model-with-slash", rendered)
        self.assertNotIn("synthetic:fixture-1", rendered)
        self.assert_non_authorizing(first)

    def test_blocked_result_does_not_echo_untrusted_evidence(self):
        document = evidence()
        document["evidence"]["source_ref"] = "synthetic:secret-marker"
        document["evidence"]["provider_id"] = "secret-provider-marker"
        result = evaluate(document)
        rendered = json.dumps(result, sort_keys=True)
        self.assertEqual(result["decision"], "BLOCK")
        self.assertNotIn("secret-marker", rendered)
        self.assertNotIn("secret-provider-marker", rendered)
        self.assert_non_authorizing(result)

    def test_cli_reads_only_explicit_input_and_makes_no_network_or_subprocess_call(self):
        from workflow.quota import main

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "synthetic.json"
            path.write_text(json.dumps(evidence()), encoding="utf-8")
            stdout = io.BytesIO()
            fake_stdout = type("Stdout", (), {"buffer": stdout})()
            with (
                patch("workflow.quota.Path.cwd", return_value=Path(temp)),
                patch("workflow.quota.sys.stdout", fake_stdout),
                patch.object(subprocess, "run", side_effect=AssertionError("subprocess")),
                patch.object(subprocess, "Popen", side_effect=AssertionError("subprocess")),
                patch.object(subprocess, "check_output", side_effect=AssertionError("subprocess")),
                patch.object(socket, "create_connection", side_effect=AssertionError("network")),
            ):
                code = main([
                    "--input", path.name,
                    "--now", "2026-12-05T12:01:00Z", "--max-age-seconds", "120",
                ])
        self.assertEqual(code, 0)
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["decision"], "CONDITIONAL_ONLY")
        self.assert_non_authorizing(result)

    def test_input_paths_cannot_escape_the_current_working_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("workflow.quota.Path.cwd", return_value=Path(temp)):
                for path in ("../secret.json", str(Path(temp).parent / "secret.json")):
                    with self.subTest(path=path):
                        with self.assertRaises(QuotaInputError) as error:
                            load_quota_evidence(path)
                        self.assertEqual(str(error.exception), "QUOTA_INPUT_INVALID")

    def test_duplicate_json_fields_are_invalid_at_any_depth(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            path = Path(temp) / "quota.json"
            for document in ('{"status":"UNKNOWN","status":"UNKNOWN"}',
                             '{"evidence":{"unit":"requests","unit":"requests"}}'):
                with self.subTest(document=document):
                    path.write_text(document, encoding="utf-8")
                    relative = path.relative_to(Path.cwd())
                    with self.assertRaisesRegex(QuotaInputError, "^QUOTA_INPUT_INVALID$"):
                        load_quota_evidence(relative)

    def test_deeply_nested_json_fails_closed_with_sanitized_input_error(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "deep.json"
            path.write_text("[" * 100_000 + "0" + "]" * 100_000, encoding="utf-8")
            with patch("workflow.quota.Path.cwd", return_value=Path(temp)):
                with self.assertRaises(QuotaInputError) as error:
                    load_quota_evidence(path.name)
            self.assertEqual(str(error.exception), "QUOTA_INPUT_INVALID")

    def test_path_change_after_open_is_rejected_before_reading(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "synthetic.json"
            path.write_text(json.dumps(evidence()), encoding="utf-8")
            outside = Path(temp).parent / "outside.json"
            original_resolve = Path.resolve
            resolves = 0

            def resolve_with_path_swap(candidate: Path, *args, **kwargs):
                nonlocal resolves
                if candidate.name == path.name:
                    resolves += 1
                    if resolves == 2:
                        return outside
                return original_resolve(candidate, *args, **kwargs)

            with (
                patch("workflow.quota.Path.cwd", return_value=Path(temp)),
                patch.object(Path, "resolve", new=resolve_with_path_swap),
                patch("workflow.quota.os.fdopen", side_effect=AssertionError("read attempted")),
            ):
                with self.assertRaises(QuotaInputError) as error:
                    load_quota_evidence(path.name)
            self.assertEqual(str(error.exception), "QUOTA_INPUT_INVALID")

    @staticmethod
    def assert_non_authorizing(result: dict):
        assert result["source_authenticated"] is False
        assert result["runtime_admission_allowed"] is False
        assert result["provider_calls_allowed"] is False
        assert result["paid_fallback_allowed"] is False
        assert result["additional_spend_allowed"] is False


if __name__ == "__main__":
    unittest.main()
