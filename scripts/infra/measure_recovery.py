"""Calculate RPO and RTO from a sanitized recovery record supplied on stdin."""

import json
import re
import sys
from datetime import datetime, timedelta


CHECKS = {'isolated_target', 'database_integrity', 'vault_integrity', 'schema', 'health'}
CHECK_RESULTS = {'PASS', 'FAIL', 'NOT_RUN', 'UNKNOWN'}
RPO_LIMIT = timedelta(hours=24)
RTO_LIMIT = timedelta(hours=4)
MAX_JSON_DEPTH = 128
UTC_TIMESTAMP = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)')


def timestamp(value):
    if not isinstance(value, str) or not UTC_TIMESTAMP.fullmatch(value):
        raise ValueError('TIMESTAMP_MUST_BE_UTC')
    return datetime.fromisoformat(value.removesuffix('Z') + ('+00:00' if value.endswith('Z') else ''))


def exceeds_json_depth(text):
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == '\\':
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in ('[', '{'):
            depth += 1
            if depth > MAX_JSON_DEPTH:
                return True
        elif character in (']', '}') and depth:
            depth -= 1
    return False


def measure_recovery(record):
    if not isinstance(record, dict) or record.get('kind') not in ('synthetic', 'operational'):
        raise ValueError('INVALID_RECORD_KIND')
    checks = record.get('restore_checks')
    if not isinstance(checks, dict) or checks.keys() != CHECKS or any(
        not isinstance(value, str) or value not in CHECK_RESULTS for value in checks.values()
    ):
        raise ValueError('INVALID_RESTORE_CHECKS')

    result = {
        'kind': record['kind'],
        'status': 'NOT_MEASURED',
        'evidence_status': 'NOT_VERIFIED',
    }
    if any(value != 'PASS' for value in checks.values()):
        return result

    recoverable = timestamp(record.get('recoverable_at_utc'))
    outage = timestamp(record.get('outage_at_utc'))
    validated = timestamp(record.get('validated_at_utc'))
    if not recoverable <= outage <= validated:
        raise ValueError('INVALID_TIMESTAMP_ORDER')

    rpo, rto = outage - recoverable, validated - outage
    return {
        'kind': record['kind'],
        'status': (
            'SYNTHETIC_ONLY'
            if record['kind'] == 'synthetic'
            else 'UNVERIFIED_OPERATIONAL_CLAIM'
        ),
        'evidence_status': 'NOT_VERIFIED',
        'declared_target_comparison': (
            'WITHIN_TARGETS' if rpo <= RPO_LIMIT and rto <= RTO_LIMIT else 'TARGET_EXCEEDED'
        ),
        'rpo_seconds': rpo.total_seconds(),
        'rto_seconds': rto.total_seconds(),
    }


def main():
    try:
        payload = sys.stdin.buffer.read(16385)
        if len(payload) > 16384:
            raise ValueError('RECORD_TOO_LARGE')
        text = payload.decode('utf-8-sig')
        if exceeds_json_depth(text):
            raise ValueError('JSON_TOO_DEEP')
        result = measure_recovery(json.loads(text))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        result = {'status': 'INVALID_RECORD', 'reason': 'INVALID_JSON'}
    except ValueError as error:
        known = {'TIMESTAMP_MUST_BE_UTC', 'INVALID_RECORD_KIND', 'INVALID_RESTORE_CHECKS',
                 'INVALID_TIMESTAMP_ORDER', 'RECORD_TOO_LARGE', 'JSON_TOO_DEEP'}
        reason = str(error) if str(error) in known else 'INVALID_TIMESTAMP'
        result = {'status': 'INVALID_RECORD', 'reason': reason}
    print(json.dumps(result, sort_keys=True))
    # Declared inputs are not independently verified evidence; this CLI never
    # grants operational qualification or returns its success exit code.
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
