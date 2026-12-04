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
            'kind': 'synthetic', 'status': 'WITHIN_TARGETS',
            'rpo_seconds': 86400, 'rto_seconds': 14400,
        })

    def test_each_limit_fails_independently_without_rounding(self):
        for field, value in (
            ('recoverable_at_utc', '2026-12-02T07:59:59.999999Z'),
            ('validated_at_utc', '2026-12-03T12:00:00.000001Z'),
        ):
            with self.subTest(field=field):
                result = measure_recovery(self.record | {field: value})
                self.assertEqual(result['status'], 'TARGET_EXCEEDED')

    def test_failed_or_unrun_restore_checks_do_not_generate_metrics(self):
        for verdict in ('FAIL', 'NOT_RUN'):
            with self.subTest(verdict=verdict):
                self.record['restore_checks']['vault_integrity'] = verdict
                self.assertEqual(measure_recovery(self.record), {
                    'kind': 'synthetic', 'status': 'NOT_MEASURED',
                })

    def test_missing_check_is_rejected(self):
        del self.record['restore_checks']['isolated_target']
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
