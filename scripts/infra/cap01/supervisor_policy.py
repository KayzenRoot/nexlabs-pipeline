"""Timing and stop decisions for CAP-01. Transport and watchdog are separate."""
from dataclasses import dataclass
from math import isfinite

GIB_KIB = 1024 * 1024
GIB_BYTES = 1024 * 1024 * 1024
BASELINE_SECONDS = 300
START_GRACE_SECONDS = 30
LOAD_SECONDS = 600
MAX_SAMPLE_AGE_SECONDS = 10
WRITTEN_BYTES_MAX = 256 * 1024 * 1024


@dataclass(frozen=True)
class Sample:
    received_at: float
    linux_available_kib: int
    windows_available_bytes: int
    volume_free_bytes: tuple[int, ...]
    paperclip_health: str
    fixture_written_bytes: int
    oom: bool
    operator_stop: bool = False


def evaluate(sample: Sample | None, now: float, baseline_started_at: float,
             load_started_at: float | None, confirmed_volume_count: int) -> str:
    """Return WAIT, RELEASE_LOAD, CONTINUE or an ABORT_* status."""
    if not all(isfinite(t) for t in (now, baseline_started_at)) or now < baseline_started_at:
        return "ABORT_TIME_INVALID"
    if load_started_at is not None:
        if not isfinite(load_started_at) or not baseline_started_at <= load_started_at <= now:
            return "ABORT_TIME_INVALID"
        if now - load_started_at >= LOAD_SECONDS:
            return "ABORT_LOAD_TIMEOUT"
    elif now - baseline_started_at >= BASELINE_SECONDS + START_GRACE_SECONDS:
        return "ABORT_START_TIMEOUT"

    if type(confirmed_volume_count) is not int or confirmed_volume_count < 1:
        return "ABORT_VOLUME_UNKNOWN"
    if sample is None:
        if load_started_at is None and now - baseline_started_at < MAX_SAMPLE_AGE_SECONDS:
            return "WAIT"
        return "ABORT_TELEMETRY_MISSING"

    if not isfinite(sample.received_at) or not baseline_started_at <= sample.received_at <= now:
        return "ABORT_TIME_INVALID"
    if now - sample.received_at >= MAX_SAMPLE_AGE_SECONDS:
        return "ABORT_TELEMETRY_MISSING"
    if sample.operator_stop:
        return "ABORT_OPERATOR_REQUEST"
    if sample.paperclip_health != "healthy":
        return "ABORT_PAPERCLIP_HEALTH"
    if sample.oom:
        return "ABORT_OOM"
    if len(sample.volume_free_bytes) != confirmed_volume_count:
        return "ABORT_VOLUME_UNKNOWN"
    quantities = (sample.linux_available_kib, sample.windows_available_bytes,
                  sample.fixture_written_bytes, *sample.volume_free_bytes)
    if any(type(amount) is not int or amount < 0 for amount in quantities):
        return "ABORT_TELEMETRY_INVALID"
    volume_floors = {1: (10 * GIB_BYTES,), 3: (10 * GIB_BYTES, 4 * GIB_BYTES, 4 * GIB_BYTES)}.get(confirmed_volume_count)
    if volume_floors is None:
        return "ABORT_VOLUME_UNKNOWN"
    if any(free < floor for free, floor in zip(sample.volume_free_bytes, volume_floors)):
        return "ABORT_DISK_FLOOR"
    if sample.fixture_written_bytes > WRITTEN_BYTES_MAX:
        return "ABORT_WRITE_LIMIT"
    if sample.linux_available_kib < 2 * GIB_KIB:
        return "ABORT_LINUX_MEMORY_FLOOR"
    if sample.windows_available_bytes < 2 * GIB_BYTES:
        return "ABORT_WINDOWS_MEMORY_FLOOR"
    if load_started_at is not None:
        return "CONTINUE"
    if sample.fixture_written_bytes:
        return "ABORT_WRITE_BEFORE_START"
    if now - baseline_started_at < BASELINE_SECONDS:
        return "WAIT"
    if sample.linux_available_kib < 5 * GIB_KIB // 2:
        return "ABORT_LINUX_START_FLOOR"
    if sample.windows_available_bytes < 3 * GIB_BYTES:
        return "ABORT_WINDOWS_START_FLOOR"
    return "RELEASE_LOAD"
