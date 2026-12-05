"""Offline-only quota policy evaluation; never authorizes provider execution."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

from .contracts import ROOT, canonical_bytes
from .schema_validation import SchemaValidationError, validate_document

QUOTA_EVIDENCE_SCHEMA = ROOT / "workflow/schemas/quota-evidence-v1.json"
PAUSE_BACKGROUND_PERCENT = 70
STOP_PERCENT = 90
RESULT_SCHEMA_VERSION = "nexlabs.quota-policy-result.v1"
EVIDENCE_FIELDS = (
    "source_ref", "provider_id", "model_id", "unit", "period_id",
    "observed_at", "window_start", "window_end", "limit_units", "used_units",
)


class QuotaInputError(ValueError):
    """Sanitized input failure; messages are stable reason codes only."""


def _result(decision: str, reason_code: str) -> dict[str, Any]:
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        "decision": decision,
        "reason_code": reason_code,
        "pause_background_at_percent": PAUSE_BACKGROUND_PERCENT,
        "stop_at_percent": STOP_PERCENT,
        "source_authenticated": False,
        "runtime_admission_allowed": False,
        "provider_calls_allowed": False,
        "paid_fallback_allowed": False,
        "additional_spend_allowed": False,
    }


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return None
    return parsed.astimezone(timezone.utc)


def parse_utc_timestamp(value: Any) -> datetime | None:
    """Parse an explicit UTC timestamp without consulting the system clock."""
    return _parse_utc(value)


def load_quota_evidence(path: str | Path) -> Any:
    """Read a caller-supplied JSON document without echoing its content."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise QuotaInputError("QUOTA_INPUT_UNAVAILABLE") from exc
    except (UnicodeError, ValueError) as exc:
        raise QuotaInputError("QUOTA_INPUT_INVALID") from exc
    return document


def _valid_text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 256
        and bool(value.strip())
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


def evaluate_quota_policy(
    document: Any,
    *,
    now: datetime,
    max_age_seconds: int,
) -> dict[str, Any]:
    """Classify quota evidence; every result remains offline and non-authorizing."""
    if not isinstance(document, dict):
        return _result("BLOCK", "QUOTA_DOCUMENT_INVALID")
    try:
        validate_document(document, QUOTA_EVIDENCE_SCHEMA)
    except (OSError, ValueError, TypeError, KeyError, SchemaValidationError):
        return _result("BLOCK", "QUOTA_SCHEMA_INVALID")

    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() != timedelta(0):
        return _result("BLOCK", "QUOTA_EVALUATION_TIME_INVALID")
    if type(max_age_seconds) is not int or max_age_seconds <= 0:
        return _result("BLOCK", "QUOTA_MAX_AGE_INVALID")

    selection = document["selection"]
    selected_provider = selection["provider_id"]
    selected_model = selection["model_id"]
    if not _valid_text(selected_provider) or not _valid_text(selected_model):
        return _result("BLOCK", "QUOTA_SELECTION_REQUIRED")
    if selection["fallback_policy"] != "DENY":
        return _result("BLOCK", "PAID_FALLBACK_FORBIDDEN")

    evidence = document["evidence"]
    if document["status"] == "UNKNOWN":
        if any(evidence[field] is not None for field in EVIDENCE_FIELDS):
            return _result("BLOCK", "QUOTA_UNKNOWN_PAYLOAD_INVALID")
        return _result("BLOCK", "QUOTA_UNKNOWN")

    if any(evidence[field] is None for field in EVIDENCE_FIELDS):
        return _result("BLOCK", "QUOTA_EVIDENCE_INCOMPLETE")
    for field in ("source_ref", "provider_id", "model_id", "unit", "period_id"):
        if not _valid_text(evidence[field]):
            return _result("BLOCK", "QUOTA_EVIDENCE_INVALID")
    if evidence["provider_id"] != selected_provider or evidence["model_id"] != selected_model:
        return _result("BLOCK", "QUOTA_SELECTION_MISMATCH")

    now = now.astimezone(timezone.utc)
    observed_at = _parse_utc(evidence["observed_at"])
    window_start = _parse_utc(evidence["window_start"])
    window_end = _parse_utc(evidence["window_end"])
    if observed_at is None or window_start is None or window_end is None:
        return _result("BLOCK", "QUOTA_TIMESTAMP_INVALID")
    if not window_start < window_end or observed_at < window_start or observed_at >= window_end:
        return _result("BLOCK", "QUOTA_WINDOW_INVALID")
    if observed_at > now:
        return _result("BLOCK", "QUOTA_OBSERVATION_IN_FUTURE")
    if now < window_start:
        return _result("BLOCK", "QUOTA_WINDOW_NOT_STARTED")
    if now >= window_end:
        return _result("BLOCK", "QUOTA_WINDOW_EXPIRED")
    if now - observed_at > timedelta(seconds=max_age_seconds):
        return _result("BLOCK", "QUOTA_EVIDENCE_STALE")

    limit_units = evidence["limit_units"]
    used_units = evidence["used_units"]
    if (type(limit_units) is not int or limit_units <= 0
            or type(used_units) is not int or used_units < 0):
        return _result("BLOCK", "QUOTA_UNITS_INVALID")

    # Integer comparison avoids rounding at the approved 70% and 90% boundaries.
    if used_units * 100 >= limit_units * STOP_PERCENT:
        return _result("STOP", "QUOTA_STOP_THRESHOLD_REACHED")
    if used_units * 100 >= limit_units * PAUSE_BACKGROUND_PERCENT:
        return _result("PAUSE_BACKGROUND", "QUOTA_PAUSE_THRESHOLD_REACHED")
    return _result("CONDITIONAL_ONLY", "QUOTA_BELOW_PAUSE_THRESHOLD")


def blocked_input_result(reason_code: str) -> dict[str, Any]:
    """Return the standard non-authorizing result for a sanitized input error."""
    allowed = {"QUOTA_INPUT_UNAVAILABLE", "QUOTA_INPUT_INVALID"}
    if reason_code not in allowed:
        reason_code = "QUOTA_INPUT_INVALID"
    return _result("BLOCK", reason_code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate quota evidence offline; this command never authorizes execution.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--now", required=True)
    parser.add_argument("--max-age-seconds", required=True, type=int)
    args = parser.parse_args(argv)
    try:
        evidence = load_quota_evidence(args.input)
    except QuotaInputError as exc:
        result = blocked_input_result(str(exc))
    else:
        evaluated_at = parse_utc_timestamp(args.now)
        result = evaluate_quota_policy(
            evidence, now=evaluated_at, max_age_seconds=args.max_age_seconds,
        )
    sys.stdout.buffer.write(canonical_bytes(result))
    return 0 if result["decision"] == "CONDITIONAL_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
