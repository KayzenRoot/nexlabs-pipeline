"""Offline-only quota policy evaluation; never authorizes provider execution."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import stat
import sys
from typing import Any

from .contracts import ROOT, canonical_bytes
from .schema_validation import validate_document

QUOTA_EVIDENCE_SCHEMA = ROOT / "workflow/schemas/quota-evidence-v1.json"
PAUSE_BACKGROUND_PERCENT = 70
STOP_PERCENT = 90
RESULT_SCHEMA_VERSION = "nexlabs.quota-policy-result.v1"
MAX_INPUT_BYTES = 1_048_576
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


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document: dict[str, Any] = {}
    for key, value in pairs:
        if key in document:
            raise ValueError("QUOTA_INPUT_INVALID")
        document[key] = value
    return document


def load_quota_evidence(path: str | Path) -> Any:
    """Read a bounded evidence file confined to the current working directory."""
    descriptor: int | None = None
    try:
        candidate = Path(path)
        if candidate.is_absolute() or candidate.anchor or ".." in candidate.parts:
            raise ValueError("QUOTA_INPUT_PATH_INVALID")
        root = Path.cwd().resolve(strict=True)
        resolved = (root / candidate).resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError("QUOTA_INPUT_PATH_INVALID")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(resolved, flags)
        opened = os.fstat(descriptor)
        current = (root / candidate).resolve(strict=True)
        if not current.is_relative_to(root) or not stat.S_ISREG(opened.st_mode):
            raise ValueError("QUOTA_INPUT_PATH_INVALID")
        current_stat = current.stat()
        if (not opened.st_ino or not current_stat.st_ino
                or (opened.st_dev, opened.st_ino) != (current_stat.st_dev, current_stat.st_ino)):
            raise ValueError("QUOTA_INPUT_PATH_CHANGED")
        if opened.st_size > MAX_INPUT_BYTES:
            raise ValueError("QUOTA_INPUT_TOO_LARGE")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            raw = stream.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("QUOTA_INPUT_TOO_LARGE")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except OSError as exc:
        raise QuotaInputError("QUOTA_INPUT_UNAVAILABLE") from exc
    except (RecursionError, RuntimeError, TypeError, ValueError) as exc:
        raise QuotaInputError("QUOTA_INPUT_INVALID") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return document


def _valid_text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 256
        and bool(value.strip())
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


def _document_reason(document: Any) -> str | None:
    if not isinstance(document, dict):
        return "QUOTA_DOCUMENT_INVALID"
    try:
        validate_document(document, QUOTA_EVIDENCE_SCHEMA)
    except (OSError, RecursionError, ValueError, TypeError, KeyError):
        return "QUOTA_SCHEMA_INVALID"
    return None


def _evaluation_input_reason(now: Any, max_age_seconds: Any) -> str | None:
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() != timedelta(0):
        return "QUOTA_EVALUATION_TIME_INVALID"
    if type(max_age_seconds) is not int or max_age_seconds <= 0:
        return "QUOTA_MAX_AGE_INVALID"
    return None


def _selection_reason(selection: dict[str, Any]) -> str | None:
    selected_provider = selection["provider_id"]
    selected_model = selection["model_id"]
    if not _valid_text(selected_provider) or not _valid_text(selected_model):
        return "QUOTA_SELECTION_REQUIRED"
    if selection["fallback_policy"] != "DENY":
        return "PAID_FALLBACK_FORBIDDEN"
    return None


def _unknown_reason(document: dict[str, Any]) -> str | None:
    if document["status"] != "UNKNOWN":
        return None
    evidence = document["evidence"]
    if any(evidence[field] is not None for field in EVIDENCE_FIELDS):
        return "QUOTA_UNKNOWN_PAYLOAD_INVALID"
    return "QUOTA_UNKNOWN"


def _evidence_identity_reason(
    evidence: dict[str, Any], selected_provider: str, selected_model: str,
) -> str | None:
    if any(evidence[field] is None for field in EVIDENCE_FIELDS):
        return "QUOTA_EVIDENCE_INCOMPLETE"
    for field in ("source_ref", "provider_id", "model_id", "unit", "period_id"):
        if not _valid_text(evidence[field]):
            return "QUOTA_EVIDENCE_INVALID"
    if evidence["provider_id"] != selected_provider or evidence["model_id"] != selected_model:
        return "QUOTA_SELECTION_MISMATCH"
    return None


def _window_reason(
    evidence: dict[str, Any], now: datetime, max_age_seconds: int,
) -> str | None:
    observed_at = _parse_utc(evidence["observed_at"])
    window_start = _parse_utc(evidence["window_start"])
    window_end = _parse_utc(evidence["window_end"])
    if observed_at is None or window_start is None or window_end is None:
        return "QUOTA_TIMESTAMP_INVALID"
    if window_start >= window_end or observed_at < window_start or observed_at >= window_end:
        return "QUOTA_WINDOW_INVALID"
    if now < window_start:
        return "QUOTA_WINDOW_NOT_STARTED"
    if observed_at > now:
        return "QUOTA_OBSERVATION_IN_FUTURE"
    if now >= window_end:
        return "QUOTA_WINDOW_EXPIRED"
    # Compare exact microseconds without constructing an unbounded timedelta.
    age_microseconds = (now - observed_at) // timedelta(microseconds=1)
    if age_microseconds > max_age_seconds * 1_000_000:
        return "QUOTA_EVIDENCE_STALE"
    return None


def _quota_values(evidence: dict[str, Any]) -> tuple[int, int] | None:
    limit_units = evidence["limit_units"]
    used_units = evidence["used_units"]
    if (type(limit_units) is not int or limit_units <= 0
            or type(used_units) is not int or used_units < 0):
        return None
    return limit_units, used_units


def _quota_decision(limit_units: int, used_units: int) -> dict[str, Any]:
    # Integer comparison avoids rounding at the approved 70% and 90% boundaries.
    if used_units * 100 >= limit_units * STOP_PERCENT:
        return _result("STOP", "QUOTA_STOP_THRESHOLD_REACHED")
    if used_units * 100 >= limit_units * PAUSE_BACKGROUND_PERCENT:
        return _result("PAUSE_BACKGROUND", "QUOTA_PAUSE_THRESHOLD_REACHED")
    return _result("CONDITIONAL_ONLY", "QUOTA_BELOW_PAUSE_THRESHOLD")


def evaluate_quota_policy(
    document: Any,
    *,
    now: datetime,
    max_age_seconds: int,
) -> dict[str, Any]:
    """Classify quota evidence; every result remains offline and non-authorizing."""
    reason = _document_reason(document)
    if reason is not None:
        return _result("BLOCK", reason)
    reason = _evaluation_input_reason(now, max_age_seconds)
    if reason is not None:
        return _result("BLOCK", reason)

    selection = document["selection"]
    reason = _selection_reason(selection)
    if reason is not None:
        return _result("BLOCK", reason)
    reason = _unknown_reason(document)
    if reason is not None:
        return _result("BLOCK", reason)

    evidence = document["evidence"]
    reason = _evidence_identity_reason(
        evidence, selection["provider_id"], selection["model_id"],
    )
    if reason is not None:
        return _result("BLOCK", reason)
    normalized_now = now.astimezone(timezone.utc)
    reason = _window_reason(evidence, normalized_now, max_age_seconds)
    if reason is not None:
        return _result("BLOCK", reason)
    quota_values = _quota_values(evidence)
    if quota_values is None:
        return _result("BLOCK", "QUOTA_UNITS_INVALID")
    return _quota_decision(*quota_values)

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
