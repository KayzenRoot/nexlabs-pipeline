import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.infra.measure_recovery import CHECKS, measure_recovery


class MeasureRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.record = {
            'kind': 'synthetic',
            'restore_checks': dict.fromkeys(CHECKS, 'PASS'),
            'recoverable_at_utc': '2026-12-02T08:00:00Z',
            'outage_at_utc': '2026-12-03T08:00:00+00:00',
            'validated_at_utc': '2026-12-03T12:00:00Z',
        }

    def test_inclusive_limits_and_synthetic_provenance(self):
        self.assertEqual(measure_recovery(self.record), {
            'kind': 'synthetic', 'status': 'SYNTHETIC_ONLY',
            'evidence_status': 'NOT_VERIFIED', 'declared_target_comparison': 'WITHIN_TARGETS',
            'rpo_seconds': 86400, 'rto_seconds': 14400,
        })

    def test_each_limit_fails_independently_without_rounding(self):
        for field, value in (
            ('recoverable_at_utc', '2026-12-02T07:59:59.999999Z'),
            ('validated_at_utc', '2026-12-03T12:00:00.000001Z'),
        ):
            with self.subTest(field=field):
                result = measure_recovery(self.record | {field: value})
                self.assertEqual(result['declared_target_comparison'], 'TARGET_EXCEEDED')

    def test_failed_or_unrun_restore_checks_do_not_generate_metrics(self):
        for verdict in ('FAIL', 'NOT_RUN', 'UNKNOWN'):
            with self.subTest(verdict=verdict):
                self.record['restore_checks']['vault_integrity'] = verdict
                self.assertEqual(measure_recovery(self.record), {
                    'kind': 'synthetic', 'status': 'NOT_MEASURED',
                    'evidence_status': 'NOT_VERIFIED',
                })

    def test_missing_check_is_rejected(self):
        del self.record['restore_checks']['isolated_target']
        with self.assertRaisesRegex(ValueError, 'INVALID_RESTORE_CHECKS'):
            measure_recovery(self.record)

    def test_unsupported_or_malformed_check_is_rejected(self):
        for verdict in ('UNKNOWNISH', [], None):
            with self.subTest(verdict=verdict):
                self.record['restore_checks']['vault_integrity'] = verdict
                with self.assertRaisesRegex(ValueError, 'INVALID_RESTORE_CHECKS'):
                    measure_recovery(self.record)

    def test_invalid_timestamp_order_and_missing_timezone_are_rejected(self):
        for field, value, reason in (
            ('recoverable_at_utc', '2026-12-03T13:00:00Z', 'INVALID_TIMESTAMP_ORDER'),
            ('validated_at_utc', '2026-12-03T07:00:00Z', 'INVALID_TIMESTAMP_ORDER'),
            ('validated_at_utc', '2026-12-03T12:00:00', 'TIMESTAMP_MUST_BE_UTC'),
        ):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, reason):
                measure_recovery(self.record | {field: value})

    def test_cli_never_returns_operational_success_for_synthetic_record(self):
        cli = Path(__file__).resolve().parents[1] / 'scripts/infra/measure_recovery.py'
        result = subprocess.run(
            [sys.executable, '-B', str(cli)], input=json.dumps(self.record),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['kind'], 'synthetic')

    def test_operational_claim_is_never_reported_as_verified_success(self):
        result = measure_recovery(self.record | {'kind': 'operational'})
        self.assertEqual(result, {
            'kind': 'operational', 'status': 'UNVERIFIED_OPERATIONAL_CLAIM',
            'evidence_status': 'NOT_VERIFIED', 'declared_target_comparison': 'WITHIN_TARGETS',
            'rpo_seconds': 86400, 'rto_seconds': 14400,
        })
        self.assertNotEqual(result['status'], 'WITHIN_TARGETS')

    def test_cli_keeps_operational_claim_unqualified_and_nonzero(self):
        cli = Path(__file__).resolve().parents[1] / 'scripts/infra/measure_recovery.py'
        result = subprocess.run(
            [sys.executable, '-B', str(cli)],
            input=json.dumps(self.record | {'kind': 'operational'}),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        output = json.loads(result.stdout)
        self.assertEqual(output['status'], 'UNVERIFIED_OPERATIONAL_CLAIM')
        self.assertEqual(output['evidence_status'], 'NOT_VERIFIED')

    def test_cli_rejects_deeply_nested_json_without_traceback(self):
        cli = Path(__file__).resolve().parents[1] / 'scripts/infra/measure_recovery.py'
        payload = '[' * 7000 + '0' + ']' * 7000
        self.assertLess(len(payload.encode()), 16384)
        result = subprocess.run(
            [sys.executable, '-B', str(cli)], input=payload,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout), {
            'status': 'INVALID_RECORD', 'reason': 'JSON_TOO_DEEP',
        })
        self.assertEqual(result.stderr, '')

    def test_cli_ignores_brackets_and_escaped_quotes_inside_strings(self):
        cli = Path(__file__).resolve().parents[1] / 'scripts/infra/measure_recovery.py'
        record = {
            'kind': 'synthetic',
            'restore_checks': dict.fromkeys(CHECKS, 'UNKNOWN'),
            'note': 'text with "quotes", [brackets], and {braces}',
        }
        result = subprocess.run(
            [sys.executable, '-B', str(cli)], input=json.dumps(record),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout), {
            'kind': 'synthetic', 'status': 'NOT_MEASURED',
            'evidence_status': 'NOT_VERIFIED',
        })
        self.assertEqual(result.stderr, '')

    def test_cli_rejects_valid_utf16_json_before_depth_scan(self):
        cli = Path(__file__).resolve().parents[1] / 'scripts/infra/measure_recovery.py'
        nested = 0
        for _ in range(129):
            nested = [nested]
        record = {
            'kind': 'synthetic',
            'restore_checks': dict.fromkeys(CHECKS, 'UNKNOWN'),
            'note': 'escaped " quote before nested data',
            'nested': nested,
        }
        payload = json.dumps(record).encode('utf-16')
        self.assertEqual(json.loads(payload), record)
        self.assertLess(len(payload), 16384)
        result = subprocess.run(
            [sys.executable, '-B', str(cli)], input=payload,
            capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout.decode('utf-8')), {
            'status': 'INVALID_RECORD', 'reason': 'INVALID_JSON',
        })
        self.assertEqual(result.stderr, b'')
